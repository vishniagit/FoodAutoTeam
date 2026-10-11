from tests.historical_operating_schema import post_v60_object
from datetime import date, datetime, timezone
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from sqlalchemy import create_engine, inspect, text, UniqueConstraint
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from apps.api.models import Base
from apps.api.process_map_models import ProcessMap
from apps.api.dashboard_history_models import DashboardSnapshot


def historical_metadata(obj,name,kind,reflected,compare_to):
    if post_v60_object(obj,name,kind):return False
    future_table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if future_table in {'order_payment_plans','order_payment_stages','order_payment_evidence','expected_payouts','bank_receipts','payout_reconciliation_events','sku_launch_requests','sku_launch_evidence','supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}:return False
    table_name=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if table_name in {'rule_config_evidence','core_field_provenance','core_field_history'}:return False
    if kind=='column' and table_name=='rules' and name=='config_version':return False
    if kind=='index' and name in {'ix_reviews_tenant_created_id','ix_content_cards_tenant_created_id','ix_ideas_tenant_created_id'}:return False
    future={'price_economics_policies','price_recommendation_evidence','supply_risk_evidence','catalog_quality_snapshots','process_uat_plans','process_uat_evidence','monthly_survey_evidence','monthly_adoption_reports','forecast_quality_policies','forecast_quality_evidence','forecast_quality_jobs','forecast_quality_job_deliveries','design_project_revisions','task_transition_facts','sku_attributes','sku_attribute_history','process_raci_revisions'}
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    if table in future:return False
    if kind=='column' and table=='price_change_reviews' and name=='economics_evidence_id':return False
    return name not in {'digest_schedules', 'digest_deliveries', 'import_defects', 'import_defect_decisions','receipt_evidence','lot_charge_allocations','sales_signal_policies','sales_signal_evaluations'} if kind == 'table' else getattr(getattr(obj, 'table', None), 'name', None) not in {'digest_schedules', 'digest_deliveries', 'import_defects', 'import_defect_decisions','receipt_evidence','lot_charge_allocations','sales_signal_policies','sales_signal_evaluations'}

HEAD = 'ae7825934a51'
PREVIOUS = 'dbe14c7c2a10'
TABLES = ('process_maps', 'process_map_versions', 'dashboard_snapshots')


@pytest.fixture(params=['sqlite', 'postgresql'])
def migrated(request, tmp_path):
    admin = None
    if request.param == 'postgresql':
        url = os.getenv('TEST_DATABASE_URL')
        if not url:
            pytest.skip('TEST_DATABASE_URL is not configured')
        schema = 'migration_v25_' + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine = create_engine(url, connect_args={'options': f'-csearch_path={schema}'})
    else:
        engine = create_engine('sqlite:///' + str(tmp_path / 'v25.db'))
    config = Config('alembic.ini')
    try:
        with engine.begin() as connection:
            config.attributes['connection'] = connection
            command.upgrade(config, PREVIOUS)
            command.upgrade(config, HEAD)
        yield engine, config
    finally:
        engine.dispose()
        if admin is not None:
            with admin.begin() as connection:
                connection.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def insert(connection, name):
    at = datetime.now(timezone.utc)
    values = {'id': name, 'tenant_id': 'synthetic', 'created_at': at}
    if name == 'process_maps':
        values.update(title='Synthetic map', version=1, current_version=1, creator='fixture',
                      idempotency_key='synthetic', fingerprint='a' * 64, updated_at=at)
    elif name == 'process_map_versions':
        values.update(map_id='process_maps', number=1, source_xml='<synthetic/>', source_sha256='a' * 64,
                      source_note='Synthetic source', normalized={'nodes': []}, lane_roles={}, mappings=[],
                      fingerprint='a' * 64, idempotency_key='synthetic', created_by='fixture')
    else:
        values.update(actor='fixture', roles=['head'], permissions=['tasks.read'], scope_hash='b' * 64,
                      as_of=at, period_start=date(2026, 10, 1), period_end=date(2026, 10, 6),
                      payload={'cards': []}, source_hash='c' * 64, request_hash='d' * 64,
                      idempotency_key='synthetic', updated_at=at)
    connection.execute(Base.metadata.tables[name].insert().values(**values))


def test_v25_empty_roundtrip_and_metadata_consistency(migrated):
    engine, config = migrated
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.downgrade(config, PREVIOUS)
        assert not set(TABLES) & set(inspect(connection).get_table_names())
        command.upgrade(config, HEAD)
        assert MigrationContext.configure(connection).get_current_revision() == HEAD
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True, 'include_object':historical_metadata}),Base.metadata) == []
        for name in TABLES:
            indexes = {(index['name'], tuple(index['column_names']), index['unique']) for index in inspect(connection).get_indexes(name) if not index.get('duplicates_constraint')}
            expected = {(index.name, tuple(column.name for column in index.columns), index.unique) for index in Base.metadata.tables[name].indexes}
            assert indexes == expected
            unique = {tuple(constraint['column_names']) for constraint in inspect(connection).get_unique_constraints(name)}
            expected_unique = {tuple(column.name for column in constraint.columns) for constraint in Base.metadata.tables[name].constraints if isinstance(constraint, UniqueConstraint)}
            assert unique == expected_unique


@pytest.mark.parametrize('names', [('process_maps',), ('process_map_versions',), ('dashboard_snapshots',), ('process_maps', 'process_map_versions')])
def test_v25_downgrade_preserves_each_populated_set_and_all_guards(migrated, names):
    engine, config = migrated
    with engine.begin() as connection:
        for name in names:
            insert(connection, name)
    with pytest.raises(RuntimeError, match='Cannot downgrade saved v25 records'):
        with engine.begin() as connection:
            config.attributes['connection'] = connection
            command.downgrade(config, PREVIOUS)
    with engine.connect() as connection:
        assert MigrationContext.configure(connection).get_current_revision() == HEAD
        assert set(TABLES) <= set(inspect(connection).get_table_names())
        for name in names:
            assert connection.scalar(text(f'SELECT COUNT(*) FROM {name}')) == 1


@pytest.mark.parametrize('name', ['process_map_versions', 'dashboard_snapshots'])
def test_v25_evidence_rejects_raw_sql_update_delete_and_remains_readable(migrated, name):
    engine, _ = migrated
    with engine.begin() as connection:
        insert(connection, name)
    for statement in (f"UPDATE {name} SET tenant_id='changed'", f'DELETE FROM {name}'):
        with pytest.raises(DatabaseError, match='append-only'):
            with engine.begin() as connection:
                connection.execute(text(statement))
    with engine.connect() as connection:
        assert connection.scalar(text(f'SELECT tenant_id FROM {name}')) == 'synthetic'


def test_v25_dashboard_orm_guard_precedes_sql_and_head_stays_mutable(migrated):
    engine, _ = migrated
    with engine.begin() as connection:
        insert(connection, 'dashboard_snapshots'); insert(connection, 'process_maps')
    with Session(engine) as db:
        snapshot = db.get(DashboardSnapshot, 'dashboard_snapshots')
        snapshot.payload = {'cards': [{'value': 'changed'}]}
        with pytest.raises(ValueError, match='immutable'):
            db.commit()
        db.rollback()
        db.delete(snapshot)
        with pytest.raises(ValueError, match='immutable'):
            db.commit()
        db.rollback()
        parent = db.get(ProcessMap, 'process_maps'); parent.version = 2; db.commit()
        assert parent.version == 2
