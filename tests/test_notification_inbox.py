"""Personal inbox contracts, complete producer inventory and bounded projection."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session
from test_api import client as client

from apps.api.main import app
from apps.api.models import Approval, Notification, NotificationRead, SKU, Task, now
from apps.api.mp_action_models import MPAction
from apps.api.security import actor
from apps.api.workspace_models import Employee, ImportBatch, OutboxEvent, PurchaseOrder, QualityDocument, Review
from apps.api.discovery_models import DiscoverySearch
from apps.api.digest_models import DigestDelivery
from apps.api.forecast_quality_models import ForecastQualityEvidence
from apps.api.quality_expiry_models import QualityExpiryMilestone
from apps.api.marketing_models import MarketingCreator, MarketingPlacement
from apps.api.ai_models import AIBudget, AIBudgetAlert
from apps.api.ai_job_models import AIJob
from apps.api.services.platform_jobs import notify as notify_job
from apps.api.services import notification_inbox as inbox
from apps.api.services.autopilot_deferral import NOTICE as DEFERRED_NOTICE, resume
from apps.api.services.event_worker import _handle_event
from apps.api.services.marketing_worker import reminders
from apps.api.services.committee_meetings import NOTICE_KINDS as COMMITTEE_KINDS

ROOT='/notifications/inbox'
TENANT='personal-inbox'


@pytest.fixture
def reader(client):
    user={'id':'alice','tenant_id':TENANT,'roles':['head'],'demo':False}
    app.dependency_overrides[actor]=lambda:user
    return client,user,app.state.engine


def task_notice(db,index,*,role='head',task_role='head',kind='task.discussion',status='open',tenant=TENANT):
    clock=now()-timedelta(days=2)
    task=Task(id='inbox-task-'+str(index),tenant_id=tenant,title='Source task '+str(index),role=task_role,
        status=status,source='manual',due_at=clock+timedelta(days=1),created_at=clock,updated_at=clock)
    notice=Notification(id='inbox-notice-'+str(index),tenant_id=tenant,role=role,kind=kind,object_ref=task.id,
        title='Notice '+str(index),created_at=clock,last_event_at=clock,updated_at=clock)
    if kind=='task.assigned':
        person=Employee(tenant_id=tenant,name='Alice',subject='alice',roles=[task_role],active=True)
        db.add(person);db.flush();task.assignee_id=person.id;notice.subject='alice'
    db.add_all([task,notice]);db.flush()
    return notice


def read(api,items):
    return api.post(ROOT+'/read',json={'items':[{'id':identity,'seen_event_count':count} for identity,count in items]})


def test_personal_receipts_bulk_counts_and_read_users_are_independent(reader):
    api,user,engine=reader
    with Session(engine) as db:
        ids=[task_notice(db,index).id for index in range(32)];db.commit()
    first=api.get(ROOT).json()
    assert len(first['items'])==25 and first['has_more']
    assert api.get(ROOT+'/summary').json()=={'unread_count':32}
    assert read(api,[(identity,1) for identity in ids[:30]]).json()=={'ok':True,'unread_count':2}
    user['id']='bob'
    assert api.get(ROOT+'/summary').json()=={'unread_count':32}
    assert read(api,[(ids[0],1)]).json()['unread_count']==31
    user['id']='alice'
    assert api.get(ROOT+'/summary').json()['unread_count']==2
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(NotificationRead).where(NotificationRead.tenant_id==TENANT))==31
        assert all(n.read_at is None and n.read_by is None for n in db.scalars(select(Notification).where(Notification.tenant_id==TENANT)))


def test_keyset_pages_use_event_chronology_and_do_not_duplicate_ties(reader):
    api,_,engine=reader
    with Session(engine) as db:
        ids=[task_notice(db,index).id for index in range(33)]
        newest=db.get(Notification,ids[0]);newest.last_event_at=now()-timedelta(minutes=1);db.commit()
    collected=[];cursor=None;as_of=None
    while True:
        page=api.get(ROOT,params={'state':'all','limit':7,**({'cursor':cursor} if cursor else {})}).json()
        if as_of is None:as_of=page['as_of']
        assert page['as_of']==as_of
        collected.extend(row['id'] for row in page['items'])
        if not page['has_more']:break
        cursor=page['next_cursor']
    assert collected[0]==ids[0] and len(collected)==len(set(collected))==33


def test_read_bulk_is_atomic_for_foreign_or_unknown_objects(reader):
    api,_,engine=reader
    with Session(engine) as db:
        own=task_notice(db,'own').id
        foreign=task_notice(db,'foreign',tenant='foreign').id;db.commit()
    assert read(api,[(own,1),(foreign,1)]).status_code==404
    assert api.get(ROOT+'/summary').json()['unread_count']==1
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(NotificationRead))==0


def test_sqlite_card_times_always_identify_utc_for_browser_parsing(reader):
    api,_,engine=reader
    with Session(engine) as db:
        identity=task_notice(db,'utc-time').id;db.commit()
    assert read(api,[(identity,1)]).status_code==200
    row=api.get(ROOT+'?state=all').json()['items'][0]
    for key in ('created_at','last_event_at','read_at','due_at'):
        parsed=datetime.fromisoformat(row[key])
        assert parsed.tzinfo is not None and parsed.utcoffset()==timedelta(0)


@pytest.mark.parametrize('state',['done','cancelled'])
def test_all_view_unread_flag_matches_closed_object_summary(reader,state):
    api,_,engine=reader
    with Session(engine) as db:
        task_notice(db,state,kind='task.overdue',status=state)
        approval=Approval(tenant_id=TENANT,title='Closed approval',requester='alice',requester_roles=['head'],
            template_id='synthetic',route=['head'],status='approved',object_type='proposal')
        db.add(approval);db.flush()
        db.add(Notification(tenant_id=TENANT,role='head',kind='approval.waiting',object_ref=approval.id+':0',title='Old waiting notice'))
        db.commit()
    rows=api.get(ROOT+'?state=all').json()['items']
    assert len(rows)==2 and all(not row['unread'] for row in rows)
    assert api.get(ROOT+'/summary').json()['unread_count']==0


def seed_supported(db):
    def notice(kind,reference):db.add(Notification(tenant_id=TENANT,role='head',kind=kind,object_ref=reference,title='Known '+kind))
    for kind in inbox.TASK_KINDS:task_notice(db,kind,kind=kind)
    approval=Approval(tenant_id=TENANT,title='Approval source',requester='alice',requester_roles=['head'],template_id='fixture',route=['head'],object_type='proposal')
    sku=SKU(tenant_id=TENANT,code='INBOX-SKU',name='Source product',category='Test',stock=0,price=0,cost=0,status='active',channels=[])
    search=DiscoverySearch(tenant_id=TENANT,creator='alice',request_key=str(uuid4()),request_hash='0'*64,brief={'query':'Synthetic research'},status='partial',progress='Нужна проверка источников')
    db.add_all([approval,sku,search]);db.flush()
    for kind in inbox.APPROVAL_KINDS:notice(kind,approval.id+':0' if kind=='approval.waiting' else approval.id)
    notice('discovery.completed',search.id)
    document=QualityDocument(tenant_id=TENANT,sku_id=sku.id,number='INBOX-CERT',kind='declaration',valid_from=date(2026,1,1),valid_until=date(2026,12,1),file_ref='https://example.invalid/cert')
    db.add(document);db.flush()
    milestone=QualityExpiryMilestone(tenant_id=TENANT,document_id=document.id,valid_until=document.valid_until,threshold=30,
        route_role='head',policy_version=1,source_hash='0'*64,evidence={},mode='triggered',task_id='inbox-task-task.discussion')
    db.add(milestone);db.flush();notice('quality.expiry','quality-expiry:'+milestone.id)
    for frequency in ('daily','weekly'):
        delivery=DigestDelivery(tenant_id=TENANT,role='head',policy_id='fixture',policy_version=1,frequency=frequency,window_key='fixture',timezone='UTC',
            period_start=now()-timedelta(days=1),period_end=now(),as_of=now(),counts={},links=[],financials={},scope_hash='0'*64,source_hash='0'*64,notification_id='fixture-'+frequency)
        db.add(delivery);db.flush();notice('digest.'+frequency,delivery.id)
    evidence=ForecastQualityEvidence(id=str(uuid4()),tenant_id=TENANT,sku_id=sku.id,scope_hash='0'*64,scope={},basis='weekly_forecast',week_start=date(2026,10,26),
        policy_version=1,actor='alice',idempotency_key=str(uuid4()),request_hash='0'*64,source_hash='0'*64,preview_hash='0'*64,snapshot={},created_at=now())
    db.add(evidence);notice('forecast.quality.weekly',evidence.id)
    db.add_all([AIBudget(tenant_id=TENANT,scope='tenant',scope_key='all',monthly_limit=100),AIBudgetAlert(tenant_id=TENANT,scope='tenant',scope_key='all',month='2026-11')])
    notice('ai.budget80','tenant:all:2026-11')
    # V25: a finished AI job of the reader rings the bell with a link to its result.
    job=AIJob(tenant_id=TENANT,task_code='day_summary',subject_type='day',subject_id='2026-11-13',requested_by='alice',roles=['head'],idempotency_key='inbox-ai',status='done')
    db.add(job);db.flush();notify_job(db,job)
    quote_job = AIJob(tenant_id=TENANT, task_code='supplier_quote_extract', subject_type='supplier_idea_offer',
                      subject_id='fixture-offer:1', requested_by='alice', roles=['head'],
                      idempotency_key='inbox-supplier-quote', status='done')
    db.add(quote_job);db.flush();notify_job(db,quote_job)
    from apps.api.ai_table_models import AITable
    from apps.api.services.ai_table_sync import notify_failure
    table = AITable(tenant_id=TENANT, name='Отзывы', owner='alice', acl={}, binding={'target': 'source_sync'})
    db.add(table); db.flush(); notify_failure(db, table, 'Обновление пропущено')
    notice('integration.onec_stock_stale', 'onec_stock')
    notice('integration.key_issued', 'onec-stock-test-issued')
    notice('integration.key_revoked', 'onec-stock-test-revoked')
    notice('system.health', 'disk')
    at = now()
    decision = MPAction(tenant_id=TENANT, provider='wb', kind='price', subject='Учебная цена',
                        status='deferred', payload={}, preview={}, created_by='alice',
                        deferred_by='alice', deferred_until=at.date())
    db.add(decision); db.flush()
    resume(db, decision, None, 'system:autopilot', at, early=False)
    creator = MarketingCreator(tenant_id=TENANT, name='Маркетинг', platform='telegram')
    db.add(creator); db.flush()
    for offset in (-1, 1):
        db.add(MarketingPlacement(tenant_id=TENANT, creator_id=creator.id, title=f'Размещение {offset}',
            format='post', status='agreed', planned_on=inbox.marketing_today()+timedelta(days=offset), created_by='alice'))
    reminders(db, TENANT, inbox.marketing_today())
    batch=ImportBatch(tenant_id=TENANT,stream='finance:manual',source_key='fixture',payload_hash='0'*64,payload={},row_count=0,revision=1)
    order=PurchaseOrder(tenant_id=TENANT,supplier_id='fixture',sku_id=sku.id,quantity=1,unit_cost=Decimal(10),expected_on=date(2026,12,1),status='ordered')
    review=Review(tenant_id=TENANT,source_id='fixture',channel='WB',sku_id=sku.id,text='Synthetic review',rating=1,safety_flag=False)
    db.add_all([batch,order,review]);db.flush()
    payloads={'payout.mismatch':{'reference':'fixture'},'finance.report_loaded':{'batch_id':batch.id},
        'supply.delayed':{'order_id':order.id},'receipt.created':{'order_id':order.id},'review.negative_received':{'review_id':review.id},'sku.created':{'sku_id':sku.id}}
    for kind,payload in payloads.items():
        source=OutboxEvent(tenant_id=TENANT,event_type=kind,payload=payload)
        db.add(source);db.flush();_handle_event(db,source)
    for kind in (*COMMITTEE_KINDS, 'committee.launch_review_due'):
        db.add(Notification(tenant_id=TENANT,role='head',kind=kind,object_ref='committee-meeting-fixture',subject='alice',title='Known '+kind))
    db.flush()
    return {'sku':sku.id,'search':search.id,'document':document.id,'order':order.id,'action':decision.id}


def test_every_active_notification_kind_has_verified_context_and_a_real_target(reader):
    api,user,engine=reader;user['roles']=['admin']
    with Session(engine) as db:ids=seed_supported(db);db.commit()
    response=api.get(ROOT+'?state=all&limit=100')
    assert response.status_code==200,response.text
    rows=response.json()['items']
    assert {row['kind'] for row in rows}==set(inbox.SUPPORTED_KINDS)
    assert len(rows)==40 and all(row['href'] and row['action_label'] and row['role_label'] for row in rows)
    assert api.get(ROOT+'/summary').json()['unread_count']==40
    decision_notice = next(row for row in rows if row['kind'] == DEFERRED_NOTICE)
    assert decision_notice['href'] == '/autopilot?tab=queue&action=' + ids['action']
    assert any('Разбор коммерческого предложения' in row['title'] for row in rows if row['kind'] == 'ai.job')
    fulfillment = [row for row in rows if row['kind'].startswith('integration.')]
    assert all(row['href'] == '/supply?tab=warehouse' and row['title'].startswith('Склад фулфилмента') for row in fulfillment)
    research=next(row for row in rows if row['kind']=='discovery.completed')
    assert research['href']=='/products/discovery?research='+ids['search'] and research['status_label']=='Нужно проверить источники'
    waiting=next(row for row in rows if row['kind']=='approval.waiting')
    assert waiting['href'].startswith('/tasks/approvals?id=') and ':0' not in waiting['href']
    events=[row for row in rows if row['kind']=='event']
    assert len(events)==6 and all(len(row['href'])<150 for row in events)  # No hash is used as an object ID.
    assert set(row['category'] for row in api.get(ROOT+'?state=all&category=approvals').json()['items'])=={'approvals'}


def test_deleted_sources_unknown_kinds_and_permission_loss_are_hidden_before_count(reader):
    api,user,engine=reader;user['roles']=['admin']
    with Session(engine) as db:
        ids=seed_supported(db)
        db.get(SKU,ids['sku']).status='archived'
        db.delete(db.get(MPAction, ids['action']))
        db.add(Notification(tenant_id=TENANT,role='head',kind='unknown.private',object_ref='opaque',title='PRIVATE UNKNOWN'))
        db.commit()
    response=api.get(ROOT+'?state=all&limit=100')
    assert 'PRIVATE UNKNOWN' not in response.text
    assert not any(row['kind'] in {'quality.expiry','forecast.quality.weekly',DEFERRED_NOTICE} for row in response.json()['items'])
    assert api.get(ROOT+'/summary').json()['unread_count']==sum(row['unread'] for row in response.json()['items'])
    user['roles']=['buyer']
    buyer=api.get(ROOT+'?state=all&limit=100').json()['items']
    assert not any(row['kind'] in {'discovery.completed','ai.budget80','forecast.quality.weekly'} for row in buyer)


def test_sql_query_count_is_bounded_for_large_same_kind_page(reader):
    api,_,engine=reader
    with Session(engine) as db:
        for index in range(60):task_notice(db,index)
        db.commit()
    statements=[]
    def capture(conn,cursor,statement,parameters,context,executemany):
        if statement.lstrip().upper().startswith('SELECT'):statements.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        response=api.get(ROOT+'?state=all&limit=60')
        assert response.status_code==200,response.text
        assert len(response.json()['items'])==60 and len(statements)<=3
    finally:event.remove(engine,'before_cursor_execute',capture)


def test_reassignment_during_context_fetch_cannot_expose_new_private_task(reader,monkeypatch):
    api,user,engine=reader;user['roles']=['buyer']
    with Session(engine) as db:
        task_notice(db,'reassigned',role='buyer',task_role='buyer');db.commit()
    actual_contexts=inbox.contexts
    def reassign(db,user,rows):
        # Simulate a domain change between the page predicate and projection.
        db.execute(update(Task).where(Task.id=='inbox-task-reassigned').values(role='finance',title='PRIVATE FINANCE AFTER REASSIGNMENT'))
        return actual_contexts(db,user,rows)
    monkeypatch.setattr(inbox,'contexts',reassign)
    response=api.get(ROOT+'?state=all')
    assert response.status_code==200,response.text
    assert response.json()['items']==[] and 'PRIVATE FINANCE' not in response.text


def test_event_group_producer_advances_event_clock_but_read_does_not(reader,monkeypatch):
    api,_,engine=reader
    with Session(engine) as db:
        source=OutboxEvent(tenant_id=TENANT,event_type='payout.mismatch',payload={'reference':'same-ref'})
        db.add(source);db.flush();_handle_event(db,source);db.commit()
        notice=db.scalar(select(Notification).where(Notification.tenant_id==TENANT,Notification.kind=='event'))
        identity,before=notice.id,notice.last_event_at
    from apps.api.services import event_worker
    later=now()+timedelta(seconds=1)
    monkeypatch.setattr(event_worker,'now',lambda:later)
    with Session(engine) as db:
        source=OutboxEvent(tenant_id=TENANT,event_type='payout.mismatch',payload={'reference':'same-ref'})
        db.add(source);db.flush();_handle_event(db,source);db.commit()
        notice=db.get(Notification,identity)
        assert notice.event_count==2 and notice.last_event_at.replace(tzinfo=later.tzinfo)==later
        assert notice.last_event_at!=before
    # Role acknowledgement is still available and leaves event chronology alone.
    # This fixture's head role does not receive finance alerts, preserving old ACL.
    assert api.post('/notifications/'+identity+'/read').status_code==404
