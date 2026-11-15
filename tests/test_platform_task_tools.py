from tests.xlsx_golden import golden
"""P16 domain parity, transactions, filters and time travel; transport is forbidden."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
import socket
import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select, event
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit, Approval, Notification, SKU, Task, now
from apps.api.security import actor
from apps.api.workspace_models import Employee, Review
from apps.api.workspace_v2_models import WorkspaceSignalRule, WorkspaceTaskTemplate, WorkspaceTaskSchedule
from apps.api.services import recurring_v2, workspace_signals
from tests.test_api import client, login

ROOT='/v3'


@pytest.fixture(autouse=True)
def no_external(monkeypatch):
    def forbidden(*args, **kwargs):raise AssertionError('P16 forbids external transport')
    monkeypatch.setattr(socket.socket,'connect',forbidden)


def rule_body(**changes):
    return {'code':'S6','version':0,'mode':'active','config':{'rating':3},'assignee_id':None,**changes}


@pytest.mark.parametrize('role',['head','marketplace_manager','designer'])
def test_empty_views_permissions(client,role):
    login(client,role)
    for path in ('/autopilot/task-rules','/tasks/tools/templates','/tasks/tools/schedules','/tasks/tools/approvals','/settings/calendar'):
        response=client.get(ROOT+path)
        assert response.status_code==200,response.text
        assert response.headers['cache-control']=='no-store'
    rules=client.get(ROOT+'/autopilot/task-rules').json()
    assert len(rules['items'])==13
    assert rules['can_configure']==(role=='head')
    for method,path,body in [('put','/autopilot/task-rules',rule_body()),('post','/autopilot/task-rules/trial',rule_body(version=1 if role=='head' else 0))]:
        response=getattr(client,method)(ROOT+path,json=body)
        assert response.status_code==(200 if role=='head' else 403),response.text
    assert client.get(ROOT+'/autopilot/task-rules/S6/history').status_code==(200 if role=='head' else 403)
    template={'code':'card_approve'}
    updated=client.put(ROOT+'/tasks/tools/templates/'+template['code'],json={'version':0,'title':'Новый шаблон','steps':['Проверить'],'business_minutes':60})
    assert updated.status_code==(200 if role=='head' else 403)
    calendar=client.get(ROOT+'/settings/calendar').json();calendar.pop('can_edit')
    assert client.put(ROOT+'/settings/calendar',json=calendar).status_code==(200 if role=='head' else 403)
    assert client.post(ROOT+'/tasks/tools/export').status_code==200


def test_rule_threshold_trial_rollback_assignment_history_cas(client):
    login(client)
    with Session(app.state.engine) as db:
        person=Employee(tenant_id='demo',name='Исполнитель',subject='executor',roles=['marketplace_manager'],active=True)
        db.add(person);db.flush();person_id=person.id
        db.add_all([Review(tenant_id='demo',source_id=f'p16-{r}',sku_id=db.scalar(select(SKU.id).where(SKU.tenant_id=='demo')),channel='wb',rating=r,text='Тестовый отзыв',status='new',safety_flag=False) for r in (2,4)])
        db.commit()
    body=rule_body(assignee_id=person_id)
    first=client.post(ROOT+'/autopilot/task-rules/trial',json=body)
    assert first.status_code==200,first.text
    assert len(first.json()['items'])==1
    assert first.json()['items'][0]['assignee_id']==person_id
    second=client.post(ROOT+'/autopilot/task-rules/trial',json={**body,'config':{'rating':4}}).json()
    assert len(second['items'])==2
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Task).where(Task.source=='v2.s6'))==0
        assert db.scalar(select(func.count()).select_from(WorkspaceSignalRule))==0
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action=='workspace.signals_evaluated'))==0
    saved=client.put(ROOT+'/autopilot/task-rules',json=body)
    assert saved.status_code==200,saved.text
    rule=next(r for r in saved.json()['items'] if r['code']=='S6')
    assert rule['version']==1 and rule['assignee_id']==person_id
    assert client.put(ROOT+'/autopilot/task-rules',json=body).status_code==409
    assert client.post(ROOT+'/autopilot/task-rules/trial',json=body).status_code==409
    assert len(client.get(ROOT+'/autopilot/task-rules/S6/history').json()['items'])==1
    with Session(app.state.engine) as db:
        r=db.scalar(select(WorkspaceSignalRule).where(WorkspaceSignalRule.code=='S6'))
        assert workspace_signals.run(db,r)['created']==1
        db.flush();task=db.scalar(select(Task).where(Task.source=='v2.s6'))
        assert task.assignee_id==person_id
        db.rollback()
    for bad in ({'rating':0},{'unknown':1}):
        assert client.post(ROOT+'/autopilot/task-rules/trial',json=rule_body(version=1,config=bad)).status_code==422
    app.dependency_overrides[actor]=lambda:{'id':'other','tenant_id':'other','roles':['head']}
    assert client.get(ROOT+'/autopilot/task-rules/S6/history').json()['items']==[]
    assert client.post(ROOT+'/autopilot/task-rules/trial',json=rule_body(version=1)).status_code==409


def test_template_edit_create_frozen_checklist_and_calendar(client):
    login(client)
    code='card_approve'
    data={'version':0,'title':'Проверить карточку P16','steps':['Проверить фото','Сверить состав'],'business_minutes':60}
    template=client.put(ROOT+'/tasks/tools/templates/'+code,json=data)
    assert template.status_code==200,template.text
    assert template.json()['version']==1
    assert client.put(ROOT+'/tasks/tools/templates/'+code,json=data).status_code==409
    task=client.post(ROOT+'/tasks/tools/templates/'+code+'/create',json={'version':1})
    assert task.status_code==201,task.text
    with Session(app.state.engine) as db:
        row=db.get(Task,task.json()['id'])
        assert row.title==data['title'] and [s['label'] for s in row.checklist]==data['steps']
        assert row.source=='manual' and row.type_code==code
        assert db.scalar(select(Audit.id).where(Audit.action=='task_template.updated'))
    assert client.post(ROOT+'/tasks/tools/templates/'+code+'/create',json={'version':0}).status_code==409
    login(client,'designer')
    assert client.post(ROOT+'/tasks/tools/templates/'+code+'/create',json={'version':1}).status_code==403
    assert client.put(ROOT+'/tasks/tools/templates/missing',json=data).status_code==403


@pytest.mark.parametrize('decision,status',[('approve','approved'),('reject','rejected'),('return','returned')])
def test_approval_decision_version_author_notification(client,decision,status):
    login(client)
    routes=client.get(ROOT+'/tasks/tools/approvals').json()['routes']
    route=next(r for r in routes if r['roles']==['head'])
    login(client,'designer')
    created=client.post(ROOT+'/tasks/tools/approvals',json={'title':'Запрос P16','template_id':route['id']})
    assert created.status_code==201,created.text
    record=created.json();assert not record['can_decide']
    assert len(client.get(ROOT+'/tasks/tools/approvals?scope=mine').json()['items'])==1
    assert client.post(ROOT+f"/tasks/tools/approvals/{record['id']}/decision",json={'version':1,'decision':'approve'}).status_code==403
    login(client)
    assert any(r['id']==record['id'] for r in client.get(ROOT+'/tasks/tools/approvals').json()['items'])
    if decision!='approve':
        assert client.post(ROOT+f"/tasks/tools/approvals/{record['id']}/decision",json={'version':1,'decision':decision}).status_code==422
    response=client.post(ROOT+f"/tasks/tools/approvals/{record['id']}/decision",json={'version':1,'decision':decision,'comment':'Комментарий P16'})
    assert response.status_code==200,response.text
    assert response.json()['status']==status and not response.json()['can_decide']
    assert client.post(ROOT+f"/tasks/tools/approvals/{record['id']}/decision",json={'version':1,'decision':decision,'comment':'Повтор'}).status_code==409
    with Session(app.state.engine) as db:
        notification=db.scalar(select(Notification).where(Notification.kind=='approval.result',Notification.object_ref==record['id'],Notification.role=='designer'))
        assert notification is not None
        assert not db.scalars(select(Notification).where(Notification.kind=='approval.waiting',Notification.object_ref.startswith(record['id']),Notification.resolved_at.is_(None))).all()


def test_schedule_workday_time_travel_pause_and_holiday_deadline(client,monkeypatch):
    login(client)
    calendar=client.get(ROOT+'/settings/calendar').json();calendar.pop('can_edit')
    calendar.update(timezone='Europe/Moscow',start_minute=540,end_minute=1020,overrides=[{'date':'2030-01-07','working':False,'reason':'Праздник'}])
    assert client.put(ROOT+'/settings/calendar',json=calendar).status_code==200
    monkeypatch.setattr(recurring_v2,'today',lambda:datetime(2030,1,4).date())
    created=client.post(ROOT+'/tasks/tools/schedules',json={'title':'Рабочий повтор P16','role':'designer','every':'workday','due_days':1,'steps':['Проверить']})
    assert created.status_code==201,created.text
    identity=created.json()['id']
    instant=datetime(2030,1,4,7,tzinfo=timezone.utc)
    assert recurring_v2.tick(app.state.engine,instant)['created']==1
    with Session(app.state.engine) as db:
        row=db.scalar(select(Task).where(Task.source=='recurring'))
        assert row.due_at.replace(tzinfo=timezone.utc)==datetime(2030,1,8,14,tzinfo=timezone.utc)
        assert row.checklist[0]['label']=='Проверить'
        schedule=db.get(WorkspaceTaskSchedule,identity)
        assert schedule.next_on.isoformat()=='2030-01-08'
    assert recurring_v2.tick(app.state.engine,instant)['created']==0
    assert recurring_v2.tick(app.state.engine,instant+timedelta(days=4))['skipped']==1
    item=client.get(ROOT+'/tasks/tools/schedules').json()['items'][0]
    response=client.put(ROOT+'/tasks/tools/schedules/'+identity,json={**{k:item[k] for k in ('title','role','priority','every','weekday','monthday','due_days','steps','version')},'active':False})
    assert response.status_code==200,response.text
    assert client.get(ROOT+'/tasks/tools/schedules').json()['items'][0]['next_on'] is None
    assert recurring_v2.tick(app.state.engine,instant+timedelta(days=8))['created']==0
    preview=client.post(ROOT+'/settings/calendar/preview',json={'start_at':'2030-01-07T06:00:00Z','work_minutes':60}).json()
    assert preview['due_at']=='2030-01-08T07:00:00Z'
    assert client.put(ROOT+'/settings/calendar',json=calendar).status_code==409


def test_export_all_pages_current_filters_dates_and_formula_injection(client):
    login(client)
    with Session(app.state.engine) as db:
        for i in range(205):db.add(Task(tenant_id='demo',title=f'=P16 {i}',role='designer',source='manual',due_at=now(),status='open'))
        db.add(Task(tenant_id='foreign',title='=P16 foreign',role='designer',source='manual',due_at=now()))
        db.commit()
    response=client.post(ROOT+'/tasks/tools/export?role=designer&q=P16&source=manual&status=open')
    assert response.status_code==200,response.text
    wb=golden(response, app.state.engine, 'platform.tasks.exported')
    assert wb.sheetnames==['Задачи','Условия выгрузки']
    rows=list(wb['Задачи'].values)
    assert len(rows)==206
    assert all(row[0].startswith("=P16") for row in rows[1:])
    assert isinstance(rows[1][6],datetime)
    assert dict(list(wb['Условия выгрузки'].values)[1:])['Роль']=='Дизайнер'
    assert client.post(ROOT+'/tasks/tools/export?due_from=2030-01-10&due_until=2030-01-01').status_code==422


def test_migration_roundtrip_on_isolated_database(client):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect
    config=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'))
    with app.state.engine.begin() as connection:
        config.attributes['connection']=connection
        command.downgrade(config,'d6b2a8f4c0e1')
        assert 'workspace_task_templates' not in inspect(connection).get_table_names()
        assert 'assignee_id' not in {c['name'] for c in inspect(connection).get_columns('workspace_signal_rules')}
        command.upgrade(config,'head')
        assert 'workspace_task_templates' in inspect(connection).get_table_names()
        assert 'assignee_id' in {c['name'] for c in inspect(connection).get_columns('workspace_signal_rules')}


def test_task_export_row_cap_is_422_without_success_audit(client, monkeypatch):
    from apps.api.services import xlsx_export
    login(client)
    with Session(app.state.engine) as db:
        for i in range(4):
            db.add(Task(tenant_id='demo', title=f'F5 cap {i}', role='designer', source='manual', due_at=now(), status='open'))
        db.commit()
    monkeypatch.setattr(xlsx_export, 'MAX_ROWS', 2)
    response = client.post(ROOT+'/tasks/tools/export?role=designer&q=F5 cap')
    assert response.status_code == 422 and 'Сократите период' in response.json()['detail']
    with Session(app.state.engine) as db:
        assert db.scalar(select(Audit).where(Audit.action == 'platform.tasks.exported')) is None
