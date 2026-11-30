"""F3 regressions. Synthetic databases only; all external sockets are forbidden."""
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from decimal import Decimal
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from apps.api.models import Task, Audit, Notification, SKU, now
from apps.api.calendar_models import BusinessCalendar
from apps.api.workspace_models import ProductPolicy, Employee
from apps.api.workspace_v2_models import WorkspaceTaskSchedule as Schedule, WorkspaceSignalRule
from apps.api.approval_policy_models import ApprovalPolicy, ApprovalExecution
from apps.api.security import actor
from apps.api.services import recurring_v2, interaction, platform_tasks, workspace_signals, task_deadline_retune
from apps.api.services.sla import utc, deadline_for_task
from apps.api.domains.business_calendar import presentation
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401


@pytest.mark.parametrize('start,due', [
    ('2026-10-02T14:00:00Z','2026-10-05T07:00:00+00:00'),
    ('2026-11-03T14:00:00Z','2026-11-05T07:00:00+00:00'),
    ('2026-12-30T14:00:00Z','2027-01-11T07:00:00+00:00'),
    ('2027-02-19T14:00:00Z','2027-02-20T07:00:00+00:00'),
])
def test_default_calendar_never_falls_back_to_calendar_days(engine,start,due):
    with Session(engine) as db:
        result,snapshot=deadline_for_task(db,'pa1',datetime.fromisoformat(start),120)
        assert result.isoformat()==due
        assert snapshot['basis']=='business_minutes'
        assert snapshot['calendar']['timezone']=='Europe/Moscow'
        assert db.scalar(select(func.count()).select_from(BusinessCalendar))==0


@pytest.mark.parametrize('monthday,day,expected',[(0,'2026-10-01','2026-10-31'),(-1,'2026-10-01','2026-10-30'),(31,'2026-02-01','2026-02-28')])
def test_month_end_options(monthday,day,expected):
    schedule=SimpleNamespace(every='month',monthday=monthday,move_to_workday=False)
    assert recurring_v2.on_or_after(schedule,date.fromisoformat(day)).isoformat()==expected


def test_monthly_and_weekly_occurrences_shift_past_holidays():
    monthly=SimpleNamespace(every='month',monthday=4,move_to_workday=True)
    assert recurring_v2.on_or_after(monthly,date(2026,11,1))==date(2026,11,5)
    weekly=SimpleNamespace(every='week',weekday=5,move_to_workday=True)
    assert recurring_v2.on_or_after(weekly,date(2026,11,9))==date(2026,11,9)


def test_closed_last_task_prevents_same_day_repeat_after_edit_and_resume(engine,monkeypatch):
    from apps.api.domains.workspace_v2 import ScheduleEdit
    day=date(2026,11,16)
    monkeypatch.setattr(recurring_v2,'today',lambda:day)
    with Session(engine) as db:
        task=Task(id='last',tenant_id='pa1',title='Закрыта',role='head',status='done',source='recurring',due_at=now(),created_at=datetime(2026,11,16,8,tzinfo=timezone.utc))
        schedule=Schedule(id='schedule',tenant_id='pa1',title='Повтор',role='head',every='day',due_days=1,active=False,author='person',next_on=day,last_task_id='last')
        db.add_all([task,schedule]);db.commit()
        recurring_v2.edit(db,user(),'schedule',ScheduleEdit(title='Повтор изменён',role='head',every='day',active=True,version=1))
        db.commit()
        assert schedule.next_on==date(2026,11,17)
    assert recurring_v2.tick(engine,datetime(2026,11,16,12,tzinfo=timezone.utc))['created']==0


def test_waiting_cannot_be_bypassed_via_in_progress_or_legacy_api(client,populated):
    assert client.patch('/v3/tasks/task',json={'version':1,'status':'in_progress'}).status_code==200
    client.app.dependency_overrides[actor]=lambda:user('marketplace_manager')
    assert client.patch('/v3/tasks/task',json={'version':2,'status':'waiting'}).status_code==200
    assert client.get('/v3/tasks/task').json()['allowed_transitions']==[]
    for target in ('in_progress','done','cancelled'):
        assert client.patch('/v3/tasks/task',json={'version':3,'status':target}).status_code==403
        assert client.patch('/tasks/task',json={'version':3,'status':target}).status_code==404
    client.app.dependency_overrides[actor]=lambda:user()
    assert client.patch('/v3/tasks/task',json={'version':3,'status':'in_progress'}).status_code==200
    client.app.dependency_overrides[actor]=lambda:user('marketplace_manager')
    assert client.patch('/v3/tasks/task',json={'version':4,'status':'done'}).status_code==403


def test_legacy_waiting_audit_cannot_be_bypassed(client,populated,engine):
    with Session(engine) as db:
        task=db.get(Task,'task');task.status='in_progress'
        db.add(Audit(tenant_id='pa1',actor='person',action='task.status_changed',detail={'id':'task','to':'waiting'}));db.commit()
    client.app.dependency_overrides[actor]=lambda:user('marketplace_manager')
    assert client.patch('/v3/tasks/task',json={'version':1,'status':'done'}).status_code==403
    assert 'done' not in client.get('/v3/tasks').json()['items'][0]['allowed_transitions']


def test_task_workbook_dates_use_moscow_even_after_utc_midnight(client,populated,engine):
    from io import BytesIO
    from openpyxl import load_workbook
    with Session(engine) as db:
        db.get(Task,'task').created_at=datetime(2026,11,15,22,30,tzinfo=timezone.utc);db.commit()
    response=client.post('/v3/tasks/tools/export')
    assert response.status_code==200,response.text
    workbook=load_workbook(BytesIO(response.content))
    assert workbook['Задачи']['H2'].value==datetime(2026,11,16,1,30)
    assert 'Время МСК' in dict(list(workbook['Условия выгрузки'].values)[1:])


def test_reopening_generated_task_does_not_duplicate_current_case(client,engine):
    with Session(engine) as db:
        for identity,status in [('closed','done'),('current','open')]:
            db.add(Task(id=identity,tenant_id='pa1',source='v2.s6',object_ref='case',title='Один случай',role='head',status=status,due_at=now()))
        db.commit()
    assert client.patch('/v3/tasks/closed',json={'version':1,'status':'in_progress'}).status_code==409


def batch_tasks(db,count=200):
    rows=[Task(id=f'f3-{i:03}',tenant_id='pa1',title=f'Пакет {i}',role='marketplace_manager',source='manual',due_at=now()-timedelta(days=3)) for i in range(count)]
    db.add_all(rows);db.commit()
    return [{'id':row.id,'version':row.version,'status':'cancelled'} for row in rows]


def test_200_task_batch_one_receipt_window_starts_after_last_write(client,engine,monkeypatch):
    with Session(engine) as db: patches=batch_tasks(db)
    clock=[now()]
    real_patch=platform_tasks.patch
    def delayed(*args,**kwargs):
        item=real_patch(*args,**kwargs);clock[0]+=timedelta(milliseconds=100);return item
    monkeypatch.setattr(platform_tasks,'patch',delayed)
    monkeypatch.setattr(interaction,'now',lambda:clock[0])
    changed=client.post('/v3/interaction/task-batches',json={'items':patches})
    assert changed.status_code==200,changed.text
    receipt=changed.json()
    assert len(receipt['items'])==200 and receipt['undo_id']
    assert datetime.fromisoformat(receipt['undo_until'].replace('Z','+00:00'))==clock[0]+timedelta(seconds=10)
    restored=client.post('/v3/interaction/undo-batches/'+receipt['undo_id'])
    assert restored.status_code==200,restored.text
    assert len(restored.json())==200 and all(row['status']=='open' for row in restored.json())
    assert client.post('/v3/interaction/undo-batches/'+receipt['undo_id']).status_code==409
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action=='interaction.tasks.changed'))==1


def test_batch_conflict_and_undo_conflict_are_atomic(client,engine):
    with Session(engine) as db: patches=batch_tasks(db)
    bad=[*patches[:-1],{**patches[-1],'version':99}]
    assert client.post('/v3/interaction/task-batches',json={'items':bad}).status_code==409
    with Session(engine) as db: assert not db.scalar(select(Task.id).where(Task.status=='cancelled'))
    receipt=client.post('/v3/interaction/task-batches',json={'items':patches}).json()
    assert client.patch('/v3/tasks/'+patches[-1]['id'],json={'version':2,'status':'in_progress'}).status_code==200
    assert client.post('/v3/interaction/undo-batches/'+receipt['undo_id']).status_code==409
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Task).where(Task.status=='cancelled'))==199


def test_undo_restores_exact_overdue_instant_and_frozen_sla(client,populated,engine):
    original=now()-timedelta(days=4,hours=2,minutes=13)
    with Session(engine) as db:
        task=db.get(Task,'task');task.due_at=original;task.sla_snapshot={'frozen':'before'};db.commit()
    receipt=client.post('/v3/interaction/tasks/task',json={'version':1,'due_on':(now()+timedelta(days=2)).date().isoformat()}).json()
    assert client.post('/v3/interaction/undo/'+receipt['undo_id']).status_code==200
    with Session(engine) as db:
        assert utc(db.get(Task,'task').due_at)==original
        assert db.get(Task,'task').sla_snapshot=={'frozen':'before'}


def test_batch_permissions_empty_and_duplicate_ids(client,populated):
    assert client.post('/v3/interaction/task-batches',json={'items':[]}).status_code==422
    assert client.post('/v3/interaction/task-batches',json={'items':[{'id':'missing','version':1,'status':'cancelled'}]}).status_code==404
    patch={'id':'task','version':1,'status':'cancelled'}
    assert client.post('/v3/interaction/task-batches',json={'items':[patch,patch]}).status_code==422
    client.app.dependency_overrides[actor]=lambda:user('designer')
    assert client.post('/v3/interaction/task-batches',json={'items':[patch]}).status_code==404


def test_assign_all_overdue_is_personal_and_reversible(client,populated,engine):
    with Session(engine) as db:
        batch_tasks(db,4)
        db.add(Employee(id='colleague',tenant_id='pa1',name='Другой',subject='colleague',roles=['marketplace_manager']));db.commit()
    response=client.post('/v3/interaction/assign-overdue',json={'assignee_id':'employee'})
    assert response.status_code==200,response.text
    receipt=response.json();assert len(receipt['items'])==4
    own=client.get('/notifications/inbox?state=all').json()
    assert len([r for r in own['items'] if r['kind']=='task.assigned'])==4
    client.app.dependency_overrides[actor]=lambda:user('head',identity='colleague')
    assert not client.get('/notifications/inbox?state=all').json()['items']
    client.app.dependency_overrides[actor]=lambda:user()
    assert client.post('/v3/interaction/undo-batches/'+receipt['undo_id']).status_code==200


def test_assignment_unread_count_matches_closed_and_unassigned_tasks(client,populated,engine):
    with Session(engine) as db:batch_tasks(db,4)
    assert client.post('/v3/interaction/assign-overdue',json={'assignee_id':'employee'}).status_code==200
    assert client.get('/notifications/inbox/summary').json()['unread_count']==4
    assert client.patch('/v3/tasks/f3-000',json={'version':2,'status':'cancelled'}).status_code==200
    rows=client.get('/notifications/inbox?state=all').json()['items']
    assert sum(row['unread'] for row in rows)==3
    assert client.get('/notifications/inbox/summary').json()['unread_count']==3
    with Session(engine) as db:
        for task in db.scalars(select(Task).where(Task.id.like('f3-%'))):task.assignee_id=None
        db.commit()
    assert client.get('/notifications/inbox/summary').json()['unread_count']==0
    assert not client.get('/notifications/inbox').json()['items']
    assert not any(row['unread'] for row in client.get('/notifications/inbox?state=all').json()['items'])


def setup_price(engine,enabled=False,**policy):
    with Session(engine) as db:
        db.add(ProductPolicy(tenant_id='pa1',sku_id='sku',price_floor=50,price_ceiling=200,max_price_step_pct=30))
        if enabled: db.add(ApprovalPolicy(tenant_id='pa1',object_type='price_change',enabled=True,roles=['head'],**policy))
        db.commit()
    return {'provider':'wb','kind':'price','subject':'sku','payload':{'sku_id':'sku','external_sku':'1','price':'100','discount':0,'before':{'price':'110','discount':0}}}


def test_manual_price_corridor_step_warning_and_confirmation_revalidation(client,populated,engine):
    body=setup_price(engine)
    outside=client.post('/v3/actions',json={**body,'payload':{**body['payload'],'price':'1'}})
    assert outside.status_code==422 and 'ниже минимума 50,00 ₽' in outside.json()['detail']
    above=client.post('/v3/actions',json={**body,'payload':{**body['payload'],'price':'250'}})
    assert above.status_code==201,above.text
    bad=above.json()['items'][0]
    assert bad['preview']['validation_errors'] and bad['preview']['validation_warnings']
    assert client.post('/v3/actions/'+bad['id']+'/confirm',json={'version':1}).status_code==422
    row=client.post('/v3/actions',json=body).json()['items'][0]
    assert client.post('/v3/actions/'+row['id']+'/confirm',json={'version':1}).status_code==403
    client.app.dependency_overrides[actor]=lambda:user(identity='reviewer')
    with Session(engine) as db:
        policy=db.scalar(select(ProductPolicy));policy.price_floor=120;db.commit()
    assert client.post('/v3/actions/'+row['id']+'/confirm',json={'version':1}).status_code==422
    with Session(engine) as db: assert not db.scalar(select(ApprovalExecution))


def test_price_gate_and_result_notification_only_for_author(client,populated,engine):
    body=setup_price(engine,enabled=True)
    created=client.post('/v3/actions',json=body)
    assert created.status_code==201,created.text
    row=created.json()['items'][0];approval_id=row['preview']['approval_id']
    client.app.dependency_overrides[actor]=lambda:user(identity='reviewer')
    assert client.post('/v3/actions/'+row['id']+'/confirm',json={'version':1}).status_code==409
    client.app.dependency_overrides[actor]=lambda:user()
    own=client.post('/v3/tasks/tools/approvals/'+approval_id+'/decision',json={'version':1,'decision':'approve'})
    assert own.status_code==403
    client.app.dependency_overrides[actor]=lambda:user(identity='reviewer')
    decision=client.post('/v3/tasks/tools/approvals/'+approval_id+'/decision',json={'version':1,'decision':'approve'})
    assert decision.status_code==200,decision.text
    assert not [r for r in client.get('/notifications/inbox?state=all').json()['items'] if r['kind']=='approval.result']
    client.app.dependency_overrides[actor]=lambda:user()
    assert any(r['kind']=='approval.result' for r in client.get('/notifications/inbox?state=all').json()['items'])
    client.app.dependency_overrides[actor]=lambda:user(identity='reviewer')
    confirmed=client.post('/v3/actions/'+row['id']+'/confirm',json={'version':1})
    assert confirmed.status_code==200,confirmed.text
    with Session(engine) as db: assert db.scalar(select(ApprovalExecution)).object_id==row['preview']['price_change_id']


def test_self_exception_requires_reason_and_is_audited(client,populated,engine):
    body=setup_price(engine,enabled=False)
    with Session(engine) as db:
        db.add(ApprovalPolicy(tenant_id='pa1',object_type='price_change',enabled=False,forbid_self_decision=False));db.commit()
    row=client.post('/v3/actions',json=body).json()['items'][0]
    assert client.post('/v3/actions/'+row['id']+'/confirm',json={'version':1}).status_code==422
    assert client.post('/v3/actions/'+row['id']+'/confirm',json={'version':1,'reason':'Замещаю согласующего по решению команды'}).status_code==200
    with Session(engine) as db: assert db.scalar(select(Audit).where(Audit.action=='decision.self_exception')).detail['reason']


def test_retune_plan_cas_report_and_closed_tasks_untouched(engine):
    with Session(engine) as db:
        task=Task(id='rule',tenant_id='pa1',source='v2.s6',title='Правило',role='marketplace_manager',created_at=datetime(2026,11,3,14,tzinfo=timezone.utc),due_at=datetime(2026,11,4,14,tzinfo=timezone.utc))
        db.add(task);db.commit()
        plan=task_deadline_retune.plan(db,'pa1');assert len(plan['items'])==1
        task.version+=1;db.commit()
        with pytest.raises(Exception,match='409'):task_deadline_retune.apply(db,user(),plan)
        current=task_deadline_retune.plan(db,'pa1')
        assert task_deadline_retune.apply(db,user(),current)==1
        db.commit();db.refresh(task)
        assert utc(task.due_at).astimezone(recurring_v2.ZONE).date()==date(2026,11,5)
        assert db.scalar(select(BusinessCalendar)).version==1
        assert db.scalar(select(Audit).where(Audit.action=='task.deadline_retuned'))


def test_trial_reports_creation_closure_assignment_priority_and_observe(client,populated,engine,monkeypatch):
    with Session(engine) as db:
        db.add_all([Task(id='old',tenant_id='pa1',source='v2.s6',object_ref='gone',title='Закрыть',role='marketplace_manager',due_at=now()),
                    Task(id='raise',tenant_id='pa1',source='v2.s6',object_ref='existing',title='Старое название',role='marketplace_manager',priority='normal',due_at=now())])
        db.commit()
    monkeypatch.setattr(workspace_signals,'candidates',lambda *args:({'new':'Новый случай','existing':('Уточнить','high')},{'gone','new','existing'}))
    body={'code':'S6','version':0,'mode':'active','config':{'rating':3},'assignee_id':'employee'}
    trial=client.post('/v3/autopilot/task-rules/trial',json=body)
    assert trial.status_code==200,trial.text
    assert {'create','close','assign','raise','update'} <= {row['action'] for row in trial.json()['changes']}
    observed=client.post('/v3/autopilot/task-rules/trial',json={**body,'mode':'observe'})
    assert observed.status_code==200,observed.text
    assert observed.json()['projected'] and observed.json()['result']['created']==1
    with Session(engine) as db:
        assert db.get(Task,'old').status=='open'
        assert db.get(Task,'raise').priority=='normal'
        assert not db.scalar(select(Task.id).where(Task.object_ref=='new'))
        assert not db.scalar(select(Audit.id).where(Audit.action=='workspace.signals_evaluated'))


def test_check_now_acl_empty_and_regular_rule(client,populated,engine,monkeypatch):
    endpoint='/v3/autopilot/task-rules/S6/run'
    assert client.post(endpoint).status_code==404
    with Session(engine) as db:
        db.add(WorkspaceSignalRule(tenant_id='pa1',code='S6',mode='active',config={'rating':3}));db.commit()
    monkeypatch.setattr(workspace_signals,'candidates',lambda *args:({},set()))
    assert client.post(endpoint).status_code==200
    client.app.dependency_overrides[actor]=lambda:user('marketplace_manager')
    assert client.post(endpoint).status_code==403


def test_decision_policy_controls_are_tenant_scoped_and_head_only(client):
    path='/v3/tasks/tools/decision-policies'
    listed=client.get(path);assert listed.status_code==200
    own=next(row for row in listed.json()['items'] if row['object_type']=='price_change')
    assert own['forbid_self_decision'] is True
    body={key:value for key,value in own.items() if key not in ('allowed_roles','object_type')}
    assert client.put(path+'/price_change',json={**body,'forbid_self_decision':False}).status_code==200
    assert client.put(path+'/price_change',json=body).status_code==409
    client.app.dependency_overrides[actor]=lambda:user('marketplace_manager')
    assert client.put(path+'/price_change',json=body).status_code==403


def test_calendar_preset_can_replace_custom_settings_with_current_version(client):
    saved=client.put('/v3/settings/calendar',json={'version':0,'timezone':'UTC','workweek':[0],'start_minute':600,'end_minute':660,'overrides':[]})
    assert saved.status_code==200
    preset=client.get('/v3/settings/calendar/preset')
    assert preset.status_code==200
    assert any(row['date']=='2027-02-20' and row['working'] for row in preset.json()['overrides'])
    applied=client.put('/v3/settings/calendar',json={**preset.json(),'version':saved.json()['version']})
    assert applied.status_code==200
    assert applied.json()['start_minute']==540 and applied.json()['timezone']=='Europe/Moscow'


def test_empty_assignment_and_new_route_authentication(client,populated):
    receipt=client.post('/v3/interaction/assign-overdue',json={'assignee_id':'employee'})
    assert receipt.status_code==200 and receipt.json()['items']==[]
    undo='/v3/interaction/undo-batches/'+receipt.json()['undo_id']
    assert client.post(undo).status_code==200
    assert client.post(undo).status_code==409
    assert client.post('/v3/interaction/assign-overdue',json={'assignee_id':'missing'}).status_code==422
    client.app.dependency_overrides[actor]=lambda:user('designer')
    assert client.post('/v3/interaction/assign-overdue',json={'assignee_id':'employee'}).status_code==403
    assert client.get('/v3/settings/calendar/preset').status_code==200
    assert client.get('/v3/tasks/tools/decision-policies').json()['can_configure'] is False
    client.app.dependency_overrides.pop(actor)
    assert client.get('/v3/tasks/tools/decision-policies').status_code==401
    assert client.get('/v3/settings/calendar/preset').status_code==401
    assert client.post('/v3/autopilot/task-rules/S6/run').status_code==401
    assert client.post('/v3/interaction/task-batches',json={'items':[{'id':'task','version':1,'status':'cancelled'}]}).status_code==401
    assert client.post(undo).status_code==401


def test_trial_includes_merging_individual_tasks_without_persisting(engine,client,monkeypatch):
    from apps.api.services import signal_noise
    with Session(engine) as db:
        db.add(Task(id='individual',tenant_id='pa1',title='Частный случай',role='marketplace_manager',source='v2.s6',object_ref='single',due_at=now()))
        db.commit()
    group={'title':'Общая проблема','items':[{'ref':'single','label':'Частный случай','href':'/tasks/individual'}]}
    monkeypatch.setattr(workspace_signals,'candidates',lambda *args:({'group':{'title':'Объединённая задача','group':group}},{'single','group'}))
    monkeypatch.setattr(signal_noise,'stabilize',lambda rule,active,known,*args:(active,known,0))
    monkeypatch.setattr(signal_noise,'aggregate',lambda rule,active,known,*args:(active,known,{},0))
    response=client.post('/v3/autopilot/task-rules/trial',json={'code':'S6','version':0,'mode':'active','config':{'rating':3}})
    assert response.status_code==200,response.text
    assert 'merge' in [row['action'] for row in response.json()['changes']]
    with Session(engine) as db:
        assert db.get(Task,'individual').status=='open'
        assert not db.scalar(select(Task.id).where(Task.object_ref=='group'))


def test_worker_cas_does_not_overwrite_cancelled_action(engine,monkeypatch):
    from apps.api.mp_action_models import MPAction, MPActionLane
    from apps.api.services import mp_action_worker, mp_actions
    with Session(engine) as db:
        db.add(MPActionLane(provider='wb',catalog_cursor={}))
        db.add(MPAction(id='race',tenant_id='pa1',provider='wb',kind='question_answer',subject='sku',payload={},preview={},request={},response={},created_by='person',status='confirmed',confirmed_at=now(),version=1))
        db.commit()
    with Session(engine) as db:
        original=db.scalar
        def read_before_cancel(statement,*args,**kwargs):
            result=original(statement,*args,**kwargs)
            if isinstance(result,MPAction) and result.status=='confirmed':
                with Session(engine) as other: mp_actions.cancel(other,user(),'race',1)
            return result
        monkeypatch.setattr(db,'scalar',read_before_cancel)
        assert mp_action_worker.step(db,'wb',executor_factory=lambda *args:pytest.fail('Cancelled work reached transport'))=='changed'
    with Session(engine) as db:
        assert db.get(MPAction,'race').status=='cancelled'
