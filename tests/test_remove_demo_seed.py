"""The offline demo-seed removal deletes the synthetic records only."""
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU
from apps.api.demo_workspace import seed_workspace
from apps.api.demo_design import seed_creative_workspace
from scripts.remove_demo_seed import remove
from test_api import client


def test_removes_every_seed_record_and_keeps_real_products(client):
    with Session(app.state.engine) as db:
        seed_workspace(db); seed_creative_workspace(db)
        # A real product that reuses a seed code under its own name stays.
        db.add(SKU(tenant_id='demo', code='ST-007', name='Настоящий товар', category='Снеки', stock=1, price=Decimal(1), cost=Decimal(1), channels=[], status='active'))
        db.query(SKU).filter(SKU.tenant_id=='demo', SKU.code=='ST-006').update({'name': 'Переименованный настоящий набор'})
        db.commit()
        counts = remove(db, 'demo'); db.commit()
        assert counts['skus'] == 5 and counts['finance_lines'] > 0 and counts['suppliers'] == 1 and counts['crm_deals'] == 1
        left = set(db.scalars(select(SKU.code).where(SKU.tenant_id == 'demo')))
        assert left == {'ST-006', 'ST-007'}
        assert all(v == 0 for v in remove(db, 'demo').values())
