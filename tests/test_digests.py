from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from threading import Barrier

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, event, insert, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api import security
from apps.api.digest_models import DigestDelivery, DigestSchedule
from apps.api.domains import digests
from apps.api.models import Base, Notification, SKU, Task
from apps.api.services import digests as service
from apps.api.workspace_models import FinanceLine, ProductPolicy, Review, SalesDay

AT = datetime(2030, 1, 7, 9, tzinfo=timezone.utc)  # Monday


@pytest.fixture
def digest(tmp_path, monkeypatch):
    engine = create_engine('sqlite:///'+str(tmp_path/'digests.db'), connect_args={'check_same_thread': False, 'timeout': 10})
    Base.metadata.create_all(engine)
    monkeypatch.setattr(service,'now',lambda:AT)
    monkeypatch.setattr(digests,'now',lambda:AT)
    with Session(engine) as db:
        for tenant in ['one','two']:
            for role in ['buyer','finance','head','admin']:
                db.add(Task(tenant_id=tenant, role=role, title='PRIVATE TASK SUBJECT', status='open', due_at=AT-timedelta(seconds=1), updated_at=AT-timedelta(days=1)))
                db.add(Notification(tenant_id=tenant, role=role, title='PRIVATE ALERT SUBJECT', kind='event', object_ref=role))
            db.add(SKU(id=tenant, tenant_id=tenant, code=tenant, name='Synthetic SKU', category='manual', stock=1, price=100, cost=20))
            for article, amount in [('revenue','100.01'),('cost','-30.02')]:
                db.add(FinanceLine(tenant_id=tenant, sku_id=tenant, day=AT.date()-timedelta(days=1), batch_id='synthetic', source_id=article,
                    channel='manual',account='PRIVATE ACCOUNT', article=article, amount=Decimal(amount), quantity=1))
        db.commit()
    app=FastAPI(); app.state.engine=engine; app.include_router(digests.router)
    user={'id':'test','roles':['head'],'tenant_id':'one','demo':False}
    app.dependency_overrides[security.actor]=lambda:user
    with TestClient(app) as client:
        yield client,engine,user
    engine.dispose()


def configure(client,role='buyer',version=0,**settings):
    return client.put('/team-digests/policies/'+role,json={'version':version,'enabled':True,'daily_enabled':True,'timezone':'UTC',**settings})


def test_defaults_disabled_config_permission_cas_validation(digest):
    client,_,user=digest
    policies=client.get('/team-digests/policies').json()
    assert len(policies['items'])==10 and policies['can_configure']
    assert all(row['version']==0 and not row['enabled'] and not row['daily_enabled'] and not row['weekly_enabled'] for row in policies['items'])
    first=configure(client).json(); assert first['version']==1
    assert configure(client,version=0).status_code==409
    assert client.post('/team-digests/run/buyer',json={'version':2}).status_code==409
    for settings in [{'daily_minute':1440},{'daily_minute':True},{'daily_weekdays':[0,0]},{'daily_weekdays':[7]},{'timezone':'invalid'},{'weekly_weekday':-1}]:
        assert configure(client,version=1,**settings).status_code==422
    user['roles']=['buyer']
    assert configure(client,version=1).status_code==403
    assert client.get('/team-digests/preview/head').status_code==403
    assert [row['role'] for row in client.get('/team-digests/policies').json()['items']]==['buyer']


def test_due_counts_role_acl_source_titles_never_leak_and_period_dedup(digest):
    client,engine,user=digest
    configure(client)
    response=client.post('/team-digests/run/buyer',json={'version':1})
    assert response.status_code==200 and response.json()['created']==1
    assert client.post('/team-digests/run/buyer',json={'version':1}).json()['duplicates']==1
    user['roles']=['buyer']
    data=client.get('/team-digests/deliveries').json()['items'][0]
    assert data['counts']=={'active_tasks':1,'overdue_tasks':1,'updated_tasks':1,'unresolved_notifications':1,'unread_notifications':1}
    assert data['financials']['totals']=={'revenue':None,'profit':None}
    assert data['financials']['missing_reason']=='financial_access_required'
    assert data['period_start']=='2030-01-06T00:00:00+00:00' and data['period_end']=='2030-01-07T00:00:00+00:00'
    with Session(engine) as db:
        notification=db.scalar(select(Notification).where(Notification.kind=='digest.daily'))
        assert 'PRIVATE' not in notification.title and '100.01' not in notification.title
        assert 'непрочитанных уведомлений роли — 1' in notification.title
        assert db.scalar(select(func.count()).select_from(DigestDelivery))==1
    assert data['limitations']['updated_tasks'].endswith('not_completions')


def test_config_changes_do_not_duplicate_emitted_window_and_disabled_no_write(digest):
    client,engine,_=digest
    configure(client)
    client.post('/team-digests/run/buyer',json={'version':1})
    configure(client,version=1,daily_minute=0)
    assert client.post('/team-digests/run/buyer',json={'version':2}).json()['created']==0
    configure(client,version=2,enabled=False)
    assert client.post('/team-digests/run/buyer',json={'version':3}).json()['disabled']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DigestDelivery))==1


def test_timezone_day_week_and_half_open_period_boundaries(digest):
    client,engine,_=digest
    configure(client,timezone='Europe/Moscow',daily_minute=540,weekly_enabled=True,weekly_minute=540)
    with Session(engine) as db:
        row=db.scalar(select(DigestSchedule))
        assert service.windows(row,datetime(2030,1,7,5,59,59,tzinfo=timezone.utc))==[]
        windows=service.windows(row,datetime(2030,1,7,6,tzinfo=timezone.utc))
        assert [entry[0] for entry in windows]==['daily','weekly']
        assert windows[0][2]==datetime(2030,1,5,21,tzinfo=timezone.utc)
        assert windows[0][3]==datetime(2030,1,6,21,tzinfo=timezone.utc)
        assert windows[1][1]=='2030-W02'
        # ISO week belongs to 2030 although local date is in calendar year 2029.
        windows=service.windows(row,datetime(2029,12,31,6,tzinfo=timezone.utc))
        assert windows[1][1]=='2030-W01'
        start,end=windows[0][2:]
        db.add_all([Task(tenant_id='one',role='buyer',title='start',due_at=AT,updated_at=start),Task(tenant_id='one',role='buyer',title='end',due_at=AT,updated_at=end)])
        db.flush()
        assert service.metrics(db,'one','buyer',start,end,AT)['updated_tasks']==1
        assert service.windows(row,datetime(2030,1,12,9,tzinfo=timezone.utc))[0][0]=='weekly'  # daily weekend omitted


def test_financial_snapshot_semantic_decimal_private_account_omitted_and_access_revoked(digest,monkeypatch):
    client,engine,user=digest
    configure(client,'head',weekly_enabled=True)
    client.post('/team-digests/run/head',json={'version':1})
    records=client.get('/team-digests/deliveries').json()['items']
    assert len(records)==2
    for row in records:
        assert row['counts']['active_tasks']==4  # same shared head task policy
        assert row['counts']['unread_notifications']==1  # head notification policy remains own-role
        assert row['financials']['totals']=={'revenue':'100.01','profit':'69.99'}
        assert row['financials']['top'][0]['margin_pct']=='69.98'
        assert 'PRIVATE ACCOUNT' not in str(row)
    monkeypatch.setitem(security.PERMISSIONS,'head',security.PERMISSIONS['head']-{'finance.read'})
    records=client.get('/team-digests/deliveries').json()['items']
    assert all(row['financials']['totals']['revenue'] is None and row['source_hash'] is None for row in records)
    assert '100.01' not in str(records)
    user['roles']=['buyer']
    assert client.get('/team-digests/deliveries').json()['items']==[]


def test_tenant_scanner_optin_no_history_backfill_missing_financial_data(digest):
    client,engine,user=digest
    configure(client)
    user['tenant_id']='two';configure(client)
    with Session(engine) as db:
        result=service.scan_digests(db,'one',as_of=AT)
        assert result['created']==1;db.commit()
        assert {row.tenant_id for row in db.scalars(select(DigestDelivery))}=={'one'}
    user['tenant_id']='empty';configure(client,'head')
    client.post('/team-digests/run/head',json={'version':1})
    row=client.get('/team-digests/deliveries').json()['items'][0]
    assert row['financials']['missing_reason']=='no_source_records'
    assert row['financials']['totals']['revenue'] is None


def test_revoked_task_access_is_not_encoded_into_shared_notification(digest,monkeypatch):
    client,engine,user=digest
    configure(client)
    client.post('/team-digests/run/buyer',json={'version':1})
    monkeypatch.setitem(security.PERMISSIONS,'buyer',security.PERMISSIONS['buyer']-{'tasks.read'})
    user['roles']=['buyer']
    row=client.get('/team-digests/deliveries').json()['items'][0]
    assert row['counts']['active_tasks'] is None and row['counts']['updated_tasks'] is None
    assert row['counts']['unread_notifications'] is None and row['source_hash'] is None
    assert row['links']==[] and all(section['missing_reason']=='permission_scope_changed' for section in row['sections'].values())
    with Session(engine) as db:
        notification=db.scalar(select(Notification).where(Notification.kind=='digest.daily'))
        assert 'задач' not in notification.title


def test_atomic_outer_rollback_and_append_only_orm(digest):
    client,engine,_=digest
    configure(client)
    with Session(engine) as db:
        assert service.scan_role(db,'one','buyer',as_of=AT)['created']==1
        db.rollback()
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DigestDelivery))==0
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind=='digest.daily'))==0
        service.scan_role(db,'one','buyer',as_of=AT);db.commit()
        row=db.scalar(select(DigestDelivery));row.window_key='changed'
        with pytest.raises(ValueError,match='append-only'):db.flush()
        db.rollback();db.delete(db.scalar(select(DigestDelivery)))
        with pytest.raises(ValueError,match='append-only'):db.flush()


def test_concurrent_scanners_deduplicate_both_rows(digest):
    client,engine,_=digest
    configure(client)
    barrier=Barrier(2)
    def worker():
        with Session(engine) as db:
            barrier.wait(timeout=5)
            result=service.scan_role(db,'one','buyer',as_of=AT)
            db.commit();return result
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:worker(),range(2)))
    assert sum(row['created'] for row in results)==1
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DigestDelivery))==1
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind=='digest.daily'))==1


def test_bounded_pending_query_does_not_starve_later_policies(digest):
    _,engine,_=digest
    with Session(engine) as db:
        for i in range(3):
            db.add(DigestSchedule(tenant_id=f't{i}',role='buyer',enabled=True,daily_enabled=True,timezone='UTC'))
        db.commit()
        for _ in range(3):
            result=service.scan_digests(db,as_of=AT,limit=1)
            assert result['policies']==1 and result['created']==1;db.commit()
        assert service.scan_digests(db,as_of=AT,limit=1)['policies']==0
        assert db.scalar(select(func.count()).select_from(DigestDelivery))==3
        for limit in [0,101,True]:
            with pytest.raises(ValueError):service.scan_digests(db,as_of=AT,limit=limit)


def test_failed_notification_insert_leaves_no_delivery(digest):
    client,engine,_=digest
    configure(client)
    def fail(mapper,connection,target):
        if target.kind=='digest.daily':
            raise IntegrityError('synthetic failure',None,Exception('no sensitive output'))
    event.listen(Notification,'before_insert',fail)
    try:
        with Session(engine) as db:
            with pytest.raises(IntegrityError):service.scan_role(db,'one','buyer',as_of=AT)
            db.rollback()
    finally:event.remove(Notification,'before_insert',fail)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DigestDelivery))==0


@pytest.mark.parametrize('role',security.ROLES)
def test_each_role_reuses_exact_task_and_alert_acl(digest,role):
    client,engine,user=digest
    configure(client,role)
    client.post('/team-digests/run/'+role,json={'version':1})
    user['roles']=[role]
    data=client.get('/team-digests/deliveries').json()['items'][0]
    with Session(engine) as db:
        from apps.api.services.task_visibility import query_visible_tasks
        expected=len(db.scalars(query_visible_tasks(user)).all())
    assert data['counts']['active_tasks']==expected
    assert data['counts']['unread_notifications']==(4 if role=='admin' else 1 if role in {'head','finance','buyer'} else 0)
    if 'finance.read' in security.PERMISSIONS[role]:
        assert data['financials']['totals']['revenue']=='100.01'
    else:
        assert data['financials']['totals']['revenue'] is None and not data['financials']['top']
    assert 'PRIVATE' not in str(data)


def test_financial_missing_cost_unmatched_and_row_bound(digest,monkeypatch):
    client,engine,_=digest
    with Session(engine) as db:
        first,last=AT-timedelta(days=1),AT
        monkeypatch.setattr(service,'MAX_FINANCE_ROWS',1)
        value=service.financials(db,'one','head',first,last,'UTC')
        assert value['missing_reason']=='row_limit_exceeded' and value['totals']['revenue'] is None
        monkeypatch.setattr(service,'MAX_FINANCE_ROWS',10000)
        cost=db.scalar(select(FinanceLine).where(FinanceLine.tenant_id=='one',FinanceLine.article=='cost'))
        db.delete(cost);db.flush()
        value=service.financials(db,'one','head',first,last,'UTC')
        assert value['totals']['revenue']=='100.01' and value['totals']['profit'] is None
        assert value['profit_missing_reason']=='cost_missing' and value['top']==[]
        db.add(FinanceLine(tenant_id='one',sku_id='foreign',day=first.date(),batch_id='synthetic',source_id='broken',channel='manual',account='private',article='revenue',amount=100,quantity=1))
        db.flush()
        value=service.financials(db,'one','head',first,last,'UTC')
        assert value['missing_reason']=='unresolved_ledger' and value['totals']['revenue'] is None


def test_notification_read_revocation_prevents_new_shared_digest(digest,monkeypatch):
    client,engine,_=digest
    configure(client)
    monkeypatch.setitem(security.PERMISSIONS,'buyer',security.PERMISSIONS['buyer']-{'notifications.read'})
    with Session(engine) as db:
        assert service.scan_digests(db,'one',as_of=AT)['created']==0
        assert service.scan_role(db,'one','buyer',as_of=AT)['disabled']
        db.commit()
        assert db.scalar(select(func.count()).select_from(DigestDelivery))==0


def test_large_unrelated_catalog_does_not_limit_digest_pnl(digest):
    _,engine,_=digest
    with Session(engine) as db:
        db.execute(insert(SKU), [{'tenant_id':'one','code':f'unrelated-{i}','name':'Unrelated',
            'category':'manual','stock':1,'price':9000,'cost':8000} for i in range(service.MAX_FINANCE_ROWS+1)])
        db.commit()
    statements=[]
    def capture(_,__,statement,___,____,_____):
        if statement.lstrip().upper().startswith('SELECT') and 'FROM skus' in statement:
            statements.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        with Session(engine) as db:
            data=service.financials(db,'one','head',AT-timedelta(days=1),AT,'UTC')
    finally:event.remove(engine,'before_cursor_execute',capture)
    assert data['totals']=={'revenue':'100.01','profit':'69.99'} and data['missing_reason'] is None
    assert data['top'][0]['code']=='one'
    assert len(statements)==1 and 'skus.id IN' in statements[0] and 'skus.tenant_id' in statements[0]
    assert 'skus.cost' not in statements[0] and 'skus.channels' not in statements[0]


@pytest.mark.parametrize('over_limit',[False,True])
def test_digest_skips_catalog_query_for_empty_or_overflow_ledger(digest,monkeypatch,over_limit):
    _,engine,_=digest
    with Session(engine) as db:
        if over_limit:monkeypatch.setattr(service,'MAX_FINANCE_ROWS',1)
        else:db.execute(delete(FinanceLine).where(FinanceLine.tenant_id=='one'))
        db.commit()
    statements=[]
    def capture(_,__,statement,___,____,_____):
        if statement.lstrip().upper().startswith('SELECT'):statements.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        with Session(engine) as db:
            data=service.financials(db,'one','head',AT-timedelta(days=1),AT,'UTC')
    finally:event.remove(engine,'before_cursor_execute',capture)
    assert data['missing_reason']==('row_limit_exceeded' if over_limit else 'no_source_records')
    assert data['totals']['revenue'] is None and not any('FROM skus' in s for s in statements)


def seed_sections(engine):
    with Session(engine) as db:
        db.add(ProductPolicy(tenant_id='one',sku_id='one',price_floor=Decimal('101.00'),price_ceiling=Decimal('200.00'),max_drr_pct=Decimal('33.33')))
        db.add(SalesDay(tenant_id='one',sku_id='one',day=AT.date()-timedelta(days=1),channel='WB',account='main',units=3,stock=777,revenue=Decimal('3.00'),ad_spend=Decimal('1.00'),clicks=4))
        db.add(Review(tenant_id='one',sku_id='one',channel='WB',source_id='synthetic',text='PRIVATE CUSTOMER',draft='PRIVATE DRAFT',rating=1,safety_flag=True,created_at=AT-timedelta(days=1)))
        db.commit()


def test_sections_snapshot_hash_atomic_delivery_and_frozen_sources(digest):
    client,engine,_=digest
    seed_sections(engine);configure(client,'head')
    assert client.post('/team-digests/run/head',json={'version':1}).json()['created']==1
    first=client.get('/team-digests/deliveries').json()['items'][0]
    assert first['sections']['prices']['items'][0]['price']=='100.00'
    assert first['sections']['advertising']['items'][0]['drr_pct']=='33.33'
    assert first['sections']['reviews']['counts']['negative']==1
    assert first['sections']['stock']['basis']['stock']=='current_registered_sku_stock_not_available_physical_inventory'
    assert 'PRIVATE CUSTOMER' not in str(first) and 'PRIVATE DRAFT' not in str(first)
    assert {'change-reviews','sales','catalog','reviews'} <= {link['page'] for link in first['links']}
    with Session(engine) as db:
        row=db.scalar(select(DigestDelivery))
        body={'scope':row.scope_hash,'period_start':service.utc(row.period_start).isoformat(),
            'period_end':service.utc(row.period_end).isoformat(),'counts':row.counts,'financials':row.financials,'sections':row.sections}
        expected=hashlib.sha256(json.dumps(body,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        assert row.source_hash==expected==first['source_hash']
        assert db.scalar(select(Notification).where(Notification.kind=='digest.daily')).object_ref==row.id
        db.get(SKU,'one').price=Decimal('150.00')
        db.scalar(select(Review).where(Review.tenant_id=='one')).rating=5
        db.commit()
    assert client.post('/team-digests/run/head',json={'version':1}).json()['duplicates']==1
    assert client.get('/team-digests/deliveries').json()['items'][0]==first


def test_reader_section_permission_redaction_hides_full_hash_and_links(digest,monkeypatch):
    client,engine,user=digest
    seed_sections(engine);configure(client,'head')
    client.post('/team-digests/run/head',json={'version':1})
    user['roles']=['admin']
    monkeypatch.setitem(security.PERMISSIONS,'admin',security.PERMISSIONS['admin']-{'reviews.read','sales.read','finance.read'})
    result=client.get('/team-digests/deliveries').json()['items'][0]
    assert result['source_hash'] is None and result['financials']['totals']['revenue'] is None
    assert all(result['sections'][kind]['items']==[] and result['sections'][kind]['missing_reason']=='permission_required'
        for kind in ['prices','advertising','reviews'])
    assert not {'change-reviews','sales','reviews','finance'} & {link['page'] for link in result['links']}
    assert result['counts']['active_tasks']==4
    with Session(engine) as db:
        assert db.scalar(select(DigestDelivery)).sections['reviews']['counts']['negative']==1


def test_target_scope_revocation_hides_all_operational_snapshot(digest,monkeypatch):
    client,engine,_=digest
    seed_sections(engine);configure(client,'head')
    client.post('/team-digests/run/head',json={'version':1})
    monkeypatch.setitem(security.PERMISSIONS,'head',security.PERMISSIONS['head']-{'reviews.read'})
    result=client.get('/team-digests/deliveries').json()['items'][0]
    assert all(value is None for value in result['counts'].values())
    assert result['links']==[] and result['source_hash'] is None
    assert all(section['missing_reason']=='permission_scope_changed' and section['items']==[] for section in result['sections'].values())
    assert result['financials']['totals']=={'revenue':None,'profit':None}


def test_legacy_delivery_sections_absent_are_unavailable_without_backfill(digest):
    client,engine,user=digest
    with Session(engine) as db:
        db.add(DigestDelivery(tenant_id='one',role='buyer',policy_id='legacy',policy_version=1,frequency='daily',window_key='legacy',timezone='UTC',
            period_start=AT-timedelta(days=1),period_end=AT,as_of=AT,counts={'active_tasks':1},links=[],
            financials={'source':'finance_lines:build_pnl','missing_reason':'financial_access_required','totals':{'revenue':None,'profit':None},'top':[],'bottom':[]},
            scope_hash=service.scope('one','buyer'),source_hash='0'*64,notification_id='legacy',sections=None))
        db.commit()
    user['roles']=['buyer']
    result=client.get('/team-digests/deliveries').json()['items'][0]
    assert all(section['missing_reason']=='legacy_snapshot_no_sections' and section['items']==[] for section in result['sections'].values())
    assert result['limitations']['ranking']=='sku_day_channel_rows_not_sku_totals'
    with Session(engine) as db:
        assert db.scalar(select(DigestDelivery)).sections is None


def test_financial_rankings_aggregate_sku_period_across_dates_channels_accounts(digest):
    _,engine,_=digest
    with Session(engine) as db:
        db.add(SKU(id='alt',tenant_id='one',code='ALT',name='Alternate',category='manual',stock=1,price=99,cost=999999))
        for sku_id,day,channel,account,revenue,cost in [('one',AT.date()-timedelta(days=2),'Ozon','second','10.00','-2.00'),
            ('alt',AT.date()-timedelta(days=1),'WB','other','200.00','-180.00')]:
            for article,amount in [('revenue',revenue),('cost',cost)]:
                db.add(FinanceLine(tenant_id='one',sku_id=sku_id,day=day,channel=channel,account=account,article=article,amount=Decimal(amount),quantity=1,batch_id='synthetic',source_id=sku_id+article))
        db.commit()
        value=service.financials(db,'one','head',AT-timedelta(days=7),AT,'UTC')
    assert value['basis']=='sku_period' and value['totals']=={'revenue':'310.01','profit':'97.99'}
    assert [item['sku_id'] for item in value['top']]==['one','alt']
    assert [item['sku_id'] for item in value['bottom']]==['alt','one']
    assert value['top'][0]['revenue']=='110.01' and value['top'][0]['profit']=='77.99'
    assert value['top'][0]['margin_pct']==str((Decimal('77.99')/Decimal('110.01')*100).quantize(Decimal('0.01')))
    assert all(set(row)=={'sku_id','code','name','revenue','profit','margin_pct'} for row in value['top'])


def test_sections_failure_preserves_atomic_worker_transaction(digest,monkeypatch):
    client,engine,_=digest
    configure(client,'head')
    def fail(*_,**__):raise ValueError('synthetic section failure')
    monkeypatch.setattr(service,'build_sections',fail)
    with Session(engine) as db:
        with pytest.raises(ValueError,match='synthetic section'):service.scan_role(db,'one','head',as_of=AT)
        db.rollback()
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DigestDelivery))==0
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind=='digest.daily'))==0
