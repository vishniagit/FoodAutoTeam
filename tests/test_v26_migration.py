from tests.historical_operating_schema import post_v60_object
from datetime import datetime, timezone
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from sqlalchemy import create_engine, inspect, text, UniqueConstraint
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session, defer
from apps.api.models import Base
from apps.api.digest_models import DigestSchedule, DigestDelivery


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
    return not (kind == 'column' and name == 'sections' and obj.table.name == 'digest_deliveries') and (name not in {'import_defects','import_defect_decisions','receipt_evidence','lot_charge_allocations','sales_signal_policies','sales_signal_evaluations'} if kind == 'table' else getattr(getattr(obj, 'table', None), 'name', None) not in {'import_defects','import_defect_decisions','receipt_evidence','lot_charge_allocations','sales_signal_policies','sales_signal_evaluations'})

HEAD = 'c871df3e90a2'
PREVIOUS = 'ae7825934a51'
TABLES = ('digest_schedules', 'digest_deliveries')


@pytest.fixture(params=['sqlite', 'postgresql'])
def migrated(request, tmp_path):
    admin = None
    if request.param == 'postgresql':
        url = os.getenv('TEST_DATABASE_URL')
        if not url:
            pytest.skip('TEST_DATABASE_URL is not configured')
        schema = 'migration_v26_' + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA {schema}'))
        engine = create_engine(url, connect_args={'options': f'-csearch_path={schema}'})
    else:
        engine = create_engine('sqlite:///' + str(tmp_path / 'v26.db'))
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
    values['updated_at'] = at
    if name == 'digest_schedules':
        values.update(role='head')
    else:
        values.update(role='head', policy_id='synthetic', policy_version=1,
                      frequency='daily', window_key='2026-10-06', timezone='Europe/Moscow',
                      period_start=at, period_end=at, as_of=at, counts={}, links=[], financials={},
                      scope_hash='a' * 64, source_hash='b' * 64, notification_id='synthetic')
    connection.execute(Base.metadata.tables[name].insert().values(**values))


def test_v26_empty_roundtrip_and_metadata_consistency(migrated):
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


@pytest.mark.parametrize('names', [('digest_schedules',), ('digest_deliveries',), ('digest_schedules', 'digest_deliveries')])
def test_v26_downgrade_preserves_each_populated_set_and_all_guards(migrated, names):
    engine, config = migrated
    with engine.begin() as connection:
        for name in names:
            insert(connection, name)
    with pytest.raises(RuntimeError, match='Cannot downgrade saved v26 records'):
        with engine.begin() as connection:
            config.attributes['connection'] = connection
            command.downgrade(config, PREVIOUS)
    with engine.connect() as connection:
        assert MigrationContext.configure(connection).get_current_revision() == HEAD
        assert set(TABLES) <= set(inspect(connection).get_table_names())
        for name in names:
            assert connection.scalar(text(f'SELECT COUNT(*) FROM {name}')) == 1


@pytest.mark.parametrize('name', ['digest_deliveries'])
def test_v26_evidence_rejects_raw_sql_update_delete_and_remains_readable(migrated, name):
    engine, _ = migrated
    with engine.begin() as connection:
        insert(connection, name)
    for statement in (f"UPDATE {name} SET tenant_id='changed'", f'DELETE FROM {name}'):
        with pytest.raises(DatabaseError, match='append-only'):
            with engine.begin() as connection:
                connection.execute(text(statement))
    with engine.connect() as connection:
        assert connection.scalar(text(f'SELECT tenant_id FROM {name}')) == 'synthetic'


def test_v26_delivery_orm_guard_rolls_back_and_schedule_stays_mutable(migrated):
    engine, _ = migrated
    with engine.begin() as connection:
        insert(connection, 'digest_deliveries'); insert(connection, 'digest_schedules')
    with Session(engine) as db:
        delivery = db.get(DigestDelivery, 'digest_deliveries', options=[defer(DigestDelivery.sections, raiseload=True)])
        delivery.counts = {'changed': 1}
        with pytest.raises(ValueError, match='append-only'):
            db.commit()
        db.rollback()
        assert db.scalar(text('SELECT counts FROM digest_deliveries')) in ('{}', {})
        db.expunge(delivery)
        delivery = db.get(DigestDelivery, 'digest_deliveries', options=[defer(DigestDelivery.sections, raiseload=True)])
        db.delete(delivery)
        with pytest.raises(ValueError, match='append-only'):
            db.commit()
        db.rollback()
        schedule = db.get(DigestSchedule, 'digest_schedules'); schedule.version = 2; db.commit()
        assert schedule.version == 2


def test_v26_failed_mutation_rolls_back_other_writes(migrated):
    engine, _ = migrated
    with engine.begin() as connection:
        insert(connection, 'digest_deliveries'); insert(connection, 'digest_schedules')
    with pytest.raises(DatabaseError, match='append-only'):
        with engine.begin() as connection:
            connection.execute(text('UPDATE digest_schedules SET version=2'))
            connection.execute(text("UPDATE digest_deliveries SET role='buyer'"))
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT version FROM digest_schedules')) == 1
        assert connection.scalar(text('SELECT role FROM digest_deliveries')) == 'head'
