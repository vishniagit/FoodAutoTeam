"""Synthetic cooperative-writer concurrency; no application or live databases."""
from concurrent.futures import ThreadPoolExecutor,TimeoutError
from decimal import Decimal
import os
from threading import Event
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine,event,func,select,text
from sqlalchemy.orm import Session
from apps.api.catalog_matrix_models import SKUCodeAlias
from apps.api.models import SKU,Audit,Task
from apps.api.platform_models import PlatformCalcSetting,PlatformDataVersion
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.workspace_models import Idea
from apps.api.sku_launch_models import SKULaunchRequest
from apps.api.services import catalog_code_reservation as locks,sku_launch as launch
from apps.api.domains.catalog import ProductInput,create as catalog_create
from scripts.migration_templates.sku_launch_explicit import install

USER={'id':'author','tenant_id':'synthetic-a','roles':['product_manager']}


def setup(engine):
    with engine.begin() as conn:
        for model in (SKU,SKUCodeAlias,Idea,Audit,Task,TaskTransitionFact,PlatformCalcSetting,PlatformDataVersion):
            model.__table__.create(conn)
        install(conn)
    with Session(engine) as db:
        db.add(Idea(id='synthetic-idea',tenant_id=USER['tenant_id'],title='Synthetic approved idea',concept='Manual synthetic concept',status='approved',version=3,price=100,cost=50,fees_pct=20,min_margin_pct=10,components={}));db.commit()


def authored():
    return launch.Create(idea_id='synthetic-idea',idea_version=3,product={'code':'SHARED-53','name':'Synthetic declared SKU','category':'Synthetic','price':'10.01','cost':'2.03'},
        source_note='Synthetic manual launch',price_source_ref='Synthetic manual price',cost_source_ref='Synthetic manual cost',idempotency_key=uuid4())


@pytest.fixture
def sqlite(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'code-lock.db'),connect_args={'timeout':.05})
    setup(engine);yield engine;engine.dispose()


def test_sorted_canonical_code_set_and_bounded_generator():
    assert locks.canonical_codes([' b-1 ','A-1','a-1'])==('A-1','B-1')
    assert locks.advisory_key('tenant','a-1')==locks.advisory_key('tenant',' A-1 ')
    assert locks.advisory_key('tenant','a-1')!=locks.advisory_key('foreign','a-1')
    assert -(2**63)<=locks.advisory_key('tenant','a-1')<2**63
    examined=[]
    def values():
        for index in range(10000):examined.append(index);yield 'A-'+str(index)
    with pytest.raises(HTTPException) as error:locks.canonical_codes(values())
    assert error.value.status_code==422 and len(examined)==501


@pytest.mark.parametrize('code',['x','../x','A/B',' A B ',None,True,'ß'*64])
def test_invalid_code_never_enters_lock_namespace(code):
    with pytest.raises(HTTPException) as error:locks.canonical_code(code)
    assert error.value.status_code==422


def test_sqlite_cooperative_writer_cannot_pass_uncommitted_reservation(sqlite):
    with Session(sqlite) as owner:
        result=launch.create(owner,USER,authored())
        with Session(sqlite) as competing:
            with pytest.raises(HTTPException) as error:locks.guard_codes(competing,USER['tenant_id'],['shared-53'])
            assert error.value.status_code==409;competing.rollback()
        owner.commit()
        with Session(sqlite) as competing:
            with pytest.raises(HTTPException) as error:catalog_create(ProductInput.model_validate(authored().product.model_dump()),USER,competing)
            assert error.value.status_code==409;competing.rollback()
            assert competing.scalar(select(func.count()).select_from(SKU))==0
            assert competing.get(SKULaunchRequest,result['id']).version==1


def test_guard_internal_owner_allowance_is_precise_and_not_foreign_override(sqlite):
    with Session(sqlite) as db:
        result=launch.create(db,USER,authored());db.commit()
        for override in (None,result['id']):
            with pytest.raises(HTTPException):locks.guard_codes(db,USER['tenant_id'],['SHARED-53'],owner_request_id=override)
            db.rollback()
        launch.action(db,USER,result['id'],launch.Action(version=1,action='approve',reason='Synthetic internal approval',idempotency_key=uuid4()));db.commit()
        assert locks.guard_codes(db,USER['tenant_id'],['SHARED-53'],owner_request_id=result['id'])==('SHARED-53',)
        db.rollback()
        with pytest.raises(HTTPException):locks.guard_codes(db,USER['tenant_id'],['SHARED-53'],owner_request_id='foreign-request')
        db.rollback()
        created=launch.action(db,USER,result['id'],launch.Action(version=2,action='create_draft',reason='Synthetic explicit draft',idempotency_key=uuid4()));db.commit()
        assert locks.guard_codes(db,USER['tenant_id'],['SHARED-53'],existing_sku_id=created['sku_id'])==('SHARED-53',)
        db.rollback()
        with pytest.raises(HTTPException):locks.guard_codes(db,USER['tenant_id'],['SHARED-53'],owner_request_id=result['id'])
        db.rollback()


@pytest.fixture
def postgres():
    raw=os.getenv('TEST_DATABASE_URL')
    if not raw:pytest.skip('TEST_DATABASE_URL not configured')
    schema='launch_code_'+uuid4().hex;admin=create_engine(raw)
    with admin.begin() as conn:conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine=create_engine(raw,connect_args={'options':f'-csearch_path={schema} -c lock_timeout=5s'})
    try:setup(engine);yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def test_native_launch_reservation_serializes_catalog_creation_and_preserves_tenant(postgres):
    waiting=Event()
    def watch(_conn,_cursor,statement,_params,_context,_many):
        if 'pg_advisory_xact_lock' in statement:waiting.set()
    def competing():
        with Session(postgres) as db:
            try:catalog_create(ProductInput.model_validate(authored().product.model_dump()),USER,db)
            except HTTPException as error:db.rollback();return error.status_code,error.detail
            return 201,None
    with ThreadPoolExecutor(max_workers=1) as pool, Session(postgres) as owner:
        launch.create(owner,USER,authored())
        event.listen(postgres,'before_cursor_execute',watch)
        try:
            future=pool.submit(competing);assert waiting.wait(5)
            with pytest.raises(TimeoutError):future.result(timeout=.05)
            # Same code, another tenant must remain independently writable.
            with Session(postgres) as foreign:
                catalog_create(ProductInput.model_validate(authored().product.model_dump()),{**USER,'tenant_id':'synthetic-b'},foreign)
            owner.commit()
            assert future.result(timeout=5)==(409,'Внутренний код зарезервирован другой заявкой')
        finally:event.remove(postgres,'before_cursor_execute',watch)
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(SKU).where(SKU.tenant_id==USER['tenant_id']))==0
        assert db.scalar(select(func.count()).select_from(SKU).where(SKU.tenant_id=='synthetic-b'))==1


def test_native_catalog_creation_first_blocks_later_reservation(postgres):
    waiting=Event()
    def watch(_conn,_cursor,statement,_params,_context,_many):
        if 'pg_advisory_xact_lock' in statement:waiting.set()
    def competing():
        with Session(postgres) as db:
            try:launch.create(db,USER,authored());db.commit()
            except HTTPException as error:db.rollback();return error.status_code,error.detail
            return 201,None
    with ThreadPoolExecutor(max_workers=1) as pool, Session(postgres) as owner:
        locks.guard_codes(owner,USER['tenant_id'],['SHARED-53'])
        owner.add(SKU(tenant_id=USER['tenant_id'],code='SHARED-53',name='Synthetic prior catalog draft',category='Synthetic',stock=0,price=Decimal('10.01'),cost=Decimal('2.03')));owner.flush()
        event.listen(postgres,'before_cursor_execute',watch)
        try:
            future=pool.submit(competing);assert waiting.wait(5)
            with pytest.raises(TimeoutError):future.result(timeout=.05)
            owner.commit()
            assert future.result(timeout=5)==(409,'Внутренний код уже занят товаром')
        finally:event.remove(postgres,'before_cursor_execute',watch)
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(SKULaunchRequest))==0
