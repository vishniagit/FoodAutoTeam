from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session
from apps.api.models import Base, SKU, Task, Audit
from apps.api.workspace_models import ProductLink, ProductPolicy
from apps.api.defect_models import DataDefect
from apps.api.calendar_models import BusinessCalendar
from apps.api.catalog_quality_models import CatalogQualitySnapshot
from apps.api.services import catalog_quality_runtime as service
from apps.api.domains import paged_lists
from apps.api.security import actor

AT=datetime(2030,1,16,10,tzinfo=timezone.utc)
USER={'id':'actor','tenant_id':'one','roles':['product_manager']}


@pytest.fixture
def source(tmp_path,monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT)
    monkeypatch.setattr(paged_lists,'now',lambda:AT+timedelta(hours=1))
    engine=create_engine('sqlite:///'+str(tmp_path/'quality.db'))
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for tenant in ('one','two'):
            for offset in range(3):
                db.add(SKU(id=f'{tenant}-{offset}',tenant_id=tenant,code=f'code-{offset}',name='Private name',category='food',price=Decimal('12345.67'),cost=Decimal('9876.54'),stock=7,status='archived' if offset==2 else 'active',channels=['WB']))
            db.add(ProductPolicy(tenant_id=tenant,sku_id=f'{tenant}-0',price_floor=Decimal('5555.55'),price_ceiling=99999,is_marked=False,is_vet_controlled=False))
            for system in ('onec','wb'):
                db.add(ProductLink(tenant_id=tenant,sku_id=f'{tenant}-0',system=system,account='secret-cabinet',external_id='private-external-'+system,status='confirmed'))
            db.add(ProductLink(tenant_id=tenant,sku_id=f'{tenant}-1',system='wb',account='other',external_id='suggested',status='suggested'))
            db.add(Task(id=tenant,tenant_id=tenant,title='Private task',role='buyer',status='open',due_at=AT))
            db.add(DataDefect(id=tenant,tenant_id=tenant,fingerprint=tenant,source_sha256='a'*64,config_hash='b'*64,catalog_hash='c'*64,row_number=100,kind='invalid_ean',details={'raw':'private'},owner_role='product_manager',task_id=tenant))
        db.commit()
    yield engine
    engine.dispose()


def count(engine,model):
    with Session(engine) as db:return db.scalar(select(func.count()).select_from(model))


def test_readonly_point_uses_actual_owners_confirmed_systems_and_no_private_finance(source):
    statements=[]
    def record(_c,_x,s,*_):statements.append(s)
    event.listen(source,'before_cursor_execute',record)
    value=service.preview(source,USER)
    event.remove(source,'before_cursor_execute',record)
    point=value['point']
    assert (point['sku_total'],point['sku_complete'],point['complete_pct'])==(2,1,'50.0')
    assert point['import_defects']==[{'state':'open','kind':'invalid_ean','owner_role':'buyer','count':1}]
    assert {tuple(row.values()) for row in point['sku_defects']}=={('sku_link_missing','onec','finance',1),('sku_link_missing','wb','marketplace_manager',1),('compliance_unclassified','','product_manager',1)}
    encoded=json.dumps(value)
    for secret in ('9876.54','12345.67','5555.55','secret-cabinet','private-external','Private name','private','stock'):
        assert secret not in encoded
    assert not any(column in s for s in statements for column in ('skus.cost','skus.price','product_policies.price_floor','product_links.account','import_defects.details'))
    assert count(source,CatalogQualitySnapshot)==count(source,Audit)==0


def test_invalid_channels_are_explicit_unknown_not_partial_measurement(source):
    with Session(source) as db:db.get(SKU,'one-1').channels=['Unregistered'];db.commit()
    value=service.preview(source,USER)
    assert value['point']['sku_total'] is None
    assert value['source_summary']['reasons']==['invalid_structural_source']


def test_auth_pending_mutation_is_not_discarded(source):
    with Session(source) as db:
        db.add(SKU(tenant_id='one',code='pending',name='Pending',category='food',stock=1,price=1,cost=1))
        with pytest.raises(HTTPException) as error:service.finish_auth_reads(db)
        assert error.value.status_code==409 and len(db.new)==1


def test_snapshot_explicit_sqlite_read_boundary_and_rollback_write(source):
    statements=[]
    def record(_c,_x,s,*_):statements.append(s)
    event.listen(source,'before_cursor_execute',record)
    service.preview(source,USER)
    assert statements[0]=='BEGIN'
    statements.clear()
    with pytest.raises(RuntimeError):
        with service.snapshot(source,write=True) as db:
            db.add(BusinessCalendar(tenant_id='one',timezone='UTC'));db.flush();raise RuntimeError('rollback')
    assert statements[0]=='BEGIN IMMEDIATE'
    event.remove(source,'before_cursor_execute',record)
    with Session(source) as db:assert db.scalar(select(BusinessCalendar)) is None


def test_empty_catalog_is_no_denominator_not_zero_percent(source):
    user={**USER,'tenant_id':'empty'}
    value=service.preview(source,user)['point']
    assert value['sku_total']==0 and value['sku_complete']==0 and value['complete_pct'] is None
    assert value['import_total']==0


def test_sqlite_wal_transaction_snapshot_never_mixes_independent_source_commits(source):
    with source.connect() as connection:connection.exec_driver_sql('PRAGMA journal_mode=WAL')
    with service.snapshot(source) as db:
        before=service.collect(db,USER)
        with Session(source) as writer:
            writer.get(SKU,'one-1').status='archived';writer.get(Task,'one').role='finance';writer.commit()
        during=service.collect(db,USER)
        assert during['point']['source_hash']==before['point']['source_hash']
        assert during['point']['sku_total']==2
        assert during['point']['import_defects'][0]['owner_role']=='buyer'
    after=service.preview(source,USER)
    assert after['point']['sku_total']==1
    assert after['point']['import_defects'][0]['owner_role']=='finance'


def test_fresh_postgresql_connection_uses_local_repeatable_read_and_readonly(monkeypatch):
    calls=[]
    class Transaction:
        is_active=True
        def commit(self):calls.append('commit');self.is_active=False
        def rollback(self):calls.append('rollback');self.is_active=False
    class Connection:
        dialect=type('Dialect',(),{'name':'postgresql'})()
        def __enter__(self):return self
        def __exit__(self,*_):calls.append('close')
        def execution_options(self,**kwargs):calls.append(kwargs);return self
        def begin(self):calls.append('begin');return Transaction()
        def exec_driver_sql(self,sql):calls.append(sql)
    class Engine:
        def connect(self):calls.append('connect');return Connection()
    class FakeSession:
        def __init__(self,**_):pass
        def __enter__(self):return self
        def __exit__(self,*_):pass
        def flush(self):calls.append('flush')
    monkeypatch.setattr(service,'Session',FakeSession)
    with service.snapshot(Engine()):pass
    assert calls==['connect',{'isolation_level':'REPEATABLE READ'},'begin','SET TRANSACTION READ ONLY','commit','close']
    calls.clear()
    with pytest.raises(RuntimeError):
        with service.snapshot(Engine(),write=True):raise RuntimeError('abort')
    assert calls==['connect',{'isolation_level':'REPEATABLE READ'},'begin','rollback','close']


def test_unknown_persisted_import_classification_is_not_a_valid_group(source):
    with Session(source) as db:db.get(DataDefect,'one').kind='unknown_new_kind';db.commit()
    value=service.preview(source,USER)
    assert value['point']['state']=='insufficient_data'
    assert value['point']['import_total'] is None
    assert value['point']['import_defects']==[]
    assert value['source_summary']['reasons']==['invalid_structural_source']
