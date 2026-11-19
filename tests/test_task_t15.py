"""T15 contract: local SQLite, denied network, synthetic personal identities."""
from datetime import date, datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session
from apps.api.models import Audit, Task, TaskDependency, TaskMention, TaskTelegramDelivery, Notification
from apps.api.workspace_models import Employee
from apps.api.workspace_v2_models import WorkspaceTaskSchedule
from apps.api.platform_models import PlatformUserPrefs
from apps.api.calendar_models import BusinessCalendar
from apps.api.security import actor
from apps.api.services import recurring_v2, task_telegram, telegram_report_bot as bot, telegram_report_settings as config, platform_team
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401

NOW = datetime(2026, 11, 24, 6, tzinfo=timezone.utc)
ROOT = '/v3/tasks'


def task(client, title='Новая задача', **extra):
    r = client.post(ROOT, json={'title': title, 'role': 'marketplace_manager', 'assignee_id': 'employee', **extra})
    assert r.status_code == 201, r.text
    return r.json()


def read(client, identity='task'):
    r = client.get(ROOT+'/'+identity)
    assert r.status_code == 200, r.text
    return r.json()


def test_subtasks_level_limit_visibility_and_atomic_close(client, populated, engine):
    child = task(client, parent_id='task')
    parent = read(client)
    assert parent['subtask_total'] == 1 and parent['subtask_done'] == 0
    assert parent['subtasks'][0]['id'] == child['id']
    assert client.post(ROOT, json={'title':'Внук задачи', 'role':'marketplace_manager','parent_id':child['id']}).status_code == 409
    assert client.post(ROOT, json={'title':'Не та роль', 'role':'designer','parent_id':'task'}).status_code == 422
    r = client.patch(ROOT+'/task', json={'version':parent['version'], 'complete':True})
    assert r.status_code == 409 and 'Закрыть все' in r.json()['detail']
    assert read(client)['status'] == 'open'  # first transition rolled back too
    client.app.dependency_overrides[actor] = lambda:user('designer')
    assert client.get(ROOT+'/'+child['id']).status_code == 404
    client.app.dependency_overrides[actor] = lambda:user('marketplace_manager', identity='someone')
    assert client.post(ROOT, json={'title':'Чужая подзадача','role':'marketplace_manager','parent_id':'task'}).status_code == 403
    client.app.dependency_overrides[actor] = lambda:user()
    r = client.post(ROOT+'/task/subtasks/close-all', json={'version':parent['version']})
    assert r.status_code == 200, r.text
    parent = r.json()
    assert parent['subtask_done'] == 1
    assert client.patch(ROOT+'/task', json={'version':parent['version'],'complete':True}).status_code == 200
    other = task(client)
    with Session(engine) as db:
        db.add_all([Task(tenant_id='pa1',title=f'Пункт {i}',role='marketplace_manager',parent_id=other['id']) for i in range(50)]);db.commit()
    assert client.post(ROOT, json={'title':'Пятьдесят первая','role':'marketplace_manager','parent_id':other['id']}).status_code == 409


def test_checklist_conversion_and_version(client, populated):
    r = client.patch(ROOT+'/task', json={'version':1,'checklist':[{'key':'','label':'Подготовить обложку','done':False}]})
    assert r.status_code == 200, r.text
    r = client.post(ROOT+'/task/checklist/convert', json={'version':r.json()['version'],'index':0})
    assert r.status_code == 201, r.text
    assert not r.json()['checklist'] and r.json()['subtasks'][0]['title'] == 'Подготовить обложку'
    assert client.post(ROOT+'/task/checklist/convert', json={'version':1,'index':0}).status_code == 409


def test_dependency_cycle_tenant_confirmation_and_notification(client, populated, engine):
    a, b, c = [task(client, title=s) for s in ('Макет карточки','Проверка макета','Публикация карточки')]
    def dep(first, second):
        return client.post(ROOT+'/'+first['id']+'/dependencies', json={'version':read(client, first['id'])['version'],'blocked_by_id':second['id']})
    assert dep(a,b).status_code == dep(b,c).status_code == 200
    assert dep(c,a).status_code == 409
    assert dep(a,{'id':'other-task'}).status_code == 404
    assert read(client,a['id'])['blocked_by'][0]['title'] == b['title']
    assert read(client,b['id'])['blocks'][0]['id'] == a['id']
    version = read(client,a['id'])['version']
    r = client.patch(ROOT+'/'+a['id'], json={'version':version,'status':'in_progress'})
    assert r.status_code == 409 and 'Всё равно начать' in r.json()['detail']
    assert client.patch(ROOT+'/'+a['id'], json={'version':version,'status':'in_progress','start_blocked':True}).status_code == 200
    assert client.patch(ROOT+'/'+c['id'], json={'version':c['version'],'complete':True}).status_code == 200
    assert not read(client,b['id'])['blocked_by']
    with Session(engine) as db:
        notice = db.scalar(select(Notification).where(Notification.kind == 'task.unblocked'))
        assert notice.subject == 'person' and notice.object_ref == b['id']
    r = client.post(ROOT+'/'+a['id']+'/dependencies/remove', json={'version':read(client,a['id'])['version'],'blocked_by_id':b['id']})
    assert r.status_code == 200 and not r.json()['blocked_by']


def test_mentions_stable_ids_edits_no_duplicate_and_inbox_acl(client, populated, engine):
    with Session(engine) as db:
        db.add(Employee(id='designer', tenant_id='pa1', subject='design', name='Дизайнер', roles=['designer']));db.commit()
    people = client.get(ROOT+'/task/mention-people').json()['items']
    assert next(p for p in people if p['id']=='designer')['can_mention'] is False
    r = client.post(ROOT+'/task/comments', json={'version':1,'text':'@Дизайнер посмотри','mention_ids':['designer']})
    assert r.status_code == 422 and 'нет доступа' in r.text
    r = client.post(ROOT+'/task/comments', json={'version':1,'text':'@Менеджер посмотри','mention_ids':['employee','employee']})
    assert r.status_code == 201, r.text
    comment = r.json()
    for i in range(2):
        r = client.patch(ROOT+'/task/comments/'+comment['id'], json={'version':read(client)['version'],'text':'Исправленный @Менеджер','mention_ids':['employee']})
        assert r.status_code == 200, r.text
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(TaskMention)) == 1
        assert db.scalar(select(Notification).where(Notification.kind=='task.mention')).event_count == 1
        assert db.scalar(select(Audit).where(Audit.id==comment['id'])).detail['text'] == '@Менеджер посмотри'
    assert read(client)['comments'][0]['text'] == 'Исправленный @Менеджер'
    client.app.dependency_overrides[actor] = lambda:user('marketplace_manager')
    r = client.get('/notifications/inbox?state=all')
    assert r.status_code == 200, r.text
    assert any(n['kind']=='task.mention' for n in r.json()['items'])
    client.app.dependency_overrides[actor] = lambda:user('designer',identity='design')
    assert not client.get('/notifications/inbox?state=all').json()['items']
    assert client.get(ROOT+'/task/mention-people').status_code == 404


def test_schedule_multiday_last_day_interval_and_no_catchup(client, populated, engine, monkeypatch):
    monkeypatch.setattr(recurring_v2,'now',lambda:NOW)
    r = client.post('/v3/tasks/tools/schedules', json={'title':'Месячная проверка','role':'marketplace_manager','every':'month','monthday':0})
    assert r.status_code == 201, r.text
    identity = r.json()['id']
    with Session(engine) as db:
        schedule = db.get(WorkspaceTaskSchedule,identity)
        assert recurring_v2.on_or_after(schedule,date(2026,2,1)) == date(2026,2,28)
        schedule.next_on=date(2026,1,31);db.commit()
    instant=datetime(2026,11,30,6,tzinfo=timezone.utc)
    assert recurring_v2.tick(engine,instant)['created'] == 1
    assert recurring_v2.tick(engine,instant)['created'] == 0
    with Session(engine) as db:
        generated=list(db.scalars(select(Task).where(Task.schedule_id==identity)))
        assert len(generated)==1 and generated[0].schedule_on==date(2026,11,30)
        schedule=db.get(WorkspaceTaskSchedule,identity)
        schedule.every='week';schedule.weekdays=[0,4];schedule.weekday=0
        assert recurring_v2.on_or_after(schedule,date(2026,11,24)) == date(2026,11,27)
        schedule.every='interval';schedule.anchor_on=date(2026,11,1);schedule.interval_days=7
        assert recurring_v2.on_or_after(schedule,date(2026,11,24)) == date(2026,11,29)


def test_quick_repeat_is_editable_and_stoppable_from_task(client, populated):
    repeat={'title':'Каждый понедельник','role':'marketplace_manager','every':'week','weekday':0,'assignee_id':'employee'}
    item=task(client, repeat=repeat)
    assert item['series']['next_on'] and item['series']['active']
    r=client.put(ROOT+'/'+item['id']+'/repeat', params={'version':item['version'],'schedule_version':item['series']['version']}, json={**repeat,'active':False})
    assert r.status_code==200, r.text
    assert not r.json()['series']['active']
    assert client.put(ROOT+'/'+item['id']+'/repeat', params={'version':item['version']},json=repeat).status_code==409


@pytest.fixture
def telegram(engine, populated, monkeypatch):
    monkeypatch.setattr(task_telegram,'now',lambda:NOW)
    monkeypatch.setattr(bot,'now',lambda:NOW)
    monkeypatch.setattr(config,'secret_values',lambda:{'TELEGRAM_BOT_TOKEN':'12345:'+'x'*25})
    monkeypatch.setattr(config,'bot_tenant',lambda:'pa1')
    monkeypatch.setattr(bot,'menu_enabled',lambda:True)
    with Session(engine) as db:
        task_telegram.put(db,'pa1','global',{'version':1,'enabled':True})
        task_telegram.put(db,'pa1','person',{'version':1,'digest_enabled':True,'mentions_enabled':True,'daily_minute':540})
        bot.write(db,'pa1',bot.BINDING,{'subject':'person','active':True,'sender':123456,'chat':123456,'roles':['marketplace_manager'],'expires_at':(NOW+timedelta(days=30)).isoformat()})
        db.get(Task,'task').due_at=NOW-timedelta(days=1)
        db.add(Task(tenant_id='pa1',title='Задача на сегодня',role='marketplace_manager',assignee_id='employee',due_at=NOW+timedelta(hours=5)))
        db.add(Audit(tenant_id='pa1',actor='head',action='task.assigned',created_at=NOW-timedelta(hours=2),detail={'id':'task'}))
        db.commit()


def test_personal_digest_blocks_quiet_days_idempotence_disable_and_no_replay(engine, telegram):
    sent=[]
    def transport(*args): sent.append(args)
    assert task_telegram.dispatch(engine,transport=transport,at=NOW-timedelta(minutes=1))['sent']==0
    assert task_telegram.dispatch(engine,transport=transport,at=NOW)['sent']==1
    assert task_telegram.dispatch(engine,transport=transport,at=NOW)['sent']==0
    text=sent[0][2]['text']
    assert all(label in text for label in ('Просроченные','На сегодня','Ждут моего решения','Новые назначения','Открыть в платформе','Задача на сегодня'))
    assert text.count('Проверить карточку')==2
    saturday=datetime(2026,11,28,6,tzinfo=timezone.utc)
    assert task_telegram.dispatch(engine,transport=transport,at=saturday)['sent']==0
    with Session(engine) as db:
        db.add(BusinessCalendar(tenant_id='pa1',timezone='Europe/Moscow',workweek=[0,1,2,3,4],start_minute=540,end_minute=1080,overrides=[{'date':'2026-11-25','working':False}]))
        db.commit()
    assert task_telegram.dispatch(engine,transport=transport,at=NOW+timedelta(days=1))['sent']==0
    def failure(*_): raise TimeoutError('synthetic uncertain delivery')
    assert task_telegram.dispatch(engine,transport=failure,at=NOW+timedelta(days=2))['sent']==0
    assert task_telegram.dispatch(engine,transport=transport,at=NOW+timedelta(days=2))['sent']==0
    with Session(engine) as db:
        assert db.scalar(select(TaskTelegramDelivery).where(TaskTelegramDelivery.window_key=='2026-11-26')).state=='uncertain'
        task_telegram.put(db,'pa1','global',{'version':2,'enabled':False});db.commit()
    assert task_telegram.dispatch(engine,transport=transport,at=NOW+timedelta(days=3))['sent']==0
    assert len(sent)==1


def test_mention_delivery_and_global_personal_optout(client, engine, telegram):
    r=client.post(ROOT+'/task/comments',json={'version':1,'text':'@Менеджер','mention_ids':['employee']})
    assert r.status_code==201, r.text
    sent=[]
    task_telegram.dispatch(engine,transport=lambda *args:sent.append(args),at=NOW)
    assert len(sent)==2 and any('Вас упомянули' in args[2]['text'] for args in sent)
    with Session(engine) as db:
        task_telegram.put(db,'pa1','person',{'version':2,'digest_enabled':False,'mentions_enabled':False,'daily_minute':540});db.commit()
    r=client.post(ROOT+'/task/comments',json={'version':read(client)['version'],'text':'@Менеджер ещё','mention_ids':['employee']})
    assert r.status_code==201, r.text
    task_telegram.dispatch(engine,transport=lambda *args:sent.append(args),at=NOW+timedelta(days=1))
    assert len(sent)==2


def test_committee_milestones_stay_out_of_task_telegram(engine, telegram):
    from apps.api.models import TaskApproval
    from apps.api.services import automation, platform_tasks

    user = {'id': 'person', 'tenant_id': 'pa1', 'roles': ['marketplace_manager']}
    with Session(engine) as db:
        overdue = platform_tasks.assortment_milestone(db, user, 'launch', 'card', 'Веха запуска просрочена',
            'marketplace_manager', 'employee', NOW - timedelta(days=1), '/new-products?launch=launch')
        today = platform_tasks.assortment_milestone(db, user, 'launch', 'review_30', 'Веха запуска на сегодня',
            'marketplace_manager', 'employee', NOW + timedelta(hours=1), '/new-products?launch=launch')
        today.created_at = NOW - timedelta(hours=1)
        db.add(TaskApproval(tenant_id='pa1', task_id=today.id, round_no=1, step_order=1, approver_user_id='person',
            label='Проверить веху', status='pending', requested_by='head', requested_role='head'))
        task_telegram.enqueue_mention(db, today, db.get(Employee, 'employee'), 'new-mention')
        assert not db.scalar(select(TaskTelegramDelivery))
        db.add(TaskTelegramDelivery(tenant_id='pa1', subject='person', kind='mention', window_key='old-mention',
            task_id=today.id, text=today.title))
        automation.check_overdue(db, 'pa1', NOW)
        assert db.scalar(select(Notification).where(Notification.kind == 'task.overdue', Notification.object_ref == overdue.id))
        db.commit()

    sent = []
    assert task_telegram.dispatch(engine, transport=lambda *args: sent.append(args), at=NOW) == {'sent': 1}
    message = sent[0][2]['text']
    assert 'Задача на сегодня' in message
    assert 'Веха запуска' not in message
    with Session(engine) as db:
        assert db.scalar(select(TaskTelegramDelivery).where(TaskTelegramDelivery.window_key == 'old-mention')).state == 'cancelled'


def test_settings_default_cas_and_admin_switch(client, populated):
    root='/v3/settings/task-telegram'
    r=client.get(root)
    assert r.status_code==200, r.text
    assert r.json()['daily_minute']==540 and not r.json()['digest_enabled'] and not r.json()['global_enabled']
    assert client.put(root,json={'version':0,'global_enabled':True}).status_code==403
    client.app.dependency_overrides[actor]=lambda:user('admin')
    r=client.put(root,json={'version':0,'global_enabled':True,'global_version':0,'digest_enabled':True})
    assert r.status_code==200 and r.json()['global_enabled']
    assert client.put(root,json={'version':0}).status_code==409
    assert client.post(root+'/link').status_code==403  # synthetic login is not a local account
    assert client.delete(root+'/link').status_code==204
    client.app.dependency_overrides.pop(actor)
    assert client.get(root).status_code==401


def test_workload_control_counts_and_self_only(client, populated, engine, monkeypatch):
    monkeypatch.setattr(platform_team,'now',lambda:NOW)
    with Session(engine) as db:
        db.get(Task,'task').due_at=NOW-timedelta(days=1)
        db.add(Employee(id='other-person',tenant_id='pa1',subject='other-person',name='Другой менеджер',roles=['marketplace_manager']))
        db.add(Task(tenant_id='pa1',title='На следующую неделю',role='marketplace_manager',assignee_id='employee',due_at=NOW+timedelta(days=7)))
        db.add(Task(tenant_id='pa1',title='Чужая задача',role='marketplace_manager',assignee_id='other-person'))
        db.commit()
    r=client.get('/v3/team/people?workload=true&week=2026-11-24')
    assert r.status_code==200, r.text
    rows=r.json()['items']; me=next(p for p in rows if p['id']=='employee')
    assert me['open_tasks']==2 and me['overdue']==1
    assert [w['tasks'] for w in me['weeks'][:2]]==[1,1] and me['team_median']==1.5
    client.app.dependency_overrides[actor]=lambda:user('marketplace_manager')
    r=client.get('/v3/team/people?workload=true&week=2026-11-24')
    assert r.status_code==200 and [p['id'] for p in r.json()['items']]==['employee']
    assert r.json()['open_tasks']==2


def test_t15_migration_up_down(engine):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.autogenerate import compare_metadata
    from apps.api.models import Base
    path=Path('apps/api/migrations/versions/t15a1b2c3d4e_task_collaboration.py')
    spec=importlib.util.spec_from_file_location('t15migration',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    assert module.down_revision=='x14a1b2c3d4e'
    with engine.begin() as conn:
        module.op=Operations(MigrationContext.configure(conn));module.downgrade()
        assert 'task_dependencies' not in inspect(conn).get_table_names()
        assert 'parent_id' not in {c['name'] for c in inspect(conn).get_columns('tasks')}
        module.upgrade()
        changes=compare_metadata(MigrationContext.configure(conn,opts={'compare_type':True}),Base.metadata)
        assert not changes, changes


@pytest.mark.parametrize('method,path,body',[
    ('post','/dependencies',{'version':1,'blocked_by_id':'task'}),
    ('post','/dependencies/remove',{'version':1,'blocked_by_id':'task'}),
    ('post','/subtasks/close-all',{'version':1}),
    ('post','/checklist/convert',{'version':1,'index':0}),
    ('patch','/comments/missing',{'version':1,'text':'Текст'}),
    ('put','/repeat?version=1',{'title':'Серия задач','role':'head','every':'day'}),
])
def test_collaboration_endpoints_missing_tenant_and_no_write(client, populated, method, path, body):
    assert getattr(client,method)(ROOT+'/missing'+path,json=body).status_code==404
    client.app.dependency_overrides[actor]=lambda:user(tenant='other-tenant')
    assert getattr(client,method)(ROOT+'/task'+path,json=body).status_code==404
    client.app.dependency_overrides[actor]=lambda:user('viewer')
    assert getattr(client,method)(ROOT+'/task'+path,json=body).status_code==403


def test_digest_approval_block_limit_and_current_acl(engine, telegram):
    from apps.api.models import TaskApproval
    with Session(engine) as db:
        db.add(TaskApproval(tenant_id='pa1',task_id='task',round_no=1,step_order=1,approver_user_id='person',
            approver_role=None,label='Проверить результат',status='pending',requested_by='head',requested_role='head'))
        for i in range(8):
            db.add(Task(tenant_id='pa1',title=f'Срочная задача {i}',role='marketplace_manager',assignee_id='employee',due_at=NOW-timedelta(days=2)))
        db.commit()
        text=task_telegram.build_text(db,{'id':'person','tenant_id':'pa1','roles':['marketplace_manager']},NOW)
        assert 'Ждут моего решения\n• Проверить карточку' in text
        overdue=text.split('Просроченные\n')[1].split('\n\n')[0]
        assert len(overdue.splitlines())==5
        db.get(Employee,'employee').active=False;db.commit()
    sent=[]
    assert task_telegram.dispatch(engine,transport=lambda *args:sent.append(args),at=NOW)['sent']==0
    assert not sent


def test_digest_new_assignments_include_instrumented_and_generated_creation(engine, telegram):
    with Session(engine) as db:
        db.add(Task(tenant_id='pa1',title='Новое назначение расписания',role='marketplace_manager',assignee_id='employee',
            created_at=NOW-timedelta(hours=1),source='recurring',object_ref='series-ref'))
        db.commit()
        text=task_telegram.build_text(db,{'id':'person','tenant_id':'pa1','roles':['marketplace_manager']},NOW)
        assert 'Новое назначение расписания' in text.split('Новые назначения за сутки\n')[1]


@pytest.mark.parametrize('label',['ТЗ','Длинный пункт '+('а'*260)])
def test_checklist_conversion_preserves_short_and_long_labels(client, populated, label):
    r=client.patch(ROOT+'/task',json={'version':1,'checklist':[{'key':'','label':label,'done':False}]})
    assert r.status_code==200, r.text
    r=client.post(ROOT+'/task/checklist/convert',json={'version':r.json()['version'],'index':0})
    assert r.status_code==201,r.text
    child=read(client,r.json()['subtasks'][0]['id'])
    assert 3<=len(child['title'])<=200 and child['description']==label
