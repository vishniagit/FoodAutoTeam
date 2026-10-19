"""Disposable-schema PostgreSQL migration roundtrip. Never targets existing schemas."""
import os
from datetime import date,datetime,timezone
from decimal import Decimal
from uuid import uuid4
from pathlib import Path
from sqlalchemy import create_engine,text,inspect,JSON,DateTime,Date,Numeric,Integer,LargeBinary,Boolean
from sqlalchemy.exc import DatabaseError
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from apps.api.database import migrate
from apps.api.models import Base
from apps.api import rfq_models,quality_expiry_models,process_map_models,dashboard_history_models,digest_models,defect_models,receipt_evidence_models,allocation_models,attachment_models,signal_models,price_economics_models,supply_risk_models,catalog_quality_models,process_uat_models
from apps.api import monthly_adoption_models
from apps.api import forecast_quality_models,forecast_quality_job_models
from apps.api import design_revision_models, task_transition_models
from apps.api.workspace_models import DesignAsset
from apps.api import sku_attribute_models,raci_models
from apps.api import rule_config_models
from apps.api import core_field_provenance_models
from apps.api import order_payment_models,payout_reconciliation_models,sku_launch_models


def append_only_proof(engine):
    # Synthetic data only, in the new disposable schema after clean roundtrip.
    names=(rfq_models.RFQEvent.__tablename__,quality_expiry_models.QualityExpiryMilestone.__tablename__,
           process_map_models.ProcessMapVersion.__tablename__,dashboard_history_models.DashboardSnapshot.__tablename__,digest_models.DigestDelivery.__tablename__,defect_models.DataDefectDecision.__tablename__,receipt_evidence_models.ReceiptEvidence.__tablename__,allocation_models.LotChargeAllocation.__tablename__,attachment_models.Attachment.__tablename__,signal_models.SalesSignalEvaluation.__tablename__,price_economics_models.PriceRecommendationEvidence.__tablename__,supply_risk_models.SupplyRiskEvidence.__tablename__,catalog_quality_models.CatalogQualitySnapshot.__tablename__,process_uat_models.ProcessUATPlan.__tablename__,process_uat_models.ProcessUATEvidence.__tablename__,monthly_adoption_models.MonthlySurveyEvidence.__tablename__,monthly_adoption_models.MonthlyAdoptionReport.__tablename__)
    names=(*names,forecast_quality_models.ForecastQualityEvidence.__tablename__,forecast_quality_job_models.ForecastQualityJobDelivery.__tablename__)
    names=(*names,design_revision_models.DesignProjectRevision.__tablename__,DesignAsset.__tablename__,task_transition_models.TaskTransitionFact.__tablename__)
    names=(*names,sku_attribute_models.SKUAttributeHistory.__tablename__,raci_models.ProcessRACIRevision.__tablename__)
    names=(*names,rule_config_models.RuleConfigEvidence.__tablename__)
    names=(*names,core_field_provenance_models.CoreFieldHistory.__tablename__)
    names=(*names,order_payment_models.OrderPaymentEvidence.__tablename__,payout_reconciliation_models.PayoutReconciliationEvent.__tablename__,sku_launch_models.SKULaunchEvidence.__tablename__)
    names=(*names,'supplier_sku_condition_history','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_messages','buyer_thread_events','shipment_evidence')
    names=(*names,'personal_delivery_events','automatic_capture_configurations','automatic_capture_evidence','access_policy_evidence')
    names=(*names,'autopilot_evidence','autopilot_finance_entries')
    for name in names:
        table=Base.metadata.tables[name];values={}
        for column in table.columns:
            if column.nullable or column.default is not None:continue
            if isinstance(column.type,LargeBinary):value=b'synthetic photo'
            elif isinstance(column.type,JSON):value={}
            elif isinstance(column.type,DateTime):value=datetime.now(timezone.utc)
            elif isinstance(column.type,Date):value=date(2026,1,1)
            elif isinstance(column.type,Numeric):value=Decimal('1.00')
            elif isinstance(column.type,Boolean):value=False
            elif isinstance(column.type,Integer):value=1
            else:value='synthetic-evidence'[:column.type.length] if getattr(column.type,'length',None) else 'synthetic-evidence'
            values[column.name]=value
        if name=='attachments':values['object_type']='receipt'
        if name=='design_project_revisions':values.update(action='observed_current',source_state='insufficient_sources',source_reasons=[],snapshot_hash='a'*64,chain_hash='b'*64)
        if name=='process_raci_revisions':values.update(state='incomplete',source_hash='a'*64,snapshot_hash='b'*64,payload_hash='c'*64)
        if name=='rule_config_evidence':values.update(action='observed_current',snapshot_hash='a'*64)
        if name=='payout_reconciliation_events':values.update(action='exception',allocation_minor=0)
        if name=='personal_delivery_events':values.update(financial=False,snapshot={'financial':False})
        with engine.begin() as conn:conn.execute(table.insert().values(**values))
        for statement in (f"UPDATE {name} SET tenant_id='synthetic-changed'",f'DELETE FROM {name}'):
            try:
                with engine.begin() as conn:conn.execute(text(statement))
            except DatabaseError as error:
                if 'append-only' not in str(error):raise
            else:raise AssertionError(f'{name} accepted a forbidden direct mutation')
        with engine.connect() as conn:assert conn.scalar(text(f'SELECT COUNT(*) FROM {name}'))==1
    print('PostgreSQL direct UPDATE/DELETE append-only proof passed: '+', '.join(names))


def main():
    url=os.environ.get('TEST_DATABASE_URL')
    if not url:raise RuntimeError('TEST_DATABASE_URL is required')
    schema='roundtrip_'+uuid4().hex
    admin=create_engine(url)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(url,connect_args={'options':f'-csearch_path={schema}'})
    try:
        migrate(engine)
        config=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'))
        with engine.begin() as conn:
            initial=MigrationContext.configure(conn).get_current_revision()
            config.attributes['connection']=conn
            command.downgrade(config,'base')
            assert set(inspect(conn).get_table_names())<={'alembic_version'}
            command.upgrade(config,'head')
            assert MigrationContext.configure(conn).get_current_revision()==initial
        print(f'PostgreSQL disposable-schema base/head roundtrip passed: {initial}')
        append_only_proof(engine)
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()

if __name__=='__main__':main()
