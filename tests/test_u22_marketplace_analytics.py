"""U22: Ozon and ЯМ analytics — bottom-of-funnel from orders/sales, ad spend from finance, explicit per-marketplace reasons."""
from decimal import Decimal
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_platform_api_core import client, engine, populated, offline, user  # noqa: F401
from apps.api.main import app
from apps.api.security import actor
from apps.api.report_models import FactSKUDay


def test_ozon_and_ym_funnel_bottom_from_orders_and_sales(client, populated):
    for provider, action in (('ozon', 'Premium'), ('ym', 'Интеграции')):
        data = client.get(f'/v3/sales/funnel?provider={provider}&period=2026-10').json()
        assert data['period'] == {'since': '2026-10-01', 'until': '2026-10-31'}
        assert Decimal(data['current']['buyoutCount']['value']) == 62  # 2 units × 31 days
        assert data['current']['orderCount']['value'] is not None
        for stage in ('viewCount', 'openCount', 'cartCount'):
            assert data['current'][stage]['value'] is None
            assert action in data['current'][stage]['reason']
        assert 'заказы и выкупы' in data['reason']
        assert data['previous_period'] == {'since': '2026-09-01', 'until': '2026-09-30'}


def test_funnel_without_any_sales_says_what_to_enable(client):
    data = client.get('/v3/sales/funnel?provider=ozon&period=2026-10').json()
    assert data['current'] == {} and 'Premium' in data['reason']


def test_ozon_ads_spend_from_finance_charges(client, populated, engine):
    with Session(engine) as db:
        db.execute(update(FactSKUDay).where(FactSKUDay.provider == 'ozon', FactSKUDay.grain == 'offer').values(ads=Decimal('10.00')))
        db.commit()
    data = client.get('/v3/sales/ads?provider=ozon&period=2026-10').json()
    assert data['items'] and data['items'][0]['id'] == 'sku'
    assert Decimal(data['items'][0]['spend']['value']) == Decimal('310.00')
    assert data['items'][0]['drr']['value'] is not None
    assert data['items'][0]['views']['value'] is None and 'кампаний' in data['items'][0]['views']['reason']
    assert 'Ozon Performance' in data['reason'] and data['campaigns'] == []
    # Without money access the spend is not shown and the screen keeps its explanation.
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    hidden = client.get('/v3/sales/ads?provider=ozon&period=2026-10').json()
    assert '310' not in str(hidden['items'])


def test_geo_names_the_marketplace_and_where_stock_regions_are(client, populated):
    for provider, name in (('ozon', 'Ozon'), ('ym', 'Яндекс Маркет')):
        data = client.get(f'/v3/sales/geo?provider={provider}&period=2026-10').json()
        assert name in data['reason'] and 'Остатки на площадках' in data['reason']
