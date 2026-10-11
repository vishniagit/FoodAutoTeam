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
from apps.api.domains.catalog_quality import router, CaptureInput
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


def body(value):
    return CaptureInput(expected_source_hash=value['point']['source_hash'],business_date=value['point']['business_date'])


def client(engine,user=USER):
    app=FastAPI();app.state.engine=engine;app.include_router(router)
    app.dependency_overrides[actor]=lambda:user
    return TestClient(app)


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


def test_capture_exact_sources_and_replay_dedup_even_timestamp_changes(source,monkeypatch):
    value=service.preview(source,USER); saved=service.capture(source,USER,body(value))
    monkeypatch.setattr(service,'now',lambda:AT+timedelta(minutes=1))
    replay=service.capture(source,USER,body(value))
    assert replay['id']==saved['id'] and replay['unchanged'] and not saved['unchanged']
    assert replay['point']['captured_at']==saved['point']['captured_at']
    assert count(source,CatalogQualitySnapshot)==count(source,Audit)==1


@pytest.mark.parametrize('change',['link','channel','compliance','owner','defect_status','day','timezone'])
def test_capture_source_or_business_clock_change_conflicts_without_rows(source,monkeypatch,change):
    value=service.preview(source,USER)
    with Session(source) as db:
        if change=='link':db.scalar(select(ProductLink).where(ProductLink.tenant_id=='one',ProductLink.system=='wb',ProductLink.status=='confirmed')).status='suggested'
        elif change=='channel':db.get(SKU,'one-1').channels=['Ozon']
        elif change=='compliance':db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id=='one')).is_marked=True
        elif change=='owner':db.get(Task,'one').role='finance'
        elif change=='defect_status':db.get(DataDefect,'one').status='resolved'
        elif change=='timezone':db.add(BusinessCalendar(tenant_id='one',timezone='UTC'))
        db.commit()
    if change=='day':monkeypatch.setattr(service,'now',lambda:AT+timedelta(days=1))
    with pytest.raises(HTTPException) as error:service.capture(source,USER,body(value))
    assert error.value.status_code==409
    assert count(source,CatalogQualitySnapshot)==count(source,Audit)==0


def test_private_finance_only_change_does_not_invalidate_structural_source(source):
    value=service.preview(source,USER)
    with Session(source) as db:
        db.get(SKU,'one-0').cost=999; db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id=='one')).price_floor=999;db.commit()
    assert service.capture(source,USER,body(value))['unchanged'] is False


@pytest.mark.parametrize('roles',[['viewer'],['buyer'],[]])
def test_capture_requires_catalog_write_even_though_quality_read_is_broad(source,roles):
    user={**USER,'roles':roles}
    assert client(source,user).post('/catalog-quality/capture',json=body(service.preview(source,USER)).model_dump(mode='json')).status_code==403
    assert count(source,CatalogQualitySnapshot)==0


def test_http_tenant_history_detail_cursor_and_no_store(source):
    own=service.capture(source,USER,body(service.preview(source,USER)))
    other={**USER,'tenant_id':'two'}; service.capture(source,other,body(service.preview(source,other)))
    api=client(source)
    assert api.get('/catalog-quality/'+own['id']).headers['cache-control']=='no-store'
    history=api.get('/catalog-quality/history?limit=1').json()
    assert [row['id'] for row in history['items']]==[own['id']]
    assert not history['has_more']
    assert client(source,other).get('/catalog-quality/'+own['id']).status_code==404
    assert api.get('/catalog-quality/preview').headers['cache-control']=='no-store'
    assert api.get('/catalog-quality/weeks?weeks=13').status_code==422
    assert api.post('/catalog-quality/capture',json={**body(service.preview(source,USER)).model_dump(mode='json'),'timezone':'UTC'}).status_code==422


def test_history_cursor_is_tenant_bound_and_bounded(source):
    api=client(source)
    for offset in range(3):
        with Session(source) as db:
            db.get(DataDefect,'one').kind=('invalid_ean','numeric_identifier','missing_code')[offset];db.commit()
        service.capture(source,USER,body(service.preview(source,USER)))
    first=api.get('/catalog-quality/history?limit=1').json()
    second=api.get('/catalog-quality/history',params={'limit':1,'cursor':first['next_cursor']}).json()
    assert first['items'][0]['id']!=second['items'][0]['id'] and first['has_more']
    assert client(source,{**USER,'tenant_id':'two'}).get('/catalog-quality/history',params={'cursor':first['next_cursor']}).status_code==422


def test_cap_unknown_values_bound_hash_to_actual_diagnostics(source,monkeypatch):
    caps={**service.CAPS,'skus':1};monkeypatch.setattr(service,'CAPS',caps)
    value=service.preview(source,USER)
    assert value['point']['state']=='insufficient_data'
    assert all(value['point'][key] is None for key in ('sku_total','sku_complete','complete_pct','import_total'))
    assert value['point']['cohort_hash']=='' and value['source_summary']['reasons']==['skus_source_limit_exceeded']
    saved=service.capture(source,USER,body(value))
    assert service.capture(source,USER,body(value))['id']==saved['id']
    # A different capped observation is not the same unknown measurement.
    monkeypatch.setattr(service,'CAPS',{**caps,'links':1})
    changed=service.preview(source,USER)
    assert changed['point']['source_hash']!=value['point']['source_hash']
    with pytest.raises(HTTPException) as error:service.capture(source,USER,body(value))
    assert error.value.status_code==409


def test_invalid_channels_are_explicit_unknown_not_partial_measurement(source):
    with Session(source) as db:db.get(SKU,'one-1').channels=['Unregistered'];db.commit()
    value=service.preview(source,USER)
    assert value['point']['sku_total'] is None
    assert value['source_summary']['reasons']==['invalid_structural_source']


def test_append_only_orm_update_and_delete(source):
    saved=service.capture(source,USER,body(service.preview(source,USER)))
    with Session(source) as db:
        row=db.get(CatalogQualitySnapshot,saved['id']);row.state='changed'
        with pytest.raises(ValueError,match='append-only'):db.commit()
        db.rollback();db.delete(db.get(CatalogQualitySnapshot,saved['id']))
        with pytest.raises(ValueError,match='append-only'):db.commit()
    assert count(source,CatalogQualitySnapshot)==1


def test_capture_audit_failure_rolls_back_point(source,monkeypatch):
    value=service.preview(source,USER)
    def fail(*_):raise RuntimeError('synthetic audit failure')
    monkeypatch.setattr(service,'log',fail)
    with pytest.raises(RuntimeError):service.capture(source,USER,body(value))
    assert count(source,CatalogQualitySnapshot)==count(source,Audit)==0


def test_midnight_after_insert_rolls_back_point_and_audit(source,monkeypatch):
    value=service.preview(source,USER); times=iter((AT,AT+timedelta(days=1)))
    monkeypatch.setattr(service,'now',lambda:next(times))
    with pytest.raises(HTTPException) as error:service.capture(source,USER,body(value))
    assert error.value.status_code==409
    assert count(source,CatalogQualitySnapshot)==count(source,Audit)==0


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


def test_week_latest_point_gaps_cohort_change_and_timezone_incompatibility(source,monkeypatch):
    def save(at):
        monkeypatch.setattr(service,'now',lambda:at)
        return service.capture(source,USER,body(service.preview(source,USER)))
    save(AT-timedelta(weeks=2))
    save(AT-timedelta(weeks=1))
    with Session(source) as db:
        db.add(ProductLink(tenant_id='one',sku_id='one-1',system='onec',account='one',external_id='extra-onec',status='confirmed'))
        db.add(ProductLink(tenant_id='one',sku_id='one-1',system='wb',account='one',external_id='extra-wb',status='confirmed'));db.commit()
    latest=save(AT-timedelta(weeks=1)+timedelta(hours=1))
    save(AT)
    with service.snapshot(source) as db:result=service.weeks(db,USER,3)
    assert result['history_points_read']==3
    assert result['weeks'][1]['point']['captured_at']==latest['point']['captured_at']
    assert result['weeks'][1]['completeness_delta_percentage_points']=='50.0'
    assert result['weeks'][2]['completeness_delta_percentage_points']=='0.0'
    with Session(source) as db:db.add(BusinessCalendar(tenant_id='one',timezone='UTC'));db.commit()
    with service.snapshot(source) as db:changed=service.weeks(db,USER,3)
    assert changed['timezone']=='UTC'
    assert changed['weeks'][2]['point']['basis']['timezone']=='Europe/Moscow'
    assert changed['weeks'][2]['completeness_delta_percentage_points'] is None
    assert changed['weeks'][2]['comparison_missing_reason']=='incompatible_basis_or_cohort'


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


def test_same_cap_reason_changed_scanned_count_is_bound_not_deduped(source,monkeypatch):
    monkeypatch.setattr(service,'CAPS',{**service.CAPS,'skus':1})
    before=service.preview(source,USER)
    with Session(source) as db:
        db.delete(db.scalar(select(ProductLink).where(ProductLink.tenant_id=='one',ProductLink.system=='wb',ProductLink.status=='confirmed')));db.commit()
    after=service.preview(source,USER)
    assert before['source_summary']['reasons']==after['source_summary']['reasons']
    assert before['source_summary']['confirmed_link_rows_scanned']==2
    assert after['source_summary']['confirmed_link_rows_scanned']==1
    assert before['point']['source_hash']!=after['point']['source_hash']
    with pytest.raises(HTTPException) as error:service.capture(source,USER,body(before))
    assert error.value.status_code==409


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
