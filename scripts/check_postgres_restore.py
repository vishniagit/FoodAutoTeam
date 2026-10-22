"""Synthetic logical backup/restore check on a loopback-only test PostgreSQL.

Reads TEST_DATABASE_URL (control DB postgres), never an existing business DB.
Creates two UUID databases, preserves a custom-format dump and safe report,
then drops only databases created here whose OIDs still match.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import date,timedelta
from decimal import Decimal
from uuid import uuid4
from alembic.migration import MigrationContext
from sqlalchemy import create_engine,select,text,inspect
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from apps.api.database import migrate
from apps.api.models import SKU,Task,Rule,Audit,Notification,now
from apps.api.workspace_models import Supplier,QualityDocument
from apps.api.rfq_models import RFQRequest,RFQEvent
from apps.api.quality_expiry_models import QualityExpiryMilestone
from apps.api.process_map_models import ProcessMap,ProcessMapVersion
from apps.api.dashboard_history_models import DashboardSnapshot
from apps.api.digest_models import DigestSchedule,DigestDelivery
from apps.api.defect_models import DataDefect,DataDefectDecision
from apps.api.receipt_evidence_models import ReceiptEvidence
from apps.api.allocation_models import LotChargeAllocation
from apps.api.attachment_models import Attachment
from apps.api.signal_models import SalesSignalPolicy,SalesSignalEvaluation
from apps.api.price_economics_models import PriceEconomicsPolicy,PriceRecommendationEvidence
from apps.api.supply_risk_models import SupplyRiskEvidence
from apps.api.catalog_quality_models import CatalogQualitySnapshot
from apps.api.process_uat_models import ProcessUATPlan,ProcessUATEvidence
from apps.api.monthly_adoption_models import MonthlySurveyEvidence,MonthlyAdoptionReport
from apps.api.services import adoption_report
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.services.task_transitions import record_created,change_status
from apps.api.forecast_quality_models import ForecastQualityPolicy,ForecastQualityEvidence
from apps.api.forecast_quality_job_models import ForecastQualityJob,ForecastQualityJobDelivery
from apps.api.design_revision_models import DesignProjectRevision
from apps.api.workspace_models import DesignAsset,DesignProject,BrandPreset
from apps.api.sku_attribute_models import SKUAttribute,SKUAttributeHistory
from apps.api.raci_models import ProcessRACIRevision
from apps.api.rule_config_models import RuleConfigEvidence
from apps.api.core_field_provenance_models import CoreFieldProvenance,CoreFieldHistory
from apps.api.order_payment_models import OrderPaymentPlan,OrderPaymentStage,OrderPaymentEvidence
from apps.api.payout_reconciliation_models import ExpectedPayout,BankReceipt,PayoutReconciliationEvent
from apps.api.sku_launch_models import SKULaunchRequest,SKULaunchEvidence
from apps.api.workspace_models import ImportBatch,FinanceLine
from apps.api.supplier_sku_models import SupplierSKUCondition,SupplierSKUConditionHistory
from apps.api.finance_mapping_models import FinanceMappingPolicy,FinanceMappingConfiguration,FinanceMappingDecision
from apps.api.buyer_conversation_models import BuyerThread,BuyerMessage,BuyerThreadEvent
from apps.api.shipment_models import ShipmentPlan,ShipmentEvidence
from apps.api.personal_delivery_models import PersonalDeliveryPolicy,PersonalDelivery,PersonalDeliveryEvent
from apps.api.automatic_capture_models import CapturePolicy,CaptureConfiguration,CaptureEvidence
from apps.api.access_policy_models import AccessPolicy,AccessPolicyEvidence
from apps.api.workspace_models import Employee
from apps.api.calendar_models import BusinessCalendar
from apps.api.workspace_models import PurchaseOrder,Idea

ROOT=Path(__file__).resolve().parents[1]
DB_PATTERN=re.compile(r'backup_(?:source|restore)_[0-9a-f]{32}\Z')

def test_url(raw):
    if not raw:raise ValueError('TEST_DATABASE_URL is required')
    url=make_url(raw)
    if url.drivername!='postgresql+psycopg' or url.host not in {'127.0.0.1','::1'} or url.database!='postgres' or url.query:
        raise ValueError('Only a literal-loopback PostgreSQL test URL with control database postgres and no query overrides is supported')
    if not url.username or not url.password or not url.port or not 1024<=url.port<=65535:raise ValueError('Explicit test credentials and unprivileged port are required')
    return url

def checked_database(name,created):
    if not DB_PATTERN.fullmatch(name) or name not in created:raise ValueError('Refusing access to a database not generated and created by this run')
    return name

def checked_database_oid(name,created,actual_oid):
    checked_database(name,created)
    if actual_oid!=created[name]:raise RuntimeError('Database OID changed; cleanup refused')


def cleanup_database(raw_url,name,created,engine_factory=None):
    """Two bounded attempts against this run's original UUID/OID only.

    Each retry gets a fresh AUTOCOMMIT connection. Never reuse a connection
    interrupted by timeout, and never retry ownership changes or other errors.
    No SQL/error text (which may include credentials) enters the safe report.
    """
    url=test_url(raw_url)
    ownership=dict(created)
    checked_database(name,ownership)
    original_oid=ownership[name]
    if type(original_oid) is not int or original_oid<=0:
        raise ValueError('Cleanup requires the original database OID')
    factory=engine_factory or create_engine
    attempts=[]
    for number,timeout in enumerate((30000,60000),1):
        attempt={'attempt':number,'statement_timeout_ms':timeout}
        attempts.append(attempt)
        engine=None
        try:
            engine=factory(url,isolation_level='AUTOCOMMIT',poolclass=NullPool,
                connect_args={'connect_timeout':5,'options':f'-c statement_timeout={timeout} -c lock_timeout=5000'})
            with engine.connect() as conn:
                # Check ownership before EACH destructive statement, including
                # a fresh check after terminating sessions and before DROP.
                for operation in ('terminate','drop'):
                    attempt['stage']='check_oid_before_'+operation
                    actual=conn.scalar(text('SELECT oid FROM pg_database WHERE datname=:name'),{'name':name})
                    if actual is None:
                        attempt['status']='already_absent'
                        return {'status':'already_absent','attempts':attempts}
                    checked_database_oid(name,ownership,actual)
                    attempt['stage']=operation
                    if operation=='terminate':
                        conn.execute(text('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datid=:oid AND datname=:name AND pid<>pg_backend_pid()'),{'oid':original_oid,'name':name})
                    else:
                        conn.execute(text(f'DROP DATABASE "{checked_database(name,ownership)}"'))
                attempt['status']='dropped_verified_oid'
                return {'status':'dropped_verified_oid','attempts':attempts}
        except Exception as error:
            # Only documented PostgreSQL cancellation/lock-timeout codes permit
            # a second attempt. Error messages and URLs are deliberately omitted.
            code=getattr(getattr(error,'orig',None),'sqlstate',None) if isinstance(error,DatabaseError) else None
            code=code if isinstance(code,str) and re.fullmatch(r'[0-9A-Z]{5}',code) else None
            attempt.update(status='failed',error_code=code,failure_code=type(error).__name__)
            if number==2 or code not in {'57014','55P03'}:
                return {'status':'failed_'+type(error).__name__,'attempts':attempts}
        finally:
            if engine is not None:engine.dispose()
    raise AssertionError('Cleanup attempt bound violated')

def run_cli(executable,args,env):
    try:result=subprocess.run([str(executable),*args],env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=60,check=False)
    except subprocess.TimeoutExpired:raise RuntimeError('PostgreSQL command exceeded bounded timeout') from None
    if result.returncode:raise RuntimeError('PostgreSQL command failed; no raw CLI output is emitted')
    return result.stdout

def cli_environment(password):
    env={key:os.environ[key] for key in ('SystemRoot','WINDIR','TEMP','TMP','PATH','LD_LIBRARY_PATH') if key in os.environ}
    env.update(PGPASSWORD=password,PGCONNECT_TIMEOUT='5',PGCLIENTENCODING='UTF8')
    return env

def fixtures(engine):
    with Session(engine) as db:
        monthly_instant=now()
        monthly_answer=adoption_report.SurveyEvidence('synthetic-monthly-survey','fixture','buyer',date(2026,1,1),1,None,monthly_instant,
            True,4,Decimal('1.25'),'Synthetic monthly survey source')
        monthly_snapshot=adoption_report.freeze(date(2026,1,1),'Europe/Moscow',monthly_instant,surveys=[monthly_answer])
        sku=SKU(tenant_id='restore_fixture',code='RESTORE-001',name='Synthetic restore SKU',category='Synthetic',stock=7,price=Decimal('999999999999.99'),cost=Decimal('0.01'))
        other=SKU(tenant_id='restore_other',code='RESTORE-001',name='Synthetic other tenant',category='Synthetic',stock=2,price=Decimal('490.00'),cost=Decimal('120.55'))
        supplier=Supplier(tenant_id='restore_fixture',name='Synthetic supplier',country='Synthetic',language='en',lead_days=3,moq=1,pack_size=1)
        db.add_all([sku,other,supplier]);db.flush()
        quality=QualityDocument(tenant_id='restore_fixture',sku_id=sku.id,kind='synthetic',number='SYNTHETIC-DOC',valid_from=now().date(),valid_until=now().date()+timedelta(days=20),file_ref='manual:synthetic-restore')
        rfq=RFQRequest(tenant_id='restore_fixture',supplier_id=supplier.id,sku_id=sku.id,quantity=2,deadline_at=now()+timedelta(days=3),conditions='Synthetic conditions',conditions_source='Synthetic fixture',source_snapshot={'synthetic':True},text='Synthetic RFQ',creator='fixture',idempotency_key='restore-synthetic-rfq',fingerprint='a'*64)
        process=ProcessMap(tenant_id='restore_fixture',title='Synthetic BPMN map',creator='fixture',idempotency_key='synthetic-map',fingerprint='d'*64)
        db.add_all([quality,rfq,process]);db.flush()
        from apps.api.services.process_maps import parse_xml
        synthetic_xml='<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><process id="synthetic-process"><manualTask id="synthetic-task" name="Synthetic manual step"/></process></definitions>'
        synthetic_normalized,synthetic_xml_sha=parse_xml(synthetic_xml)
        db.add_all([
            Rule(id='synthetic-preserved-rule',tenant_id='restore_fixture',kind='stock_low',enabled=False,threshold=37,schedule_minutes=0),
            Rule(id='synthetic-other-rule',tenant_id='restore_other',kind='stock_low',enabled=True,threshold=241,schedule_minutes=60),
            Task(id='synthetic-defect-task',tenant_id='restore_fixture',title='Synthetic restore task',role='buyer',due_at=now()+timedelta(days=1)),
            Audit(tenant_id='restore_fixture',actor='fixture',action='synthetic.restore',detail={'synthetic':True,'sku_id':sku.id}),
            RFQEvent(tenant_id='restore_fixture',request_id=rfq.id,kind='created',occurred_at=now(),actor='fixture',source='Synthetic restore fixture',note='Synthetic immutable evidence',data={'synthetic':True},idempotency_key='restore-synthetic-event',fingerprint='b'*64),
            QualityExpiryMilestone(tenant_id='restore_fixture',document_id=quality.id,valid_until=quality.valid_until,threshold=30,route_role='head',policy_version=1,source_hash='c'*64,evidence={'synthetic':True},mode='synthetic_fixture'),
            ProcessMapVersion(tenant_id='restore_fixture',map_id=process.id,number=1,source_xml=synthetic_xml,source_sha256=synthetic_xml_sha,source_note='Synthetic restore XML',normalized=synthetic_normalized,lane_roles={},mappings=[],fingerprint='e'*64,idempotency_key='synthetic-version',created_by='fixture'),
            DashboardSnapshot(tenant_id='restore_fixture',actor='fixture',roles=['head'],permissions=['tasks.read'],scope_hash='f'*64,as_of=now(),period_start=now().date(),period_end=now().date(),payload={'cards':[]},source_hash='a'*64,request_hash='b'*64,idempotency_key='synthetic-observation'),
            DigestSchedule(tenant_id='restore_fixture',role='head'),
            DigestDelivery(tenant_id='restore_fixture',role='head',policy_id='synthetic',policy_version=1,frequency='daily',window_key='2026-10-06',timezone='Europe/Moscow',period_start=now(),period_end=now(),as_of=now(),counts={'open':1},links=[],financials={},scope_hash='a'*64,source_hash='b'*64,notification_id='synthetic',sections={'stock':{'registered_stock':0},'advertising':{'drr_pct':'33.33'}}),
            DataDefect(id='synthetic-defect',tenant_id='restore_fixture',fingerprint='a'*64,source_sha256='b'*64,config_hash='c'*64,catalog_hash='d'*64,row_number=2,kind='unmatched_row',details={'fields':[],'systems':[],'candidate_count':0},task_id='synthetic-defect-task'),
            SalesSignalPolicy(id='synthetic-signal-policy',tenant_id='restore_fixture',sku_id=sku.id,source_note='Synthetic internal signals'),
            SalesSignalEvaluation(id='synthetic-signal-evaluation',tenant_id='restore_fixture',sku_id=sku.id,kind='advertising_drr',policy_version=1,business_date=now().date(),source_hash='a'*64,state='insufficient_data',snapshot={'synthetic':True},actor='fixture'),
            PriceEconomicsPolicy(id='synthetic-economics-policy',tenant_id='restore_fixture',sku_id=sku.id,system='wb',fees_pct=Decimal('1.2345'),ad_pct=Decimal('0.0100'),logistics_per_unit=Decimal('0.01'),fee_source_ref='Synthetic manual fee',ad_source_ref='Synthetic manual ads',logistics_source_ref='Synthetic manual logistics',cost_source_ref='Synthetic registered cost',effective_from=now().date()),
            PriceRecommendationEvidence(id='synthetic-price-evidence',tenant_id='restore_fixture',sku_id=sku.id,system='wb',policy_version=1,business_date=now().date(),source_hash='b'*64,preview_hash='c'*64,source_snapshot={'synthetic':True},result={'synthetic':True,'recommended_price':'999999999999.99'},state='recommendation',actor='fixture'),
            SupplyRiskEvidence(id='synthetic-supply-risk',tenant_id='restore_fixture',order_id='synthetic-order',sku_id=sku.id,order_version=2,business_date=now().date(),previous_on=now().date()+timedelta(days=3),expected_on=now().date()+timedelta(days=10),horizon_days=84,source_hash='d'*64,preview_hash='e'*64,source_snapshot={'synthetic':True,'daily_units':'1.000001'},result={'synthetic':True,'additional_unmet_units':'0.000001'},state='shortage_risk',origin='synthetic_fixture',actor='fixture'),
            ProcessUATPlan(id='synthetic-uat-plan',tenant_id='restore_fixture',map_id='synthetic-map',map_version_id='synthetic-map-version',map_number=1,map_head_version=1,role='buyer',title='Synthetic restore fixture',source_note='Synthetic restore source',plan_fingerprint='b'*64,source_hash='c'*64,snapshot={'synthetic':True},bindings={'synthetic':True},idempotency_key='synthetic-plan-key',payload_hash='d'*64,actor='fixture',created_at=now()),
            ProcessUATEvidence(id='synthetic-uat-evidence',tenant_id='restore_fixture',plan_id='synthetic-uat-plan',case_id='case-1',sequence=1,verdict='not_checked',snapshot={'synthetic':True},evidence_fingerprint='e'*64,idempotency_key='synthetic-evidence-key',payload_hash='f'*64,actor='fixture',created_at=now()),
            MonthlySurveyEvidence(id=monthly_answer.id,tenant_id='restore_fixture',actor='fixture',role='buyer',business_month=date(2026,1,1),timezone='Europe/Moscow',calendar_version=None,
                revision=1,previous_hash=None,evidence_hash=adoption_report.evidence_hash(monthly_answer),request_hash='a'*64,idempotency_key='synthetic-monthly-survey',evidence=monthly_snapshot['inputs']['surveys'][0],created_at=monthly_instant),
            MonthlyAdoptionReport(id='synthetic-monthly-report',tenant_id='restore_fixture',actor='fixture',business_month=date(2026,1,1),timezone='Europe/Moscow',idempotency_key='synthetic-monthly-report',
                request_hash='b'*64,source_hash='c'*64,snapshot=monthly_snapshot,source_versions={'synthetic':True},created_at=monthly_instant),
            CatalogQualitySnapshot(id='synthetic-catalog-quality',tenant_id='restore_fixture',business_date=now().date(),week_start=now().date()-timedelta(days=now().date().weekday()),timezone='Europe/Moscow',source_hash='f'*64,cohort_hash='a'*64,algorithm='catalog-quality-point-v1',state='measured',point={'synthetic':True,'complete_pct':'66.7'},source_summary={'synthetic':True},actor='fixture',created_at=now()),
            ReceiptEvidence(id='synthetic-receipt-evidence',tenant_id='restore_fixture',receipt_id='synthetic-receipt',idempotency_key='synthetic-evidence',payload_hash='a'*64,attachment_id='synthetic-receipt-photo',snapshot={'synthetic':True},note='Synthetic receipt evidence',creator='fixture'),
            Attachment(id='synthetic-receipt-photo',tenant_id='restore_fixture',object_type='receipt',object_id='synthetic-receipt',object_version=1,file_name='synthetic.png',mime_type='image/png',size=15,sha256=hashlib.sha256(b'synthetic photo').hexdigest(),note='Synthetic photo',creator='fixture',data=b'synthetic photo'),
            LotChargeAllocation(id='synthetic-allocation',tenant_id='restore_fixture',actor='fixture',effective_on=now().date(),currency='RUB',base_cost_source='Synthetic source',note='Synthetic allocation',bases=[],charges=[],result={'synthetic':True},existing_lot_costs=[],receipt_count=2,charge_count=1,total_purchase_cost=Decimal('0.01'),total_additional_cost=Decimal('1.02'),total_cost=Decimal('1.03'),preview_hash='a'*64,request_hash='b'*64,idempotency_key='synthetic-allocation'),
            DataDefectDecision(id='synthetic-decision',tenant_id='restore_fixture',defect_id='synthetic-defect',version=1,action='created',to_status='open',owner_role='product_manager',reason='Synthetic fixture',actor='fixture')
        ]);quality_sku_id=sku.id;process_map_id=process.id;db.commit()
    # Exercise the actual prepared local adapter with explicit disabled policy;
    # missing registered demand is never populated with invented observations.
    from apps.api.domains.forecast_quality import PolicyInput,PreviewInput,RecordInput
    from apps.api.services import forecast_quality_runtime as quality_runtime
    synthetic={'id':'fixture','tenant_id':'restore_fixture','roles':['head']}
    quality_runtime.set_policy(engine,synthetic,quality_sku_id,PolicyInput(version=0,enabled=False,threshold_pct='30',source_note='Synthetic manual quality threshold'))
    quality_preview=quality_runtime.preview(engine,synthetic,quality_sku_id,PreviewInput())
    quality_runtime.record(engine,synthetic,quality_sku_id,RecordInput(policy_version=quality_preview['policy']['version'],
        week_start=quality_preview['report']['period']['from'],preview_hash=quality_preview['preview_hash'],idempotency_key='synthetic-weekly-quality'))
    # Separate auto opt-in exists only in these disposable synthetic databases.
    from apps.api.services import forecast_quality_worker as weekly_worker
    from apps.api.services.scoped_forecast import Scope
    job_scope=Scope('WB','synthetic-weekly-auto')
    quality_runtime.set_policy(engine,synthetic,quality_sku_id,PolicyInput(scope={'channel':'WB','manual_account_label':'synthetic-weekly-auto'},
        version=0,enabled=True,threshold_pct='30',source_note='Synthetic manual evaluation for worker proof'))
    weekly_worker.configure(engine,synthetic,quality_sku_id,job_scope,weekly_worker.JobConfig(version=0,manual_policy_version=1,
        auto_enabled=True,weekday=0,minute=0,source_note='Synthetic explicit worker opt-in'))
    result=weekly_worker.tick(engine)
    if result['created']!=1 or result['failed']:raise AssertionError('Synthetic weekly worker fixture did not commit atomically')
    from apps.api.services.design_revisions import capture_observed_current
    from apps.api.services import sku_attributes,process_raci,rule_config,core_field_provenance
    with Session(engine) as db:
        registered_sku=db.get(SKU,quality_sku_id)
        sku_attributes.save(db,synthetic,registered_sku.id,'dispatch_lead_days',sku_attributes.Input(
            version=0,sku_version=registered_sku.version,value=0,owner_role='buyer',source_kind='manual',
            source_ref='Synthetic manual dispatch register',effective_on=date(2026,1,1),
            idempotency_key='00000000-0000-4000-8000-000000000046'))
        raci_source=process_raci.source(db,synthetic,process_map_id,1)
        process_raci.record(db,synthetic,process_map_id,1,{
            'revision':raci_source['raci_revision'],'map_head_version':raci_source['map_head_version'],
            'source_hash':raci_source['source_hash'],'effective_on':'2026-01-01',
            'source_note':'Synthetic manual assignment','idempotency_key':'00000000-0000-4000-8000-000000000047',
            'assignments':[{'node_id':'synthetic-task','R':['buyer'],'A':'head','C':[],'I':[]}]})
        rule_config.save(db,synthetic,'synthetic-preserved-rule',{
            'version':1,'enabled':False,'threshold':37,'schedule_minutes':0,
            'source_note':'Synthetic internal policy','idempotency_key':'00000000-0000-4000-8000-000000000049'})
        actual_name=core_field_provenance.actual(db,synthetic,registered_sku.id,'name')
        core_field_provenance.save(db,synthetic,registered_sku.id,'name',core_field_provenance.Input(
            version=0,sku_version=actual_name['sku_version'],field_value_hash=actual_name['field_value_hash'],
            owner_role=None,source_system=None,source_ref=None,effective_on=None,
            idempotency_key='00000000-0000-4000-8000-000000000050'))
        asset=DesignAsset(id='synthetic-design-asset',tenant_id='restore_fixture',sku_id=quality_sku_id,name='Synthetic image evidence',
            kind='source',rights='Synthetic registered usage statement',data=b'synthetic-image',width=100,height=100,sha256=hashlib.sha256(b'synthetic-image').hexdigest(),creator='fixture')
        project=DesignProject(id='synthetic-design-project',tenant_id='restore_fixture',sku_id=quality_sku_id,preset_id='missing-legacy-preset',
            source_asset_id=asset.id,result_asset_id='missing-legacy-render',title='Synthetic legacy observation',brief='',settings={},status='draft',version=7)
        db.add_all([asset,project]);db.flush();capture_observed_current(db,project)
        observed=Task(id="synthetic-observed-task",tenant_id="restore_fixture",title="Synthetic observed interval",role="buyer",type_code="synthetic_type",due_at=now()+timedelta(days=1))
        db.add(observed);started=now()-timedelta(seconds=2,microseconds=123456)
        record_created(db,observed,mode="manual",source_kind="fixture.observed_create",actor="fixture",at=started)
        change_status(db,observed,1,"done",mode="domain_condition",source_kind="fixture.observed_done",actor="fixture",at=started+timedelta(seconds=2,microseconds=123456))
        db.commit()

    from scripts.financial_launch_restore_fixture import seed
    seed(engine)
    from scripts.operational_restore_fixture import seed as seed_operational
    seed_operational(engine)
    with Session(engine) as db:
        db.add(BusinessCalendar(id='synthetic-automation-calendar',tenant_id='restore_fixture',version=1,timezone='Europe/Moscow',workweek=[0,1,2,3,4],start_minute=540,end_minute=1080,overrides=[]))
        db.commit()
    from scripts.team_automation_restore_fixture import seed as seed_team_automation
    seed_team_automation(engine)

def snapshot(engine):
    models=(SKU,Task,Supplier,QualityDocument,RFQRequest,RFQEvent,QualityExpiryMilestone,Audit,ProcessMap,ProcessMapVersion,DashboardSnapshot,DigestSchedule,DigestDelivery,DataDefect,DataDefectDecision,ReceiptEvidence,LotChargeAllocation,Attachment,SalesSignalPolicy,SalesSignalEvaluation,PriceEconomicsPolicy,PriceRecommendationEvidence,SupplyRiskEvidence,CatalogQualitySnapshot,ProcessUATPlan,ProcessUATEvidence,MonthlySurveyEvidence,MonthlyAdoptionReport,ForecastQualityPolicy,ForecastQualityEvidence,ForecastQualityJob,ForecastQualityJobDelivery,Notification)
    models=(*models,DesignProjectRevision,DesignAsset,DesignProject,BrandPreset,TaskTransitionFact)
    models=(*models,SKUAttribute,SKUAttributeHistory,ProcessRACIRevision)
    models=(*models,Rule,RuleConfigEvidence)
    models=(*models,CoreFieldProvenance,CoreFieldHistory)
    models=(*models,OrderPaymentPlan,OrderPaymentStage,OrderPaymentEvidence,ExpectedPayout,BankReceipt,PayoutReconciliationEvent,SKULaunchRequest,SKULaunchEvidence,PurchaseOrder,Idea)
    models=(*models,SupplierSKUCondition,SupplierSKUConditionHistory,FinanceMappingPolicy,FinanceMappingConfiguration,FinanceMappingDecision,BuyerThread,BuyerMessage,BuyerThreadEvent,ShipmentPlan,ShipmentEvidence,ImportBatch,FinanceLine)
    models=(*models,PersonalDeliveryPolicy,PersonalDelivery,PersonalDeliveryEvent,CapturePolicy,CaptureConfiguration,CaptureEvidence,AccessPolicy,AccessPolicyEvidence,Employee,BusinessCalendar)
    with engine.connect() as conn:
        head=MigrationContext.configure(conn).get_current_revision()
        values={model.__tablename__:[dict(row) for row in conn.execute(select(model.__table__).order_by(model.__table__.c.id)).mappings()] for model in models}
    return head,values

def verify_guards(engine):
    names=('audit','rfq_events','quality_expiry_milestones','process_map_versions','dashboard_snapshots','digest_deliveries','import_defect_decisions','receipt_evidence','lot_charge_allocations','attachments','sales_signal_evaluations','price_recommendation_evidence','supply_risk_evidence','catalog_quality_snapshots','process_uat_plans','process_uat_evidence','monthly_survey_evidence','monthly_adoption_reports')
    names=(*names,'forecast_quality_evidence','forecast_quality_job_deliveries')
    names=(*names,'design_project_revisions','design_assets','task_transition_facts')
    names=(*names,'sku_attribute_history','process_raci_revisions')
    names=(*names,'rule_config_evidence')
    names=(*names,'core_field_history','order_payment_evidence','payout_reconciliation_events','sku_launch_evidence')
    names=(*names,'supplier_sku_condition_history','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_messages','buyer_thread_events','shipment_evidence')
    names=(*names,'personal_delivery_events','automatic_capture_configurations','automatic_capture_evidence','access_policy_evidence')
    for name in names:
        for statement in (f"UPDATE {name} SET tenant_id='synthetic_changed'",f'DELETE FROM {name}'):
            try:
                with engine.begin() as conn:conn.execute(text(statement))
            except DatabaseError as error:
                if 'append-only' not in str(error):raise RuntimeError('Unexpected restored guard failure') from None
            else:raise AssertionError('Restored append-only guard accepted a direct mutation')
    return len(names)*2

def execute_check(raw_url,bin_path):
    url=test_url(raw_url)
    bin_path=Path(bin_path).resolve()
    suffix='.exe' if os.name=='nt' else ''
    dump_exe=bin_path/('pg_dump'+suffix);restore_exe=bin_path/('pg_restore'+suffix)
    if not dump_exe.is_file() or not restore_exe.is_file():raise ValueError('Official PostgreSQL pg_dump/pg_restore binaries are required')
    run_id=uuid4().hex;source='backup_source_'+run_id;destination='backup_restore_'+run_id
    artifacts=ROOT/'artifacts/backups';artifacts.mkdir(parents=True,exist_ok=True)
    dump_path=artifacts/f'postgres-test-{run_id}.dump';report_path=artifacts/f'postgres-test-{run_id}.json'
    report={'run_id':run_id,'synthetic':True,'status':'running','stage':'create','logical_dump_only':True,'production_backup_verified':False,'cleanup':{},'cleanup_attempts':{}}
    created={};engines=[];failed=False
    # DROP DATABASE can wait for a forced checkpoint on the portable test server.
    # Keep the wait bounded, without weakening OID/ownership checks.
    admin=create_engine(url,isolation_level='AUTOCOMMIT',connect_args={'connect_timeout':5,'options':'-c statement_timeout=30000 -c lock_timeout=5000'})
    try:
        env=cli_environment(url.password)
        version=run_cli(dump_exe,['--version'],env).strip()
        if not re.fullmatch(r'pg_dump \(PostgreSQL\) [0-9.]+(?: \([A-Za-z0-9.+~:_ -]+\))?',version):raise RuntimeError('Unexpected PostgreSQL binary version')
        with admin.connect() as conn:
            report['server_version']=conn.scalar(text('SHOW server_version'));report['dump_version']=version
            for name in (source,destination):
                if not DB_PATTERN.fullmatch(name):raise ValueError('Invalid generated database name')
                conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE template0'))
                oid=conn.scalar(text('SELECT oid FROM pg_database WHERE datname=:name'),{'name':name})
                if not isinstance(oid,int):raise RuntimeError('Could not record created database OID')
                created[name]=oid
                report['created_database_oids']=dict(created)
        source_engine=create_engine(url.set(database=source),connect_args={'connect_timeout':5});engines.append(source_engine)
        restore_engine=create_engine(url.set(database=destination),connect_args={'connect_timeout':5});engines.append(restore_engine)
        report['stage']='migrate_and_seed'
        migrate(source_engine);fixtures(source_engine)
        before=snapshot(source_engine)
        with restore_engine.connect() as conn:
            if inspect(conn).get_table_names():raise RuntimeError('Restore target must be empty')
        common=['--host',url.host,'--port',str(url.port),'--username',url.username,'--no-password']
        report['stage']='dump'
        run_cli(dump_exe,[*common,'--dbname',checked_database(source,created),'-Fc','--file',str(dump_path),'--lock-wait-timeout=5s'],env)
        report['stage']='restore'
        run_cli(restore_exe,[*common,'--dbname',checked_database(destination,created),'--exit-on-error','--single-transaction','--no-owner','--no-privileges',str(dump_path)],env)
        report['stage']='verify'
        after=snapshot(restore_engine)
        if before!=after:raise AssertionError('Restored schema revision or synthetic business/evidence records differ')
        price=next(row['price'] for row in after[1]['skus'] if row['tenant_id']=='restore_fixture' and row['code']=='RESTORE-001')
        if price!=Decimal('999999999999.99'):raise AssertionError('Restored Decimal price differs')
        guards=verify_guards(restore_engine)
        if snapshot(restore_engine)!=after:raise AssertionError('Failed mutations changed restored evidence')
        with dump_path.open('rb') as stream:checksum=hashlib.file_digest(stream,'sha256').hexdigest()
        report.update(status='passed',stage='verified',head=after[0],counts={name:len(rows) for name,rows in after[1].items()},decimal_verified=True,append_only_rejections=guards,
            dump_file=dump_path.name,dump_bytes=dump_path.stat().st_size,dump_sha256=checksum)
    except Exception as error:
        failed=True;report.update(status='failed',failure_code=type(error).__name__)
    finally:
        for engine in engines:engine.dispose()
        for name in created:
            try:
                result=cleanup_database(url,name,created)
                report['cleanup'][name]=result['status']
                report['cleanup_attempts'][name]=result['attempts']
                if result['status'].startswith('failed_'):failed=True
            except Exception as error:
                failed=True;report['cleanup'][name]='failed_'+type(error).__name__
        admin.dispose()
        if failed:report['status']='failed'
        report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'status':report['status'],'head':report.get('head'),'counts':report.get('counts'),
        'append_only_rejections':report.get('append_only_rejections'),'report':str(report_path),'dump':str(dump_path)},ensure_ascii=False))
    return 1 if failed else 0

def main():
    try:return execute_check(os.environ.get('TEST_DATABASE_URL'),os.environ.get('PG_BIN',str(ROOT/'.tools/postgresql/pgsql/bin')))
    except Exception as error:
        print(json.dumps({'status':'failed','failure_code':type(error).__name__,'details_emitted':False}));return 1

if __name__=='__main__':sys.exit(main())
