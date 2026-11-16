from tests.historical_operating_schema import post_v60_object, historical_table
from importlib import import_module
import os
from uuid import uuid4
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine,inspect,select,text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session
from apps.api.models import Base,SKU,Rule,now
from apps.api.sku_launch_models import SKULaunchRequest as Request,SKULaunchEvidence as Evidence

HEAD='c953be237470';PARENT='c952ad126360'
FUTURE={'supplier_sku_conditions','supplier_sku_condition_history','manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions','buyer_threads','buyer_messages','buyer_thread_events','shipment_plans','shipment_evidence','personal_delivery_policies','personal_deliveries','personal_delivery_events','automatic_capture_policies','automatic_capture_configurations','automatic_capture_evidence','access_policies','access_policy_evidence'}

def historical_metadata(obj,name,kind,*_):
    if post_v60_object(obj,name,kind):return False
    table=name if kind=='table' else getattr(getattr(obj,'table',None),'name',None)
    return table not in FUTURE



@pytest.fixture(params=['sqlite','postgresql'])
def database(request,tmp_path):
    admin=None;schema=None
    if request.param=='sqlite':engine=create_engine('sqlite:///'+str(tmp_path/'v53.db'))
    else:
        raw=os.getenv('TEST_DATABASE_URL')
        if not raw:pytest.skip('TEST_DATABASE_URL not configured')
        schema='launch_migration_'+uuid4().hex;admin=create_engine(raw)
        with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
        engine=create_engine(raw,connect_args={'options':f'-csearch_path={schema}'})
    try:yield engine
    finally:
        engine.dispose()
        if admin:
            with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            admin.dispose()


def migrate(engine,revision,downgrade=False):
    config=Config('alembic.ini')
    with engine.begin() as conn:
        config.attributes['connection']=conn
        (command.downgrade if downgrade else command.upgrade)(config,revision)


def values(table):
    stamp=now()
    if table=='sku_launch_requests':
        return dict(id='synthetic-request',tenant_id='migration',idea_id='synthetic-idea',idea_version=3,internal_code='SYNTHETIC-53',actor='synthetic',
            idempotency_key=str(uuid4()),request_hash='a'*64,source_hash='b'*64,grounds={'synthetic':True},product={'synthetic':True},status='pending',version=1,sku_id=None,created_at=stamp,updated_at=stamp)
    return dict(id='synthetic-event',tenant_id='migration',request_id='synthetic-request',version=1,action='created',actor='synthetic',idempotency_key=str(uuid4()),
        request_hash='a'*64,previous_hash=None,fingerprint='b'*64,snapshot={'synthetic':True},created_at=stamp)


def test_actual_v53_empty_roundtrip_metadata_and_indexes(database):
    migrate(database,HEAD)
    with database.connect() as conn:
        assert MigrationContext.configure(conn).get_current_revision()==HEAD
        assert compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True,'include_object':historical_metadata}),Base.metadata)==[]
        indexes={row['name'] for row in inspect(conn).get_indexes('sku_launch_requests') if not row.get('duplicates_constraint')}
        assert indexes=={'ix_launch_page'}
        assert {row['name'] for row in inspect(conn).get_unique_constraints('sku_launch_requests')}=={'uq_launch_reserved_code','uq_launch_approved_idea','uq_launch_request_key'}
        assert {row['name'] for row in inspect(conn).get_indexes('sku_launch_evidence') if not row.get('duplicates_constraint')}=={'ix_launch_history'}
    migrate(database,PARENT,True);migrate(database,HEAD)


def test_actual_v53_upgrade_preserves_existing_sku_and_rule(database):
    migrate(database,PARENT)
    with Session(database) as db:
        db.execute(historical_table(db.connection(), SKU).insert().values(id='legacy-sku',tenant_id='migration',code='LEGACY',name='Legacy registered name',category='Legacy',stock=9,price='25.13',cost='4.01',status='active',version=7))
        db.add(Rule(id='legacy-rule',tenant_id='migration',kind='stock_low',enabled=False,threshold=777,schedule_minutes=0));db.commit()
    with database.connect() as conn:
        sku=dict(conn.execute(select(historical_table(conn, SKU))).mappings().one());rule=dict(conn.execute(select(Rule.__table__)).mappings().one())
    migrate(database,HEAD)
    with database.connect() as conn:
        assert dict(conn.execute(select(historical_table(conn, SKU))).mappings().one())==sku
        assert dict(conn.execute(select(Rule.__table__)).mappings().one())==rule
        assert conn.scalar(text('SELECT COUNT(*) FROM sku_launch_requests'))==0


@pytest.mark.parametrize('table',['sku_launch_requests','sku_launch_evidence'])
def test_actual_v53_each_populated_table_blocks_downgrade_before_ddl(database,table):
    migrate(database,HEAD)
    model=Request if table=='sku_launch_requests' else Evidence
    with database.begin() as conn:conn.execute(model.__table__.insert().values(**values(table)))
    with pytest.raises(RuntimeError,match='cannot be downgraded'):migrate(database,PARENT,True)
    with database.connect() as conn:
        assert MigrationContext.configure(conn).get_current_revision()==HEAD
        assert {'sku_launch_requests','sku_launch_evidence'}<=set(inspect(conn).get_table_names())
        assert conn.scalar(text('SELECT COUNT(*) FROM '+table))==1


def test_actual_v53_sql_guards_and_safe_lifecycle_column_update(database):
    migrate(database,HEAD)
    with database.begin() as conn:
        conn.execute(Request.__table__.insert().values(**values('sku_launch_requests')))
        conn.execute(Evidence.__table__.insert().values(**values('sku_launch_evidence')))
    for sql in ["UPDATE sku_launch_requests SET internal_code='CHANGED'","UPDATE sku_launch_requests SET grounds='{}'",'DELETE FROM sku_launch_requests',"UPDATE sku_launch_evidence SET fingerprint='changed'",'DELETE FROM sku_launch_evidence']:
        with pytest.raises(DatabaseError):
            with database.begin() as conn:conn.execute(text(sql))
    with database.begin() as conn:conn.execute(text("UPDATE sku_launch_requests SET status='approved',version=2"))
    with database.connect() as conn:
        assert conn.scalar(text('SELECT version FROM sku_launch_requests'))==2
        assert conn.scalar(text('SELECT COUNT(*) FROM sku_launch_evidence'))==1


def test_actual_revision_is_explicit_and_does_not_import_mutable_metadata():
    module=import_module('apps.api.migrations.versions.c953be237470_sku_launch')
    assert module.revision==HEAD and module.down_revision==PARENT
    assert not hasattr(module,'Base') and not hasattr(module,'LaunchBase')
