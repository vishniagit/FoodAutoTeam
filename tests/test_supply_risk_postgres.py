"""Real PostgreSQL risk snapshot, writer lock and reschedule atomicity."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from apps.api.domains import supply, supply_risk
from apps.api.models import SKU, Audit
from apps.api.security import actor
from apps.api.services import supply_risk_runtime as runtime
from apps.api.supply_risk_models import SupplyRiskEvidence
from apps.api.workspace_models import PurchaseOrder, SalesDay, Supplier
from test_postgres import postgres  # noqa: F401


def test_postgres_risk_exact_snapshot_blocks_source_writer_and_reschedule_records(postgres, monkeypatch):
    today = date(2026, 3, 1)
    monkeypatch.setattr(runtime, 'now', lambda: datetime(2026, 3, 1, tzinfo=timezone.utc))
    monkeypatch.setattr(supply, 'today', lambda: today)
    user = {'id': 'local:risk', 'tenant_id': 'one', 'roles': ['logistician'], 'demo': False}
    with Session(postgres) as db:
        db.add(SKU(id='risk-sku', tenant_id='one', code='RISK-PG', name='Risk product', category='food', stock=2, price=Decimal('123456.78'), cost=Decimal('98765.43')))
        db.add(Supplier(id='risk-supplier', tenant_id='one', name='Registered supplier', country='RU', language='ru', lead_days=2, moq=1, pack_size=1))
        db.flush()
        db.add(PurchaseOrder(id='risk-order', tenant_id='one', sku_id='risk-sku', supplier_id='risk-supplier', quantity=10,
                             unit_cost=Decimal('24680.12'), expected_on=today+timedelta(days=2), status='approved'))
        for offset in range(1, 57):
            db.add(SalesDay(tenant_id='one', sku_id='risk-sku', channel='WB', account='manual', day=today-timedelta(days=offset), units=1, stock=1, revenue=Decimal('314159.26')))
        db.commit()
    with Session(postgres) as db:
        preview = runtime.calculate(db, user, 'risk-order', today+timedelta(days=5), horizon_days=10, version=1)
        assert Decimal(preview['result']['baseline']['total_unmet_units']) == 0
        assert Decimal(preview['result']['additional_unmet_units']) == Decimal(3)
        encoded = json.dumps(preview)
        assert all(value not in encoded for value in ('123456.78', '98765.43', '24680.12', '314159.26'))
    body = supply_risk.RecordInput(version=1, expected_on=today+timedelta(days=5), horizon_days=10,
                                  preview_hash=preview['preview_hash'], business_date=today)
    def blocked_writer():
        try:
            with postgres.begin() as connection:
                connection.execute(text("SET LOCAL lock_timeout='1s'"))
                connection.execute(text("UPDATE skus SET stock=3 WHERE id='risk-sku' AND tenant_id='one'"))
        except DatabaseError as error:
            return getattr(error.orig, 'sqlstate', None)
        return 'unexpected_success'
    with Session(postgres) as db:
        row, unchanged = runtime.record(db, user, 'risk-order', body)
        assert not unchanged
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(blocked_writer).result(timeout=5) == '55P03'
        db.commit()
        evidence_id = row.id
    app = FastAPI()
    app.state.engine = postgres
    app.include_router(supply.router)
    app.include_router(supply_risk.router)
    app.dependency_overrides[actor] = lambda: user
    with TestClient(app) as client:
        duplicate = client.post('/supply-risk/risk-order/record', json=body.model_dump(mode='json'))
        assert duplicate.status_code == 201, duplicate.text
        assert duplicate.json()['unchanged'] and duplicate.json()['id'] == evidence_id
        with Session(postgres) as db:
            assert len(list(db.scalars(select(SupplyRiskEvidence)))) == 1
            assert len(list(db.scalars(select(Audit).where(Audit.action == 'supply_risk.recorded')))) == 1
        changed = client.patch('/purchase-orders/risk-order', json={'version': 1, 'action': 'reschedule',
                             'expected_on': (today+timedelta(days=6)).isoformat(), 'note': 'Registered delay'})
        assert changed.status_code == 200, changed.text
        assert changed.json()['version'] == 2
        assert changed.json()['supply_risk']['id'] != evidence_id
        assert client.get('/supply-risk/evidence/'+evidence_id).json()['current_sources'] is False
        with Session(postgres) as db:
            order = db.get(PurchaseOrder, 'risk-order')
            assert order.expected_on == today+timedelta(days=6) and order.version == 2
            assert db.get(SKU, 'risk-sku').stock == 2
            assert len(list(db.scalars(select(SupplyRiskEvidence)))) == 2
