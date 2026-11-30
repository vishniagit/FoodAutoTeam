"""Offer packs must be confirmed before inventory or recommendations claim product units."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from test_api import client, login
from test_stock_signals_v2 import seed
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceAccount as Account
from apps.api.services.marketplace_reports import today as today
from apps.api.services import money_v2, turnover_v2, workspace_signals


def unset(db, sku, factor=None):
    for offer in db.scalars(select(Offer).where(Offer.sku_id == sku)):
        offer.unit_factor = factor
        offer.confirmed_by = None


def mixed(db, sku, *, separate_account=False):
    first = db.scalar(select(Offer).join(Account, Account.id == Offer.account_id).where(Offer.sku_id == sku, Account.provider == 'ozon'))
    account_id = first.account_id
    if separate_account:
        account = Account(tenant_id='demo', provider='ozon', account_key='second', label='Другой кабинет', secret_ref='test')
        db.add(account); db.flush(); account_id = account.id
    first.unit_factor = 1; first.confirmed_by = 'local:owner'
    for fact in db.scalars(select(Fact).where(Fact.account_id == first.account_id, Fact.kind == 'sales')):
        fact.amount = Decimal(100)
    second = Offer(tenant_id='demo', account_id=account_id, external_sku='second-pack', sku_id=sku,
                   unit_factor=2, confirmed_by='local:owner', name='Набор из двух')
    db.add(second); db.flush()
    for kind, category, amount, quantity in [('stocks', 'available_stock_count', None, 1), ('sales', 'sale', Decimal(200), 1)]:
        db.add(Fact(tenant_id='demo', account_id=account_id, external_sku=second.external_sku, kind=kind,
                    category=category, amount=amount, quantity=quantity, day=today()-timedelta(days=1) if kind == 'sales' else today(),
                    source_id=str(uuid4()), warehouse='W2', raw={'cluster_name': 'Москва'}, payload_hash='0'*64, job_id='synthetic'))
    db.commit()
    return second.id


def test_return_converts_the_returned_pack_before_net_average(client):
    sku = seed([('W1', 'Москва', 'POPULAR', 1)], [('ozon', 1, 1, {})])
    with Session(app.state.engine) as db:
        second_id = mixed(db, sku)
        second = db.get(Offer, second_id)
        db.add(Fact(tenant_id='demo', account_id=second.account_id, external_sku=second.external_sku,
                    kind='sales', category='return', amount=Decimal(200), quantity=1, day=today()-timedelta(days=1),
                    source_id='returned-pack', warehouse='', raw={}, payload_hash='0'*64, job_id='synthetic'))
        db.commit()
        price = turnover_v2.prices(db, {'tenant_id': 'demo'})
        assert price[sku, 'ozon'] == Decimal(100)  # (100+200-200)/(1+2-2)


def test_unknown_conversion_does_not_raise_or_resolve_stockout_and_sales_drop_signals(client):
    sku = seed([('W1', 'Москва', 'WAS_DEFICIT', 0)], [('ozon', d, 4, {}) for d in range(8, 29)])
    with Session(app.state.engine) as db:
        unset(db, sku); db.commit()
        for code, config in [('S2', {'min_sold': 1}), ('S3', {'drop_percent': 30, 'min_units': 1})]:
            active, known = workspace_signals.candidates(db, SimpleNamespace(tenant_id='demo', code=code, config=config), now())
            assert not active and sku not in known and not any(str(k).startswith(sku+':') for k in known)
