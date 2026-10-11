from decimal import Decimal
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from alembic.config import Config
from alembic.script import ScriptDirectory
from apps.api.database import migrate
from apps.api.monthly_adoption_models import MonthlyAdoptionReport
from apps.api.services import adoption_report
from apps.api.services import forecast_quality_runtime
from apps.api.forecast_quality_models import ForecastQualityEvidence
from apps.api.design_revision_models import DesignProjectRevision
from apps.api.sku_attribute_models import SKUAttribute,SKUAttributeHistory
from apps.api.raci_models import ProcessRACIRevision
from apps.api.models import SKU,Rule
from apps.api.rule_config_models import RuleConfigEvidence
from apps.api.services import sku_attributes,process_raci,rule_config
from apps.api.core_field_provenance_models import CoreFieldProvenance,CoreFieldHistory
from apps.api.services import core_field_provenance
from scripts.check_postgres_restore import fixtures,snapshot,verify_guards


def test_synthetic_restore_fixture_seed_and_monthly_evidence(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'restore-synthetic.db'))
    try:
        migrate(engine);fixtures(engine)
        head,rows=snapshot(engine)
        assert head==ScriptDirectory.from_config(Config('alembic.ini')).get_current_head() and len(rows)==77
        assert len(rows['monthly_survey_evidence'])==len(rows['monthly_adoption_reports'])==1
        assert len(rows['design_project_revisions'])==len(rows['design_assets'])==len(rows['design_projects'])==1
        assert rows['brand_presets']==[]
        assert len(rows['order_payment_evidence'])==3
        assert rows['order_payment_plans'][0]['status']=='ready'
        assert rows['payout_reconciliation_events'][0]['allocation_minor']==1713
        assert rows['expected_payouts'][0]['allocated_minor']==1713
        assert rows['bank_receipts'][0]['allocated_minor']==1713
        assert len(rows['sku_launch_evidence'])==3
        launched=next(row for row in rows['skus'] if row['code']=='RESTORE-LAUNCH')
        assert launched['status']=='draft' and launched['stock']==0 and launched['price']==Decimal('25.13')
        assert rows['supplier_sku_conditions'][0]['lead_days'] is None
        assert len(rows['manual_finance_mapping_configurations'])==len(rows['manual_finance_mapping_decisions'])==1
        assert rows['buyer_threads'][0]['status']=='internally_recorded'
        assert len(rows['buyer_messages'])==2 and '[EMAIL]' in rows['buyer_messages'][0]['text']+' '+rows['buyer_messages'][1]['text']
        shipment=rows['shipment_plans'][0]
        assert (shipment['planned_units'],shipment['sent_units'],shipment['accepted_units'],shipment['accepted_final'])==(10,10,8,True)
        assert shipment['task_id'] and len(rows['shipment_evidence'])==3
        assert len(rows['personal_delivery_policies'])==len(rows['personal_deliveries'])==1
        assert rows['personal_deliveries'][0]['state']=='read' and len(rows['personal_delivery_events'])==3
        assert len(rows['automatic_capture_configurations'])==len(rows['automatic_capture_evidence'])==1
        assert len(rows['access_policy_evidence'])==1
        facts=rows['task_transition_facts']
        observed=[row for row in facts if row['task_id']=='synthetic-observed-task']
        assert len(observed)==2
        closed=next(row for row in observed if row['kind']=='status_changed')
        assert closed['duration_us']==2123456 and closed['previous_id'] in {row['id'] for row in observed}
        assert closed['task_role']=='buyer' and closed['task_type_code']=='synthetic_type'
        assert verify_guards(engine)==80
        with Session(engine) as db:
            report=db.scalar(select(MonthlyAdoptionReport))
            assert adoption_report.replay(report.snapshot)['matches']
            quality=db.scalar(select(ForecastQualityEvidence))
            assert forecast_quality_runtime.replay(quality)['matches']
            assert quality.snapshot['report']['weekly_unreliable'] is None
            revision=db.scalar(select(DesignProjectRevision))
            assert revision.action=='observed_current' and revision.project_version==7
            assert revision.actor is None and revision.event_at is None
            attribute=db.scalar(select(SKUAttribute))
            evidence=db.scalar(select(SKUAttributeHistory))
            parent=db.get(SKU,attribute.sku_id)
            assert attribute.key=='dispatch_lead_days' and type(attribute.value) is int and attribute.value==0
            assert attribute.version==1 and parent.version==attribute.sku_version==1
            assert attribute.tenant_id=='restore_fixture' and attribute.source_kind=='manual'
            shown=sku_attributes.history_present(evidence,parent)
            assert shown['value']==0 and shown['source_current'] and shown['externally_verified'] is False
            raci=db.scalar(select(ProcessRACIRevision))
            assert process_raci.valid_snapshot(raci) and raci.state=='complete' and raci.revision==1
            assert raci.snapshot['entries'][0]['roles']=={'R':['buyer'],'A':'head','C':[],'I':[]}
            assert raci.snapshot['company_accepted'] is False and raci.snapshot['routing_changed'] is False
            assert db.scalar(select(SKUAttribute).where(SKUAttribute.tenant_id=='restore_other')) is None
            rule=db.get(Rule,'synthetic-preserved-rule')
            assert (rule.enabled,rule.threshold,rule.schedule_minutes,rule.config_version)==(False,37,0,2)
            other_rule=db.get(Rule,'synthetic-other-rule')
            assert (other_rule.enabled,other_rule.threshold,other_rule.schedule_minutes,other_rule.config_version)==(True,241,60,1)
            configuration_history=db.scalars(select(RuleConfigEvidence).order_by(RuleConfigEvidence.config_version)).all()
            assert len(configuration_history)==2 and all(rule_config.valid(row) for row in configuration_history)
            baseline,changed=configuration_history
            assert baseline.action=='observed_current' and baseline.actor_hash is None and baseline.configured_at is None
            assert baseline.snapshot['before'] is None and baseline.snapshot['after']['enabled'] is False
            assert changed.action=='configured' and changed.actor_hash is not None and changed.configured_at is not None
            assert changed.snapshot['before']==baseline.snapshot['after'] and changed.snapshot['after']['config_version']==2
            assert changed.snapshot['after']['threshold']==37 and changed.snapshot['after']['schedule_minutes']==0
            binding=db.scalar(select(CoreFieldProvenance))
            captured=db.scalar(select(CoreFieldHistory))
            assert binding.field_key=='name' and binding.captured_value==parent.name=='Synthetic restore SKU'
            assert binding.owner_role is None and binding.source_system is None and binding.source_ref is None and binding.effective_on is None
            exact=core_field_provenance.exact_entry(db,{'id':'fixture','tenant_id':'restore_fixture','roles':['head']},captured)
            assert exact['captured_value']==parent.name and exact['source_current'] and exact['externally_verified'] is False
            assert parent.version==binding.sku_version==1 and captured.fingerprint==core_field_provenance.digest(core_field_provenance.hash_payload(captured))
    finally:engine.dispose()
