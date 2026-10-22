"""Native migration/locking checks in an owned PostgreSQL test schema."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import text, select
from sqlalchemy.orm import Session
from test_postgres import postgres
from apps.api.models import SKU
from apps.api.calculation_models import ProductCostVersion
from apps.api.calculation_schemas import CalculationCostInput
from apps.api.services.calculation_center import save_cost


def test_postgres_cost_locking_money_and_immutable_evidence(postgres):
    user = {'id': 'test', 'roles': ['head'], 'tenant_id': 'one'}
    with Session(postgres) as db:
        sku = SKU(tenant_id='one', code='C-1', name='Товар', category='Тест', stock=0, cost=Decimal(0), price=Decimal(0), channels=[], status='active')
        db.add(sku); db.commit(); identity = sku.id
    def write(_):
        body = CalculationCostInput.model_validate({'expected_version': 0, 'effective_on': '2026-01-01', 'state': 'confirmed', 'unit': 'набор',
            'source_ref': 'Счёт 118', 'request_key': str(uuid4()), 'lines': [{'label': 'Плёнка', 'kind': 'packaging', 'quantity': '0.008', 'unit_price': '4990', 'unit': 'рулон', 'source_ref': 'Норма на этикетку'}]})
        with Session(postgres) as db:
            try:
                result = save_cost(db, user, identity, body); db.commit(); return result['unit_cost']
            except HTTPException as exc:
                db.rollback(); return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool: results = list(pool.map(write, range(2)))
    assert sorted(map(str, results)) == ['39.920000', '409']
    with Session(postgres) as db: assert len(db.scalars(select(ProductCostVersion)).all()) == 1
    with pytest.raises(Exception, match='append-only'):
        with postgres.begin() as connection: connection.execute(text('DELETE FROM product_cost_versions'))
