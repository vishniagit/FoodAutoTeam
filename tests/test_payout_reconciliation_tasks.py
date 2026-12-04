from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
"""Focused task-hook atomicity proof; writer integration has separate tests."""
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import Session
from apps.api.models import Base,Task
from apps.api.calendar_models import BusinessCalendar
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.services import payout_reconciliation_tasks as service


@pytest.fixture
def engine():
    result=create_engine('sqlite://')
    Base.metadata.create_all(result,tables=[Task.__table__, TaskDependency.__table__, TaskMention.__table__, TaskTelegramDelivery.__table__,BusinessCalendar.__table__,TaskTransitionFact.__table__])
    yield result
    result.dispose()


def actor(tenant='one'):return {'id':'financial-subject','tenant_id':tenant,'roles':['finance'],'demo':True}


def test_future_exception_task_and_created_fact_are_atomic_and_replay_even_closed(engine):
    identity=str(uuid4())
    with Session(engine) as db:
        task=service.prepare_exception_task(db,actor(),identity,'exception');db.commit();task_id=task.id
        fact=db.scalar(select(TaskTransitionFact));assert fact.kind=='created' and fact.task_role=='finance'
        assert fact.actor_hash and fact.duration_us is None
        assert task.title == 'Проверить выплату площадки, по которой внесли расхождение'
        assert service.prepare_exception_task(db,actor(),identity,'exception').id==task_id
        assert service.prepare_exception_task(db,actor(),identity,'allocate') is None
        task.status='done';db.commit()
        assert service.prepare_exception_task(db,actor(),identity,'exception').id==task_id
        assert db.scalar(select(func.count()).select_from(Task))==1
        service.prepare_exception_task(db,actor('foreign'),identity,'exception');db.commit()
        assert db.scalar(select(func.count()).select_from(Task))==2


def test_future_hook_rollback_removes_task_and_transition_fact(engine,monkeypatch):
    with Session(engine) as db:
        service.prepare_exception_task(db,actor(),str(uuid4()),'exception');db.rollback()
        assert db.scalar(select(Task.id)) is None and db.scalar(select(TaskTransitionFact.id)) is None
        original=service.record_created
        def fail(*args,**kwargs):original(*args,**kwargs);raise RuntimeError('Downstream failure')
        monkeypatch.setattr(service,'record_created',fail)
        with pytest.raises(RuntimeError):service.prepare_exception_task(db,actor(),str(uuid4()),'exception')
        db.rollback()
        assert db.scalar(select(Task.id)) is None and db.scalar(select(TaskTransitionFact.id)) is None


def test_future_hook_rights_and_reference_fail_before_task_writes(engine):
    with Session(engine) as db:
        with pytest.raises(HTTPException) as forbidden:service.prepare_exception_task(db,{**actor(),'roles':['viewer']},str(uuid4()),'exception')
        assert forbidden.value.status_code==403
        with pytest.raises(HTTPException) as invalid:service.prepare_exception_task(db,actor(),'not-a-fact','exception')
        assert invalid.value.status_code==422 and db.scalar(select(Task.id)) is None
