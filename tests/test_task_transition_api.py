"""Real task HTTP writers preserve their ACL/CAS and atomic factual journal."""
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import func,select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit,Task,now
from apps.api.task_transition_models import TaskTransitionFact as Fact
from apps.api.services import task_transitions as service
from test_api import client,login


def create(client,title='Observed manual task'):
    response=client.post('/tasks',json={'title':title,'role':'buyer'})
    assert response.status_code==201,response.text
    return response.json()


def facts(client,identity):
    response=client.get('/task-transitions',params={'task_id':identity,'limit':25})
    assert response.status_code==200,response.text
    return response.json()['items']


def test_real_manual_creation_and_approval_are_observed_without_weakening_rights(client):
    login(client);task=create(client)
    first=facts(client,task['id'])
    assert len(first)==1 and first[0]['kind']=='created'
    assert first[0]['old_version']==0 and first[0]['new_version']==1
    assert first[0]['task_role']=='buyer' and first[0]['task_type_code'] is None
    assert first[0]['mode']=='manual' and first[0]['duration_seconds'] is None
    login(client,'buyer')
    assert client.patch('/tasks/'+task['id'],json={'version':1,'status':'in_progress'}).status_code==200
    assert client.patch('/tasks/'+task['id'],json={'version':2,'status':'waiting'}).status_code==200
    assert client.patch('/tasks/'+task['id'],json={'version':3,'status':'done'}).status_code==403
    assert len(facts(client,task['id']))==3
    login(client)
    assert client.patch('/tasks/'+task['id'],json={'version':3,'status':'done'}).status_code==200
    rows=facts(client,task['id']);closed=rows[0]
    assert len(rows)==4 and closed['to_status']=='done'
    assert closed['interval_basis']=='observed_creation'
    assert Decimal(closed['duration_seconds'])>=0
    assert closed['first_ever_closure_known'] is False
    summary=client.get('/task-transitions/summary',params={'task_id':task['id']}).json()
    assert summary['observed_status_events']==3 and summary['observed_done_events']==1
    assert summary['done_duration']['known_events']==1
    assert summary['saved_hours'] is None and not summary['company_accepted']


def test_stale_manual_cas_does_not_append_second_fact_or_audit(client):
    login(client);task=create(client)
    assert client.patch('/tasks/'+task['id'],json={'version':1,'status':'in_progress'}).status_code==200
    assert client.patch('/tasks/'+task['id'],json={'version':1,'status':'cancelled'}).status_code==409
    assert len(facts(client,task['id']))==2
    with Session(app.state.engine) as db:
        stored=db.get(Task,task['id'])
        assert stored.status=='in_progress' and stored.version==2
        assert len(db.scalars(select(Audit).where(Audit.action=='task.status_changed')).all())==1


def test_failed_fact_rolls_back_actual_status_and_version(client,monkeypatch):
    login(client);task=create(client)
    def reject(*args,**kwargs):raise HTTPException(422,'Synthetic journal rejection')
    monkeypatch.setattr(service,'append',reject)
    response=client.patch('/tasks/'+task['id'],json={'version':1,'status':'in_progress'})
    assert response.status_code==422
    with Session(app.state.engine) as db:
        stored=db.get(Task,task['id'])
        assert stored.status=='open' and stored.version==1
        assert db.scalar(select(func.count()).select_from(Fact).where(Fact.task_id==task['id']))==1
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action=='task.status_changed'))==0


def test_failed_creation_fact_does_not_leave_task_or_audit(client,monkeypatch):
    login(client)
    def reject(*args,**kwargs):raise HTTPException(422,'Synthetic journal rejection')
    monkeypatch.setattr(service,'append',reject)
    response=client.post('/tasks',json={'title':'Failed factual insert','role':'buyer'})
    assert response.status_code==422
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Task).where(Task.title=='Failed factual insert'))==0
        assert db.scalar(select(func.count()).select_from(Fact))==0
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action=='task.created'))==0


def test_seed_has_no_inferred_facts_and_foreign_facts_remain_hidden(client):
    login(client)
    assert client.get('/task-transitions').json()['items']==[]
    with Session(app.state.engine) as db:
        foreign=Task(tenant_id='foreign',title='Foreign observed task',role='buyer',due_at=now())
        db.add(foreign)
        fact=service.record_created(db,foreign,mode='manual',source_kind='task.synthetic_test')
        identity=fact.id;task_id=foreign.id;db.commit()
    assert client.get('/task-transitions/'+identity).status_code==404
    assert client.get('/task-transitions/tasks/'+task_id).status_code==404
    assert client.get('/task-transitions').json()['items']==[]
