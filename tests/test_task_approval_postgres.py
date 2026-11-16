"""Opt-in row-lock and migration checks, exclusively on a disposable T1 cluster."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from apps.api.main import app  # register full metadata
from apps.api.models import Task, TaskApproval
from apps.api.workspace_models import Employee
from apps.api.domains.platform_v3.tasks_approval_schemas import TaskApprovalStart, TaskApprovalDecision
from apps.api.services import task_approvals


@pytest.fixture
def database():
    url = os.getenv('TEST_T1_DATABASE_URL')
    if not url: pytest.skip('TEST_T1_DATABASE_URL must name the disposable T1 cluster')
    engine = create_engine(url)
    with engine.connect() as conn:
        assert conn.scalar(text('SHOW data_directory')) == '/tmp/codex-T1-postgres/data'
        assert conn.scalar(text('SELECT current_database()')) == 'codex_t1'
    yield engine
    engine.dispose()


def test_postgres_roundtrip_check_and_racing_decisions(database):
    config = Config('alembic.ini')
    with database.connect() as conn:
        config.attributes['connection'] = conn
        command.upgrade(config, 'w5b0merge0002'); conn.commit()
        command.upgrade(config, 'head'); conn.commit()
        command.check(config); conn.commit()
        command.downgrade(config, 'w5b0merge0002'); conn.commit()
        command.upgrade(config, 'head'); conn.commit()
        command.check(config); conn.commit()
    user = {'id':'pg-head', 'tenant_id':'t1-pg', 'roles':['head'], 'demo':False}
    with Session(database) as db:
        db.add(Employee(id='pg-person',tenant_id='t1-pg',subject='pg-head',name='Проверка',roles=['head']))
        db.add(Task(id='pg-task',tenant_id='t1-pg',title='Конкурентное решение',role='head',source='manual'))
        db.commit()
        result = task_approvals.start(db,user,'pg-task',TaskApprovalStart(expected_version=1,request_key=uuid4(),steps=[{'order':1,'approver_role':'head','label':'Проверка'}]))
        db.commit()
        step = result['approvals'][0]
    barrier = Barrier(2)
    def decide(index):
        with Session(database) as db:
            barrier.wait(timeout=10)
            try:
                task_approvals.decide(db,user,'pg-task',step['id'],TaskApprovalDecision(expected_version=1,request_key=uuid4(),decision='approved'))
                db.commit(); return 200
            except HTTPException as error:
                db.rollback(); return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(decide, [0,1])) == [200,409]
    with Session(database) as db:
        assert db.get(Task, 'pg-task').approval_state == 'approved'
        assert db.scalar(select(TaskApproval).where(TaskApproval.task_id == 'pg-task')).version == 2
