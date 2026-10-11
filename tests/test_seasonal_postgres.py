"""Actual PostgreSQL date/Decimal/snapshot regression; isolated migrated schema."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.domains import planning
from apps.api.domains.forecast_decisions import router as forecast_router
from apps.api.models import SKU
from apps.api.security import actor
from apps.api.workspace_models import ProductPolicy, SalesDay
from test_postgres import postgres  # noqa: F401


def test_postgres_seasonal_business_date_exact_horizon_frozen_replay(postgres, monkeypatch):
    monkeypatch.setattr(planning, 'now', lambda: datetime(2026, 12, 31, 22, tzinfo=timezone.utc))
    app = FastAPI()
    app.state.engine = postgres
    app.include_router(planning.router)
    app.include_router(forecast_router)
    identity = {'id': 'local:seasonal', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: identity
    with Session(postgres) as db:
        db.add(SKU(id='seasonal', tenant_id='one', code='PG-SEASON', name='Seasonal', category='food', stock=0, price=100, cost=Decimal('27.13')))
        db.flush()
        db.add(ProductPolicy(tenant_id='one', sku_id='seasonal', price_floor=1, price_ceiling=1000, safety_days=0, shelf_life_days=180, is_marked=False, is_vet_controlled=False))
        for offset in range(56):
            db.add(SalesDay(tenant_id='one', sku_id='seasonal', channel='WB', account='manual', day=date(2026, 12, 31)-timedelta(days=offset), units=1, stock=1, revenue=Decimal('314.15')))
        db.add(SalesDay(tenant_id='one', sku_id='seasonal', channel='WB', account='future', day=date(2027, 1, 1), units=9999, stock=1, revenue=0))
        db.commit()
    body = {'sku_id': 'seasonal', 'sku_version': 1, 'forecast_mode': 'seasonal', 'lead_days': 7, 'moq': 1, 'pack_size': 1}
    with TestClient(app) as client:
        preview = client.post('/planning/preview', json=body)
        assert preview.status_code == 200, preview.text
        result = preview.json()
        assert result['as_of'] == '2027-01-01'
        assert result['seasonal_source']['registered_labels_count'] == 1
        assert result['forecast']['procurement_basis']['demand_units'] == '7.000000'
        assert result['recommendation']['quantity'] == 7
        assert '314.15' not in preview.text
        saved = client.post('/forecast-decisions', json={**body, 'title': 'PG frozen seasonal'})
        assert saved.status_code == 201, saved.text
        row = saved.json()
        with Session(postgres) as db:
            db.get(SKU, 'seasonal').stock = 900
            db.get(SKU, 'seasonal').version += 1
            db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == 'one')).safety_days = 100
            for sale in db.scalars(select(SalesDay).where(SalesDay.tenant_id == 'one')):
                sale.units = 999
            db.commit()
        assert client.post('/planning/preview', json=body).status_code == 409
        replay = client.get(f"/forecast-decisions/{row['id']}/replay").json()
        assert replay['matches']
        assert replay['recommendation'] == row['result_snapshot']['recommendation']
