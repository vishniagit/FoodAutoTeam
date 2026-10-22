from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.models import Task, now
from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job
from apps.api.services import workspace_signals as signals
from apps.api.services import sync_noise


def rule(db, code):
    row=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code==code))
    if row is None:
        row=Rule(tenant_id='demo',code=code,config=dict(signals.CATALOG[code]['config']));db.add(row);db.flush()
    row.mode='active';row.observations={};return row


def open_tasks(db, source):
    db.flush();return list(db.scalars(select(Task).where(Task.tenant_id=='demo',Task.source==source,Task.status.not_in(('done','cancelled')))))


def test_stock_out_requires_two_distinct_checks_and_unknown_data_does_not_close(client,monkeypatch):
    active={'synthetic:wb':('Synthetic stock out','normal')};known={'synthetic:wb'}
    monkeypatch.setattr(signals,'candidates',lambda *args:(dict(active),set(known)))
    at=now()
    with Session(app.state.engine) as db:
        r=rule(db,'S2')
        assert signals.run(db,r,at)['created']==0
        assert signals.run(db,r,at+timedelta(minutes=1))['created']==0
        assert signals.run(db,r,at+timedelta(minutes=6))['created']==1
        row=open_tasks(db,'v2.s2')[0]
        active.clear()
        assert signals.run(db,r,at+timedelta(minutes=12))['closed']==0
        known.clear();assert signals.run(db,r,at+timedelta(minutes=18))['closed']==0
        known.add('synthetic:wb')
        assert signals.run(db,r,at+timedelta(minutes=24))['closed']==0
        assert signals.run(db,r,at+timedelta(minutes=30))['closed']==1
        db.refresh(row);assert row.status=='done'


def test_stock_wave_is_one_task_and_does_not_drop_unobserved_members(client,monkeypatch):
    active={f'synthetic-{i}:wb':(f'Synthetic stock position {i}','normal') for i in range(21)};known=set(active);at=now()
    monkeypatch.setattr(signals,'candidates',lambda *args:(dict(active),set(known)))
    with Session(app.state.engine) as db:
        r=rule(db,'S2');signals.run(db,r,at)
        result=signals.run(db,r,at+timedelta(minutes=6));assert result['created']==1 and result['groups']==1
        rows=open_tasks(db,'v2.s2');assert len(rows)==1
        wave=rows[0];assert len(wave.sla_snapshot['signal_group']['items'])==21
        hidden=next(iter(active));active.pop(hidden);known.remove(hidden)
        signals.run(db,r,at+timedelta(minutes=12))
        assert len(wave.sla_snapshot['signal_group']['items'])==21
        active.clear();known.clear();signals.run(db,r,at+timedelta(minutes=18))
        assert len(open_tasks(db,'v2.s2'))==1 and len(wave.sla_snapshot['signal_group']['items'])==21


def test_sales_group_keeps_reasons_history_and_work_already_started(client,monkeypatch):
    active={'synthetic-a':('Synthetic A. Possible cause: no stock on WB','high'),
            'synthetic-b':('Synthetic B. Possible cause: price increased','normal')}
    monkeypatch.setattr(signals,'candidates',lambda *args:(dict(active),set(active)))
    with Session(app.state.engine) as db:
        old=Task(tenant_id='demo',title='Synthetic old signal',role='marketplace_manager',source='v2.s3',object_ref='synthetic-a',status='open',priority='high',due_at=now())
        started=Task(tenant_id='demo',title='Synthetic ongoing work',role='marketplace_manager',source='v2.s3',object_ref='synthetic-b',status='in_progress',priority='normal',due_at=now())
        db.add_all([old,started]);db.flush();r=rule(db,'S3')
        result=signals.run(db,r);db.flush();assert result['created']==1
        rows=open_tasks(db,'v2.s3');group=next(t for t in rows if t.object_ref.startswith('week:'))
        assert old.status=='cancelled' and old.sla_snapshot['grouped_into']==group.id
        from apps.api.services.sla import utc
        assert utc(group.due_at)==utc(old.due_at)
        assert started.status=='in_progress' and len(rows)==2
        members=group.sla_snapshot['signal_group']['items']
        assert 'no stock' in members[0]['label'] and 'price increased' in members[1]['label']
        assert members[1]['href']=='/tasks/'+started.id
        assert signals.run(db,r)['created']==0


def test_observe_and_disabled_rules_do_not_mutate_tasks_or_memory(client,monkeypatch):
    monkeypatch.setattr(signals,'candidates',lambda *args:({'synthetic':('Synthetic case','high')},{'synthetic'}))
    with Session(app.state.engine) as db:
        for mode in ('observe','disabled'):
            r=rule(db,'S2');r.mode=mode;before=len(list(db.scalars(select(Task))))
            assert signals.run(db,r)['created']==0
            assert r.observations=={} and len(list(db.scalars(select(Task))))==before


def test_large_review_wave_keeps_individual_reply_links(client,monkeypatch):
    active={f'synthetic-review-{i}':(f'Synthetic review {i}','high') for i in range(25)}
    monkeypatch.setattr(signals,'candidates',lambda *args:(dict(active),set(active)))
    with Session(app.state.engine) as db:
        r=rule(db,'S6');result=signals.run(db,r)
        assert result['created']==1 and result['signals']==25 and result['groups']==1
        grouped=open_tasks(db,'v2.s6');assert len(grouped)==1
        assert grouped[0].object_ref=='wave:S6' and grouped[0].priority=='high'
        assert len(grouped[0].sla_snapshot['signal_group']['items'])==25
        assert all('/sales/reviews/drafts?review=synthetic-review-' in item['href'] for item in grouped[0].sla_snapshot['signal_group']['items'])
        from apps.api.services.tasks_v2 import link
        assert link(grouped[0],None)==('/sales/reviews','Отзывы')


def test_card_problems_group_by_error_and_keep_all_cards(client,monkeypatch):
    cards=[{'ref':'wb:'+str(i),'provider':'wb','external_id':str(i),'name':'Synthetic card '+str(i),'units_week':1,
        'issues':[{'code':'dimensions','level':'error','title':'Габариты не заданы','detail':None}]} for i in range(3)]
    monkeypatch.setattr('apps.api.services.content_v2.audit',lambda *args:{'items':cards})
    with Session(app.state.engine) as db:
        r=rule(db,'S9');assert signals.run(db,r)['created']==1
        grouped=open_tasks(db,'v2.s9');assert len(grouped)==1 and grouped[0].object_ref=='issue:wb:dimensions'
        assert len(grouped[0].sla_snapshot['signal_group']['items'])==3
        cards[0]['issues']=[];signals.run(db,r)
        assert len(grouped[0].sla_snapshot['signal_group']['items'])==2
        cards[1]['issues']=[];cards[2]['issues']=[]
        assert signals.run(db,r)['closed']==1


def test_weekly_group_closed_manually_stays_closed_until_next_week(client,monkeypatch):
    from apps.api.services.task_transitions import change_status
    at=datetime(2026,10,20,8,tzinfo=timezone.utc)
    active={'synthetic':('Synthetic ongoing sales decline','normal')}
    monkeypatch.setattr(signals,'candidates',lambda *args:(dict(active),set(active)))
    with Session(app.state.engine) as db:
        task=Task(tenant_id='demo',title='Synthetic previous weekly group',role='marketplace_manager',source='v2.s3',object_ref='week:2026-10-12',status='open',priority='normal',due_at=at,created_at=at-timedelta(days=7),sla_snapshot={'signal_group':{'title':'Synthetic sales','week':'2026-10-19','items':[{'ref':'synthetic','label':'Synthetic decline','href':'/sales/signals'}]}})
        db.add(task);db.flush();r=rule(db,'S3');signals.run(db,r,at)
        change_status(db,task,task.version,'done',mode='manual',source_kind='task.manual_status',actor='synthetic-owner',at=at+timedelta(seconds=1));db.flush()
        assert signals.run(db,r,at+timedelta(days=3))['created']==0
        assert signals.run(db,r,at+timedelta(days=7))['created']==1


def test_sync_limits_never_become_tasks_and_outages_wait_six_hours(client):
    at=now()
    account=Account(id='synthetic-account',tenant_id='demo',provider='wb',account_key='synthetic',label='Synthetic',secret_ref='none')
    stream=Stream(id='synthetic-stream',tenant_id='demo',account_id=account.id,kind='sales',enabled=True,interval_minutes=60,error='Нет связи с API площадки',error_since=at,last_success_at=at-timedelta(days=1))
    job=Job(id='synthetic-job',tenant_id='demo',account_id=account.id,stream_id=stream.id,kind='sales',status='retry',error=stream.error,since=at.date(),until=at.date(),next_attempt_at=at,attempts=20,result={'failure_kind':'transient'})
    assert sync_noise.candidate(stream,job,'wb',at+timedelta(hours=5)) is None
    assert sync_noise.candidate(stream,job,'wb',at+timedelta(hours=6))[0]==stream.id
    job.error='Площадка ограничила запросы. Повторите позже.'
    assert sync_noise.candidate(stream,job,'wb',at+timedelta(days=5)) is None
    job.error='Ключ отклонён';job.status='failed';job.result={'failure_kind':'terminal'}
    assert sync_noise.candidate(stream,job,'wb',at)[0]==stream.id


def test_multiple_ozon_subscription_failures_make_one_owner_task(client):
    at=now()
    with Session(app.state.engine) as db:
        account=Account(tenant_id='demo',provider='ozon',account_key='synthetic-extra',label='Synthetic',secret_ref='none');db.add(account);db.flush()
        for kind in ('reviews','ads','funnel'):
            stream=Stream(tenant_id='demo',account_id=account.id,kind=kind,enabled=False,interval_minutes=60,error='Нужна подписка',error_since=at);db.add(stream);db.flush()
            db.add(Job(tenant_id='demo',account_id=account.id,stream_id=stream.id,kind=kind,status='failed',since=at.date(),until=at.date(),next_attempt_at=at,error='Нужна подписка',result={'failure_kind':'capability'}))
        db.flush();r=rule(db,'S13')
        assert signals.run(db,r,at)['created']==1
        rows=open_tasks(db,'marketplace_sync');assert len(rows)==1 and rows[0].object_ref=='ozon-access' and rows[0].priority=='normal'
        assert signals.run(db,r,at)['created']==0
