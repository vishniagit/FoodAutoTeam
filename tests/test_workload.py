from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Task
from apps.api.workspace_models import Employee
from apps.api.security import actor, ROLES
from test_api import client, login

AT = datetime(2030, 1, 15, 12, tzinfo=timezone.utc)


def prepare(client, monkeypatch, tasks, employees=()):
    monkeypatch.setattr('apps.api.domains.workload.now', lambda: AT)
    with Session(app.state.engine) as db:
        db.execute(delete(Task))
        for values in employees:
            db.add(Employee(**{'tenant_id':'demo', 'name':'Тестовый исполнитель', 'roles':['buyer'], 'active':True, **values}))
        for values in tasks:
            row = dict(tenant_id='demo', title='Проверочная задача', role='buyer', status='open', source='manual',
                       due_at=AT-timedelta(hours=1), created_at=AT-timedelta(days=2), updated_at=AT-timedelta(days=1))
            row.update(values)
            db.add(Task(**row))
        db.commit()


def test_workload_boundaries_closed_window_and_calendar_proxy(client, monkeypatch):
    login(client)
    prepare(client, monkeypatch, [
        {'id':'old-active','created_at':AT-timedelta(days=200)},
        {'id':'at-deadline','due_at':AT,'status':'in_progress'},
        {'id':'future-deadline','due_at':AT+timedelta(hours=1),'status':'waiting'},
        {'id':'waiting-late','status':'waiting','due_at':AT-timedelta(hours=5)},
        {'id':'done-boundary','status':'done','created_at':AT-timedelta(days=10),'updated_at':AT-timedelta(days=7)},
        {'id':'done-outside','status':'done','updated_at':AT-timedelta(days=7,seconds=1)},
        {'id':'done-latest','status':'done','created_at':AT-timedelta(hours=12),'updated_at':AT},
        {'id':'done-future','status':'done','updated_at':AT+timedelta(seconds=1)},
        {'id':'cancelled','status':'cancelled'},
    ])
    response=client.get('/workload?days=7')
    assert response.status_code==200,response.text
    report=response.json();summary=report['summary']
    assert response.headers['cache-control']=='no-store'
    assert {key:value for key,value in summary.items() if key!='effort'}==dict(active=4,open=1,in_progress=1,waiting=2,overdue=2,
                         done_in_period=2,cancelled_in_period=1,observed_close_hours=42)
    assert summary['effort']==dict(planned_minutes='0.00', tasks_with_norm=0,
        tasks_without_norm=4, basis='current_configured_norms', scope='active_visible_tasks', saved_labour_hours=None)
    assert [t['id'] for t in report['overdue_tasks']]==['waiting-late','old-active']
    assert report['as_of']=='2030-01-15T12:00:00+00:00'
    assert report['limitations']['work_calendar'] is False
    assert report['limitations']['saved_labour_hours'] is None
    assert client.get('/workload?days=30').json()['summary']['done_in_period']==3
    assert client.get('/workload?days=90').json()['summary']['done_in_period']==3


@pytest.mark.parametrize('role',ROLES)
def test_workload_matches_task_visibility_for_every_role(client, monkeypatch, role):
    prepare(client, monkeypatch, [{'id':name,'role':name,'title':'Задача '+name} for name in ROLES])
    login(client,role)
    visible=client.get('/tasks').json()
    report=client.get('/workload').json()
    assert report['summary']['active']==len(visible)
    assert {t['id'] for t in report['overdue_tasks']}=={t['id'] for t in visible}
    assert {r['role'] for r in report['by_role']}=={t['role'] for t in visible}
    if role not in {'head','admin','viewer'}:
        assert report['summary']['active']==1
        assert report['scope']=='own_roles'
    else:
        assert report['scope']=='all_visible_tenant_tasks'


def test_workload_tenant_person_and_private_identity_isolation(client, monkeypatch):
    login(client,'buyer')
    prepare(client,monkeypatch,[
        {'id':'owned','assignee_id':'local','source':'stock_low'},
        {'id':'queue','assignee_id':None},
        {'id':'invalid-reference','assignee_id':'foreign'},
        {'id':'foreign-task','tenant_id':'other','assignee_id':'foreign','title':'Секрет другой организации'},
        {'id':'foreign-role','role':'finance','title':'Конфиденциальная финансовая задача'},
    ],employees=[{'id':'local','subject':'PRIVATE-SSO-SUBJECT','active':False}])
    with Session(app.state.engine) as db:
        db.add(Employee(id='foreign',tenant_id='other',name='FOREIGN-SECRET',roles=['buyer'],subject='FOREIGN-SSO',active=True))
        db.commit()
    response=client.get('/workload');report=response.json()
    assert report['summary']['active']==3
    assert 'PRIVATE-SSO-SUBJECT' not in response.text and 'FOREIGN' not in response.text
    assert 'Конфиденциальная' not in response.text
    assert report['by_person'][0]['employee_id']=='local'
    assert report['by_person'][0]['active_employee'] is False
    assert report['by_person'][1]['employee_id'] is None
    assert report['by_person'][1]['active']==2
    assert {r['source'] for r in report['by_type']}=={'stock_low','manual'}
    app.dependency_overrides[actor]=lambda:{'id':'other-user','tenant_id':'other','roles':['buyer'],'demo':False}
    other=client.get('/workload').json()
    assert other['summary']['active']==1
    assert [t['id'] for t in other['overdue_tasks']]==['foreign-task']


def test_workload_empty_invalid_period_anonymous_and_both_permissions(client,monkeypatch):
    assert client.get('/workload').status_code==401
    login(client)
    prepare(client,monkeypatch,[])
    report=client.get('/workload').json()
    assert report['summary']['active']==0
    assert report['summary']['observed_close_hours'] is None
    assert report['by_person']==report['by_role']==report['by_type']==report['overdue_tasks']==[]
    for days in ('0','1','8','365','bad'):
        assert client.get('/workload?days='+days).status_code==422
    from apps.api.security import PERMISSIONS
    monkeypatch.setitem(PERMISSIONS,'head',PERMISSIONS['head']-{'team.read'})
    assert client.get('/workload').status_code==403


@pytest.mark.parametrize('days',[7,30,90])
def test_workload_explicit_query_string_period_is_coerced_to_number(client,monkeypatch,days):
    login(client)
    prepare(client,monkeypatch,[])
    response=client.get('/workload?days='+str(days))
    assert response.status_code==200,response.text
    assert response.json()['days']==days
    assert datetime.fromisoformat(response.json()['period_start'])==AT-timedelta(days=days)
