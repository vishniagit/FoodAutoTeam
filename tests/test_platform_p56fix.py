"""P56fix: expense snapshots preserve the wire contract and current access."""
import json
from datetime import timedelta
from hashlib import sha256

import pytest
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.domains.platform_v3.ops_schemas import Structure
from apps.api.models import Audit, now
from apps.api.opex_models import CashPayrollGrant
from apps.api.platform_snapshot_models import PlatformReadSnapshot as Snapshot
from apps.api.services import expense_structure, pnl, platform_snapshots as service
from test_platform_ops import client, seed  # noqa: F401
from test_platform_snapshots import engine, offline, actor, read, warm  # noqa: F401


@pytest.mark.parametrize('populated', [False, True])
def test_structure_endpoint_matches_direct_bytes_empty_and_normal(client, populated, monkeypatch):
    if populated:
        seed(client)
    with Session(client.app.state.engine) as db:
        direct = expense_structure.report(db, client.app.state.user, *pnl.month_dates('2026-10'))
    cold = client.get('/v3/finance/structure?period=2026-10')
    assert cold.status_code == 200
    # The snapshot envelope adds when it was calculated; the report itself is byte-identical.
    meta = cold.json()
    assert meta['computed_at'] and meta['refreshing'] is False
    expected = JSONResponse(jsonable_encoder(Structure.model_validate(
        {**direct, 'computed_at': meta['computed_at'], 'refreshing': False}))).body
    assert cold.content == expected
    assert cold.headers['cache-control'] == 'no-store'
    with Session(client.app.state.engine) as db:
        row = db.scalar(select(Snapshot).where(Snapshot.kind == 'expense_structure'))
        # JSONB can reorder every dictionary; the response envelope survives it.
        row.payload = json.loads(json.dumps(row.payload, sort_keys=True))
        db.commit()
    monkeypatch.setattr(expense_structure, 'report', lambda *_: pytest.fail('Warm read must not calculate'))
    assert client.get('/v3/finance/structure?period=2026-10').content == expected


def test_structure_endpoint_current_rights_and_invalid_period(client):
    assert client.get('/v3/finance/structure?period=bad').status_code == 422
    for roles in [['marketplace_manager'], ['designer']]:
        client.app.state.user['roles'] = roles
        assert client.get('/v3/finance/structure?period=2026-10').status_code == 403
    client.app.state.user = None
    assert client.get('/v3/finance/structure?period=2026-10').status_code == 401


def test_structure_survives_process_loss_queues_stale_refresh_and_retains_valid_payload(engine, monkeypatch):
    user = actor(engine)
    pk = warm(engine, user, 'expense_structure')
    engine.dispose()
    original = read(engine, user, 'expense_structure')['response_json']
    with Session(engine) as db:
        db.get(Snapshot, pk).computed_at = now()-timedelta(minutes=31)
        db.add(Audit(tenant_id='one', actor=user['id'], action='pnl.saved', detail={}))
        db.commit()
    monkeypatch.setattr(service, 'compute', lambda *_: pytest.fail('Stale read must be immediate'))
    assert read(engine, user, 'expense_structure')['response_json'] == original
    with Session(engine) as db:
        assert db.get(Snapshot, pk).requested_at is not None
    monkeypatch.setattr(service, 'compute', lambda *_: (_ for _ in ()).throw(ValueError('synthetic failure')))
    with pytest.raises(ValueError):
        service.refresh(engine, pk)
    assert read(engine, user, 'expense_structure')['response_json'] == original


def test_structure_never_reuses_another_subject_tenant_or_payroll_scope(engine):
    user = actor(engine)
    public_pk = warm(engine, user, 'expense_structure')
    with Session(engine) as db:
        db.add(CashPayrollGrant(tenant_id='one', subject_hash=sha256(user['id'].encode()).hexdigest(), source_ref='P56fix'))
        db.commit()
    private_pk = warm(engine, user, 'expense_structure')
    assert json.loads(read(engine, user, 'expense_structure')['response_json'])['payroll_access']
    assert public_pk != private_pk
    with Session(engine) as db:
        keys = [service.identity(db, candidate, 'expense_structure', {'month': '2026-10'})[0]
                for candidate in [user, actor(engine, 'second'), actor(engine, 'other', 'two')]]
        assert len(set(keys)) == 3
        db.delete(db.scalar(select(CashPayrollGrant)))
        db.commit()
    assert not json.loads(read(engine, user, 'expense_structure')['response_json'])['payroll_access']
    with pytest.raises(HTTPException) as denied:
        read(engine, actor(engine, 'manager'), 'expense_structure')
    assert denied.value.status_code == 403


def test_worker_warms_expense_structure_for_exactly_last_three_months(engine, monkeypatch):
    calls = []
    monkeypatch.setattr(service, 'compute', lambda db, user, kind, params: calls.append((user['id'], kind, params)) or {})
    assert service.tick(engine)['failed'] == 0
    today = now().astimezone(service.ZoneInfo('Europe/Moscow')).date()
    previous = today.replace(day=1)-timedelta(days=1)
    third = previous.replace(day=1)-timedelta(days=1)
    expected = {str(day)[:7] for day in [today, previous, third]}
    assert {p['month'] for u, k, p in calls if u == 'local:head' and k == 'expense_structure'} == expected
    assert not any(u == 'local:manager' and k == 'expense_structure' for u, k, p in calls)
    assert service.tick(engine)['refreshed'] == 0
    with Session(engine) as db:
        assert db.scalar(select(Audit).where(Audit.action.like('platform.snapshot%'))) is None
