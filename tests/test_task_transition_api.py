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
    response=client.post('/v3/tasks',json={'title':title,'role':'buyer'})
    assert response.status_code==201,response.text
    return response.json()


def test_failed_fact_rolls_back_actual_status_and_version(client,monkeypatch):
    login(client);task=create(client)
    def reject(*args,**kwargs):raise HTTPException(422,'Synthetic journal rejection')
    monkeypatch.setattr(service,'append',reject)
    response=client.patch(f'/v3/tasks/{task['id']}',json={'version':1,'status':'in_progress'})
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
    response=client.post('/v3/tasks',json={'title':'Failed factual insert','role':'buyer'})
    assert response.status_code==422
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Task).where(Task.title=='Failed factual insert'))==0
        assert db.scalar(select(func.count()).select_from(Fact))==0
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action=='task.created'))==0
