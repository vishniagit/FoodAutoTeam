"""Semantic synthetic backup fixtures: atomic source writes and identical replay."""
from datetime import date
import pytest
from sqlalchemy import create_engine,func,select
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.models import Rule,SKU
from apps.api.sku_attribute_models import SKUAttribute,SKUAttributeHistory
from apps.api.raci_models import ProcessRACIRevision
from apps.api.rule_config_models import RuleConfigEvidence
from apps.api.core_field_provenance_models import CoreFieldHistory
from apps.api.services import sku_attributes,process_raci,rule_config,core_field_provenance
from scripts.check_postgres_restore import fixtures,snapshot
from scripts.check_postgres_roundtrip import append_only_proof

USER={'id':'fixture','tenant_id':'restore_fixture','roles':['head']}


def test_new_fixture_sources_rollback_together_on_last_adapter_failure(tmp_path,monkeypatch):
    engine=create_engine('sqlite:///'+str(tmp_path/'failed-seed.db'))
    try:
        migrate(engine)
        def fail(*_,**__):raise RuntimeError('Synthetic final adapter failure')
        monkeypatch.setattr(core_field_provenance,'save',fail)
        with pytest.raises(RuntimeError,match='Synthetic final adapter failure'):fixtures(engine)
        with Session(engine) as db:
            for model in (SKUAttribute,SKUAttributeHistory,ProcessRACIRevision,RuleConfigEvidence,CoreFieldHistory):
                assert db.scalar(select(func.count()).select_from(model))==0
            preserved=db.get(Rule,'synthetic-preserved-rule')
            assert (preserved.enabled,preserved.threshold,preserved.schedule_minutes,preserved.config_version)==(False,37,0,1)
            sku=db.scalar(select(SKU).where(SKU.tenant_id=='restore_fixture'))
            assert sku.name=='Synthetic restore SKU' and sku.version==1
    finally:engine.dispose()


def test_identical_source_receipt_replays_leave_backup_snapshot_unchanged(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'replay-seed.db'))
    try:
        migrate(engine);fixtures(engine);before=snapshot(engine)
        with Session(engine) as db:
            sku=db.scalar(select(SKU).where(SKU.tenant_id=='restore_fixture'))
            attribute=sku_attributes.save(db,USER,sku.id,'dispatch_lead_days',sku_attributes.Input(
                version=0,sku_version=1,value=0,owner_role='buyer',source_kind='manual',
                source_ref='Synthetic manual dispatch register',effective_on=date(2026,1,1),
                idempotency_key='00000000-0000-4000-8000-000000000046'))
            assert attribute['unchanged']
            raci=db.scalar(select(ProcessRACIRevision))
            _,unchanged=process_raci.record(db,USER,raci.map_id,1,{
                'revision':0,'map_head_version':1,'source_hash':raci.source_hash,'effective_on':'2026-01-01',
                'source_note':'Synthetic manual assignment','idempotency_key':'00000000-0000-4000-8000-000000000047',
                'assignments':[{'node_id':'synthetic-task','R':['buyer'],'A':'head','C':[],'I':[]}]})
            assert unchanged
            _,unchanged=rule_config.save(db,USER,'synthetic-preserved-rule',{
                'version':1,'enabled':False,'threshold':37,'schedule_minutes':0,
                'source_note':'Synthetic internal policy','idempotency_key':'00000000-0000-4000-8000-000000000049'})
            assert unchanged
            source=core_field_provenance.actual(db,USER,sku.id,'name')
            evidence=core_field_provenance.save(db,USER,sku.id,'name',core_field_provenance.Input(
                version=0,sku_version=1,field_value_hash=source['field_value_hash'],owner_role=None,
                source_system=None,source_ref=None,effective_on=None,idempotency_key='00000000-0000-4000-8000-000000000050'))
            assert evidence['unchanged'];db.commit()
        assert snapshot(engine)==before
    finally:engine.dispose()


def test_direct_mutation_proof_payloads_fit_current_migration_constraints(tmp_path,capsys):
    engine=create_engine('sqlite:///'+str(tmp_path/'guard-proof.db'))
    try:
        migrate(engine);append_only_proof(engine)
        assert 'core_field_history' in capsys.readouterr().out
    finally:engine.dispose()
