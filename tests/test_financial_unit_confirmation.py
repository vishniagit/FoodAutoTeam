"""Current financial reads require confirmed offer units; frozen month evidence does not change."""
from datetime import date
from decimal import Decimal
import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from test_api import client, login
from test_money_v2 import seed, money
from test_pnl import PATH, get, values, saved, transition
from apps.api.main import app
from apps.api.models import SKU
from apps.api.pnl_models import PnlRevision
from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplaceFact as Fact


@pytest.mark.parametrize('provider,external', [('wb', '123'), ('ozon', '456')])
def test_finance_confirmation_changes_current_cogs_not_closed_period_or_raw_facts(client, provider, external):
    start, end = date(2026, 9, 1), date(2026, 9, 30)
    raw = {'docTypeName': 'Продажа', 'sellerOperName': 'Продажа', 'quantity': 1,
           'nmId': 123, 'retailPriceWithDisc': 1000, 'forPay': 800} if provider == 'wb' else {
        'total_amount': money(800), 'posting': {'products': [{'sku': 456, 'quantity': 1,
        'commission': {'sale_amount': money(1000), 'sale_commission': money(-200)}}]}}
    sku = seed([(provider, 'finance', external, date(2026, 9, 15), 'unclassified', None, None, raw)], start, end, wb_finance=True)
    with Session(app.state.engine) as db:
        product = db.get(SKU, sku); product.cost = Decimal(100)
        offer = db.scalar(select(Offer).where(Offer.sku_id == sku, Offer.external_sku == external))
        offer.unit_factor = 2; offer.confirmed_by = 'local:unit-reviewer'
        offer_id = offer.id
        db.commit()
    login(client)
    params = {'since': str(start), 'until': str(end)}
    def current():
        response = client.get('/v2/finance/overview', params=params)
        assert response.status_code == 200, response.text
        data = response.json()
        return data, next(p for p in data['products'] if p['id'] == sku)
    _, confirmed = current()
    assert confirmed['unit_basis_known'] and Decimal(confirmed['cogs']) == 200 and Decimal(confirmed['profit']) == 600
    assert confirmed['units'] == 2 and confirmed['offer_units'] == 1 and confirmed['units_basis'] == 'internal_product_units'

    body = values(get(client))
    cogs_line = next(line for line in body['lines'] if line['code'] == 'cogs')
    cogs_line.update(mode='auto', amount=None, source_note='', verified=False)
    report = saved(client, body)
    assert Decimal(next(line for line in report['rows'] if line['code'] == 'cogs')['amount']) == 200
    closed_response = transition(client, 'close', report)
    assert closed_response.status_code == 200, closed_response.text
    closed = client.get(PATH).json()
    assert closed['status'] == 'closed'
    with Session(app.state.engine) as db:
        history = [(r.id, json.dumps(r.snapshot, ensure_ascii=False, sort_keys=True, default=str)) for r in db.scalars(select(PnlRevision))]
        facts = [(f.id, f.amount, f.quantity, f.day, f.kind, f.category, f.payload_hash, json.dumps(f.raw, sort_keys=True)) for f in db.scalars(select(Fact))]
        offer = db.get(Offer, offer_id); offer.confirmed_by = None
        db.commit()

    data, unknown = current()
    assert not unknown['unit_basis_known'] and unknown['cogs'] is None and unknown['profit'] is None
    assert unknown['units'] is None and unknown['offer_units'] == 1
    provider_row = next(p for p in data['providers'] if p['provider'] == provider)
    assert provider_row['units'] is None and provider_row['offer_units'] == 1 and not provider_row['unit_basis_known']
    assert data['total']['profit'] is None and any(g['key'] == 'packaging' for g in data['gaps'])
    frozen = client.get(PATH).json()
    assert frozen['status'] == 'closed' and frozen['rows'] == closed['rows'] and frozen['totals'] == closed['totals']
    with Session(app.state.engine) as db:
        assert history == [(r.id, json.dumps(r.snapshot, ensure_ascii=False, sort_keys=True, default=str)) for r in db.scalars(select(PnlRevision))]
        assert facts == [(f.id, f.amount, f.quantity, f.day, f.kind, f.category, f.payload_hash, json.dumps(f.raw, sort_keys=True)) for f in db.scalars(select(Fact))]
        db.get(Offer, offer_id).confirmed_by = 'local:unit-reviewer'
        db.commit()
    _, restored = current()
    assert restored['unit_basis_known'] and Decimal(restored['cogs']) == 200 and Decimal(restored['profit']) == 600
    assert client.get(PATH).json()['totals'] == closed['totals']
