"""P31 uses the existing task ACL, CAS, batch transaction and audit/undo path."""
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from apps.api.models import Audit, Task, now
from apps.api.security import actor
from apps.api.services import platform_tasks, tasks_v2
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401


def test_quick_create_unscheduled_and_fields_undo(client, populated, engine):
    response = client.post('/v3/tasks', json={'title':'Новая карточка', 'role':'marketplace_manager',
        'assignee_id':'employee', 'labels':['дизайн','дизайн'], 'description':'Исходное описание', 'sku_id':'sku'})
    assert response.status_code == 201, response.text
    task = response.json()
    assert task['due_at'] is None and task['bucket'] is None and task['labels'] == ['дизайн']
    assert task['description'] == 'Исходное описание'
    changed = client.post('/v3/interaction/tasks/'+task['id'], json={'version':task['version'],
        'title':'Изменённый заголовок','labels':['проверка'],'description':'Описание','priority':'high','sku_id':None})
    assert changed.status_code == 200, changed.text
    receipt = changed.json()
    assert receipt['item']['labels'] == ['проверка'] and receipt['item']['product'] is None
    undone = client.post('/v3/interaction/undo-batches/'+receipt['undo_id'])
    assert undone.status_code == 200, undone.text
    restored = undone.json()[0]
    assert restored['title'] == task['title'] and restored['description'] == task['description']
    assert restored['labels'] == task['labels'] and restored['product'] == task['product']
    with Session(engine) as db:
        assert db.scalar(select(Audit).where(Audit.action=='task.fields_changed'))


def test_presets_and_null_deadline_cursor(client, populated, engine, monkeypatch):
    instant = datetime(2026,11,16,21,1,tzinfo=timezone.utc) # 17th in Moscow
    monkeypatch.setattr(platform_tasks,'now',lambda:instant)
    with Session(engine) as db:
        db.get(Task,'task').due_at = instant + timedelta(days=1)
        for i,due in enumerate([None,None,instant-timedelta(days=1),instant+timedelta(days=14),instant+timedelta(days=15)]):
            db.add(Task(id=f'compact-{i}',tenant_id='pa1',title='Задача',role='marketplace_manager',source='manual',status='open',assignee_id='employee',due_at=due))
        db.commit()
    assert client.get('/v3/tasks?preset=undated').json()['total'] == 2
    assert client.get('/v3/tasks?preset=today').json()['total'] == 1
    assert client.get('/v3/tasks?preset=upcoming').json()['total'] == 2
    assert client.get('/v3/tasks?preset=inbox').json()['total'] == 6
    ids=[];cursor=None
    while True:
        page=client.get('/v3/tasks',params={'limit':1,**({'cursor':cursor} if cursor else {})}).json()
        ids.extend(t['id'] for t in page['items']);cursor=page['next_cursor']
        if not cursor:break
    assert len(ids)==len(set(ids))==6
    assert set(ids[-2:]) == {'compact-0','compact-1'}


def test_null_deadlines_do_not_break_legacy_queue_or_sla(client,populated,engine):
    from apps.api.services.sla import halfway_reached
    with Session(engine) as db:
        task=db.get(Task,'task');task.due_at=None;db.commit()
        assert not halfway_reached(task,now())
        assert tasks_v2.queue(db,user())['items'][0]['due_at'] is None
        assert tasks_v2.detail(db,user(),task)['due_on'] is None
    assert client.get('/v3/tasks/task').status_code == 200
    assert client.get('/v3/myday').status_code == 200
    assert client.get('/v3/tasks/tools/export').status_code in (405,404)


def test_deadline_removal_preserves_sla_and_undo(client,populated,engine):
    with Session(engine) as db:
        db.get(Task,'task').sla_snapshot={'basis':'manual','platform':{'labels':['WB']}}
        db.commit()
    receipt=client.post('/v3/interaction/tasks/task',json={'version':1,'due_on':None}).json()
    assert receipt['item']['due_at'] is None
    assert client.post('/v3/interaction/undo-batches/'+receipt['undo_id']).json()[0]['due_at'] is not None
    with Session(engine) as db:
        assert db.get(Task,'task').sla_snapshot == {'basis':'manual','platform':{'labels':['WB']}}


@pytest.mark.parametrize('patch',[{'title':'Правка'},{'description':'Описание'},{'priority':'high'},{'labels':['тест']},{'sku_id':None},{'due_on':None}])
def test_field_acl_cas_empty_and_tenant(client,populated,patch):
    assert client.post('/v3/interaction/tasks/missing',json={'version':1,**patch}).status_code == 404
    assert client.post('/v3/interaction/tasks/task',json={'version':99,**patch}).status_code == 409
    client.app.dependency_overrides[actor]=lambda:user('designer')
    assert client.post('/v3/interaction/tasks/task',json={'version':1,**patch}).status_code == 404
    client.app.dependency_overrides[actor]=lambda:user('marketplace_manager',identity='someone')
    assert client.post('/v3/interaction/tasks/task',json={'version':1,**patch}).status_code == 403
    client.app.dependency_overrides[actor]=lambda:user(tenant='other')
    assert client.post('/v3/interaction/tasks/task',json={'version':1,**patch}).status_code == 404
    client.app.dependency_overrides.pop(actor)
    assert client.post('/v3/interaction/tasks/task',json={'version':1,**patch}).status_code == 401


def test_batch_is_atomic_when_a_member_conflicts(client,populated,engine):
    with Session(engine) as db:
        db.add(Task(id='aaa',tenant_id='pa1',title='Задача',role='head',source='manual',due_at=None));db.commit()
    response=client.post('/v3/interaction/task-batches',json={'items':[{'id':'aaa','version':1,'labels':['новая']},{'id':'task','version':99,'labels':['новая']}]})
    assert response.status_code == 409
    assert client.get('/v3/tasks/aaa').json()['labels'] == []


def test_generated_task_cannot_lose_source_or_deadline(client,populated,engine):
    with Session(engine) as db:
        db.get(Task,'task').source='v2.s1';db.commit()
    for patch in [{'sku_id':None},{'due_on':None}]:
        assert client.post('/v3/interaction/tasks/task',json={'version':1,**patch}).status_code == 422


def test_labels_validation_and_comment_count(client,populated):
    assert client.post('/v3/interaction/tasks/task',json={'version':1,'labels':['x'*61]}).status_code == 422
    assert client.post('/v3/tasks/task/comments',json={'version':1,'text':'Комментарий'}).status_code == 201
    assert client.get('/v3/tasks').json()['items'][0]['comment_count'] == 1


def test_people_filter_is_role_scoped(client,populated):
    client.app.dependency_overrides[actor]=lambda:user('designer')
    assert client.get('/v3/tasks/filters').json()['people'] == []
    client.app.dependency_overrides[actor]=lambda:user('marketplace_manager')
    assert client.get('/v3/tasks/filters').json()['people'][0]['is_self']


def test_migration_roundtrip_and_guard(engine):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path=Path(__file__).resolve().parents[1]/'apps/api/migrations/versions/p31a6b7c8d9e_tasks_without_deadline.py'
    spec=importlib.util.spec_from_file_location('p31migration',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    with engine.begin() as conn:
        module.op=Operations(MigrationContext.configure(conn))
        module.downgrade(); module.upgrade()
        conn.execute(text("INSERT INTO tasks (id,tenant_id,title,role,source,status,priority,version,created_at,updated_at) VALUES ('null','pa1','Без срока','head','manual','open','normal',1,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        with pytest.raises(RuntimeError,match='Назначьте сроки'):module.downgrade()
        conn.execute(text("UPDATE tasks SET due_at=CURRENT_TIMESTAMP WHERE id='null'"))
        module.downgrade();module.upgrade()


def test_quick_completion_composes_transitions_and_undo(client,populated,engine):
    task=client.get('/v3/tasks/task').json()
    assert task['can_complete'] and 'done' not in task['allowed_transitions']
    changed=client.post('/v3/interaction/tasks/task',json={'version':1,'complete':True})
    assert changed.status_code == 200,changed.text
    receipt=changed.json()
    assert receipt['item']['status']=='done' and receipt['item']['version']==3
    assert client.post('/v3/interaction/undo-batches/'+receipt['undo_id']).json()[0]['status']=='open'
    from apps.api.task_transition_models import TaskTransitionFact
    with Session(engine) as db:
        assert [f.to_status for f in db.scalars(select(TaskTransitionFact).order_by(TaskTransitionFact.new_version))] == ['in_progress','done','open']


def test_quick_completion_preserves_approval_gate(client,populated,engine):
    with Session(engine) as db:
        db.get(Task,'task').status='waiting';db.commit()
    client.app.dependency_overrides[actor]=lambda:user('marketplace_manager')
    task=client.get('/v3/tasks/task').json()
    assert not task['can_complete']
    assert client.post('/v3/interaction/tasks/task',json={'version':1,'complete':True}).status_code==403
    assert client.get('/v3/tasks/task').json()['status']=='waiting'


def test_priority_deadline_sort_is_stable_across_pages(client,populated,engine):
    with Session(engine) as db:
        for identity,days in [('zz-early',0),('aa-late',2),('zz-null',None)]:
            db.add(Task(id=identity,tenant_id='pa1',title='Задача',role='head',source='manual',priority='high',due_at=now()+timedelta(days=days) if days is not None else None))
        db.commit()
    ids=[];cursor=None
    while True:
        response=client.get('/v3/tasks',params={'sort':'priority','limit':1,**({'cursor':cursor} if cursor else {})})
        assert response.status_code==200,response.text
        page=response.json();ids.extend(t['id'] for t in page['items']);cursor=page['next_cursor']
        if not cursor:break
    assert ids==['zz-early','aa-late','zz-null','task']


def test_created_task_stays_visible_in_mine(client, populated, engine):
    """17.11: a task created without an assignee vanished from the saved view «Мои»."""
    explicit = client.post('/v3/tasks', json={'title':'Без исполнителя', 'role':'marketplace_manager', 'assignee_id':None})
    assert explicit.status_code == 201, explicit.text
    assert explicit.json()['assignee_id'] is None
    mine = client.get('/v3/tasks?scope=mine').json()
    assert explicit.json()['id'] in [t['id'] for t in mine['items']]
    assert explicit.json()['id'] in [t['id'] for t in client.get('/v3/tasks?view=mine').json()['items']]
    assert explicit.json()['id'] in [t['id'] for t in client.get('/v3/tasks?preset=inbox').json()['items']]
    implicit = client.post('/v3/tasks', json={'title':'Автор берёт себе', 'role':'marketplace_manager'})
    assert implicit.status_code == 201, implicit.text
    with Session(engine) as db:
        task = db.get(Task, implicit.json()['id'])
        from apps.api.workspace_models import Employee
        mine_ids = {e.id for e in db.scalars(select(Employee).where(Employee.subject == client.get('/v3/me').json()['id']))}
        assert task.assignee_id in mine_ids | {None}
