"""Actual PostgreSQL map/family lock and immutable attestation transactions."""
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select, text, func
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from apps.api.domains import process_maps, process_uat_workspace as api
from apps.api.models import Audit
from apps.api.process_uat_models import ProcessUATPlan, ProcessUATEvidence
from apps.api.prompt_models import PromptFamily
from apps.api.security import actor
from apps.api.services import process_uat_runtime as service
from test_postgres import postgres  # noqa: F401
from test_process_uat_runtime import AT, new_map, create_plan, observation


def test_postgres_map_then_plan_then_family_locks_block_source_writers(postgres, monkeypatch):
    monkeypatch.setattr(service, 'now', lambda: AT)
    user = {'id': 'uat:subject', 'tenant_id': 'uat:one', 'roles': ['head'], 'demo': False}
    with Session(postgres) as db:
        db.add(PromptFamily(id='uat-family', tenant_id=user['tenant_id'], code='uat_family', task_code='review_tagging',
                            title='Declared fixture family', data_class='internal'))
        db.commit()
    app = FastAPI(); app.state.engine = postgres
    app.include_router(process_maps.router); app.include_router(api.router)
    app.dependency_overrides[actor] = lambda: user
    with TestClient(app) as client:
        source = new_map(client, prompt='uat-family')
        plan, _ = create_plan(client, source)
    user['roles'] = ['buyer']
    request = api.AttestInput(**observation(plan))

    def blocked(table, identity):
        try:
            with postgres.begin() as conn:
                conn.execute(text("SET LOCAL lock_timeout='500ms'"))
                conn.execute(text(f'UPDATE {table} SET version=version+1 WHERE id=:id'), {'id': identity})
        except DatabaseError as error: return getattr(error.orig, 'sqlstate', None)
        return 'unexpected_success'

    with Session(postgres) as db:
        result = service.attest(db, user, plan['id'], request)
        assert result['source_current'] is True
        with ThreadPoolExecutor(max_workers=2) as pool:
            map_writer = pool.submit(blocked, 'process_maps', source['id'])
            family_writer = pool.submit(blocked, 'prompt_families', 'uat-family')
            assert map_writer.result(timeout=5) == family_writer.result(timeout=5) == '55P03'
        db.commit()
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(ProcessUATEvidence)) == 1
        db.get(PromptFamily, 'uat-family').version = 2
        db.commit()
    with Session(postgres) as db:
        replay = service.attest(db, user, plan['id'], request)
        assert replay['unchanged'] and replay['source_current'] is False
        db.rollback()
    with Session(postgres) as db:
        with pytest.raises(HTTPException) as error:
            service.attest(db, user, plan['id'], api.AttestInput(**observation(plan, expected_sequence=1)))
        assert error.value.status_code == 409
        db.rollback()
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(ProcessUATPlan)) == 1
        assert db.scalar(select(func.count()).select_from(ProcessUATEvidence)) == 1
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'process_uat.attested')) == 1
