"""P5 contracts against isolated SQLite fixtures, with all sockets forbidden."""
from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_platform_api_core import client, engine, populated, offline, user  # noqa: F401
from apps.api.main import app
from apps.api.security import actor
from apps.api.marketplace_work_models import MarketplaceFact as Fact
from apps.api.models import Audit

PATHS = ['overview', 'trends', 'abc', 'geo', 'funnel', 'prices', 'ads']


@pytest.mark.parametrize('endpoint', PATHS)
@pytest.mark.parametrize('role,status', [('head', 200), ('marketplace_manager', 200), ('designer', 403)])
def test_role_contract(client, populated, endpoint, role, status):
    app.dependency_overrides[actor] = lambda: user(role)
    response = client.get('/v3/sales/'+endpoint, params={'period': '2026-10'})
    assert response.status_code == status, response.text
    if role == 'marketplace_manager' and status == 200:
        for forbidden in ('100.01', '3100.31', 'unit_cost', 'secret'):
            assert forbidden not in response.text


@pytest.mark.parametrize('endpoint', PATHS)
def test_empty_and_invalid_period(client, endpoint):
    result = client.get('/v3/sales/'+endpoint, params={'period': '2026-10'})
    assert result.status_code == 200, result.text
    assert client.get('/v3/sales/'+endpoint, params={'period': 'bad'}).status_code == 422


def test_kpi_comparison_and_small_base(client, populated):
    data = client.get('/v3/sales/overview?period=2026-10&provider=wb').json()
    assert set(data['current']) == {'revenue', 'units', 'orders', 'returns', 'buyout_rate', 'average_price', 'drr'}
    assert data['current']['buyout_rate']['value'] is None
    assert 'когорт' in data['current']['buyout_rate']['reason']
    assert Decimal(data['current']['revenue']['value']) == Decimal('3100.31')
    assert data['providers'][0]['share']['value'] == '100.00'
    assert client.get('/v3/sales/overview?period=2026-10&compare=none').json()['previous'] is None
    small = client.get('/v3/sales/overview?period=2026-10-01:2026-10-01&provider=wb').json()
    assert small['providers'][0]['share']['value'] is None
    assert small['delta_pct']['revenue']['value'] is None
    assert small['delta']['revenue']['value'] is not None


def test_trends_all_slices_and_comparison(client, populated):
    data = client.get('/v3/sales/trends?period=2026-10&provider=wb&compare=none').json()
    assert not data['growing'] and not data['falling']
    assert data['weekly'] and data['monthly'] and data['categories']
    for rows in (data['weekly'], data['monthly'], data['categories']):
        assert {r['dimensions']['provider'] for r in rows} == {'wb'}
        assert sum(Decimal(r['metrics']['revenue']['value']) for r in rows) == Decimal('3100.31')


def test_signal_photos_and_eight_weeks_are_local_accruals(client, populated, engine):
    from apps.api.workspace_v2_models import WorkspaceProductDetail
    from apps.api.services import platform_sales_ui, platform_core, platform_products
    from datetime import timedelta
    with Session(engine) as db:
        from apps.api.report_models import FactSKUDay
        db.scalar(select(FactSKUDay).where(FactSKUDay.sku_id == 'sku', FactSKUDay.provider == 'wb',
                                          FactSKUDay.day == '2026-10-01')).revenue = Decimal('110.01')
        db.add(WorkspaceProductDetail(tenant_id='pa1', sku_id='sku', photo_url='/signal-photo.webp'))
        db.commit()
        window = platform_core.period('2026-10-01:2026-10-07')
        data = platform_sales_ui.trends(db, user(), window, 'wb')
        row = next(r for r in data['growing'] + data['falling'] if r['id'] == 'sku')
        assert row['photo_url'] == '/signal-photo.webp'
        assert len(row['sparkline']) == 8
        monday = window.until-timedelta(days=window.until.weekday())
        from apps.api.report_schemas import ReportPeriod
        weeks = ReportPeriod(since=monday-timedelta(days=49), until=window.until)
        expected, _ = platform_products.fact_map(db, user(), weeks, ('sku', 'week'), 'wb', metrics=['revenue'])
        for point in row['sparkline']:
            assert point['day'].weekday() == 0
            if ('sku', str(point['day'])) in expected:
                assert point['metrics']['revenue'] == expected[('sku', str(point['day']))]['revenue']
            else:
                assert point['metrics']['revenue']['value'] is None


def test_abc_profit_and_matrix(client, populated):
    data = client.get('/v3/sales/abc?period=2026-10&provider=wb').json()
    row = next(r for r in data['items'] if r['id'] == 'sku')
    assert row['abc'] == row['profit_abc'] == 'A'
    assert row['profit']['value'] is not None
    assert len(data['matrix']) == 3
    assert next(r for r in data['matrix'] if r['abc'] == 'A')['count']['value'] == '1'


def test_geo_selected_period_and_provider(client, populated):
    data = client.get('/v3/sales/geo?period=2026-10').json()
    assert data['period'] == {'since': '2026-10-01', 'until': '2026-10-31'}
    assert data['regions'] == []  # November facts cannot leak into October.
    other = client.get('/v3/sales/geo?period=2026-11&provider=ozon').json()
    assert other['regions'] == [] and not other['complete'] and other['reason']
    assert other['warehouse_reason']


def test_funnel_snapshot_period_missing_stage_and_compare(client, populated, engine):
    with Session(engine) as db:
        fact = db.scalar(select(Fact).where(Fact.kind == 'funnel'))
        fact.raw = {'selected': {'period': {'start': '2026-11-07', 'end': '2026-11-13'}, 'openCount': 200, 'cartCount': 30, 'orderCount': 10},
                    'past': {'period': {'start': '2026-10-31', 'end': '2026-11-06'}, 'openCount': 100, 'cartCount': 20, 'orderCount': 5}}
        db.commit()
    missing = client.get('/v3/sales/funnel?period=2026-10').json()
    assert missing['current'] == {} and missing['reason']
    assert missing['period']['since'] == '2026-11-07'
    matching = client.get('/v3/sales/funnel?period=2026-11-07:2026-11-13').json()
    assert matching['current']['openCount']['value'] == '200'
    assert matching['current']['buyoutCount']['value'] is None
    assert matching['current']['viewCount']['value'] is None
    assert matching['previous']['openCount']['value'] == '100'
    none = client.get('/v3/sales/funnel?period=2026-11-07:2026-11-13&compare=none').json()
    assert none['previous'] == {}


def test_price_before_native_wb_and_action_audit(client, populated, engine):
    # F3: manual price drafts need a price corridor for the SKU (110 -> 120 is within 10 %).
    from apps.api.workspace_models import ProductPolicy
    with Session(engine) as db:
        db.add(ProductPolicy(tenant_id='pa1', sku_id='sku', price_floor=50, price_ceiling=500, max_price_step_pct=10))
        db.commit()
    response = client.get('/v3/sales/prices?period=2026-10&provider=wb')
    assert response.status_code == 200, response.text
    row = response.json()['items'][0]
    context = row['action_context']
    assert context['before'] == {'price': '110', 'discount': 10}
    created = client.post('/v3/actions', json={'provider': 'wb', 'kind': 'price', 'subject': 'P5 fixture',
        'payload': {**context, 'price': '120', 'discount': 10}})
    assert created.status_code == 201, created.text
    action = created.json()['items'][0]
    assert action['preview']['validation_errors'] == []
    assert action['preview']['before']['price'] == '110'
    assert action['preview']['after']['price'] == '120'
    assert action['status'] == 'draft'
    with Session(engine) as db:
        assert db.scalar(select(Audit).where(Audit.action == 'mp_action.draft')) is not None


def test_promo_unknown_snapshot_blocks_confirmation(client, populated):
    action = client.post('/v3/actions', json={'provider': 'wb', 'kind': 'promo_join', 'subject': 'P5 fixture promo',
        'payload': {'external_sku': '1', 'promo_id': '50', 'before': {}}}).json()['items'][0]
    assert action['preview']['validation_errors']
    assert client.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1}).status_code == 422


def test_prefs_round_trip_validates_owned_filters(client):
    current = client.get('/v3/me').json()['prefs']
    current.update(sales={'period': '2026-10', 'provider': 'wb', 'compare': 'previous_year'})
    response = client.put('/v3/me/prefs', json=current)
    assert response.status_code == 200, response.text
    assert client.get('/v3/me').json()['prefs']['sales'] == current['sales']
    current['sales']['period'] = 'bad'
    assert client.put('/v3/me/prefs', json=current).status_code == 422


def test_warehouse_names_from_local_wb_sales(client, populated, engine):
    with Session(engine) as db:
        fact = db.scalar(select(Fact).where(Fact.kind == 'sales'))
        fact.raw = {**fact.raw, 'warehouseName': 'Коледино'}
        db.commit()
    result = client.get('/v3/sales/geo?period=2026-11').json()
    assert result['warehouses'][0]['name'] == 'Коледино'
    # No coverage marker: this remains incomplete rather than a fabricated 0.
    assert result['warehouses'][0]['units']['value'] is None
    assert result['warehouses'][0]['units']['known_value'] == '2'


def test_campaign_has_attributed_revenue_and_no_percentage_on_small_base(client, populated):
    data = client.get('/v3/sales/ads?period=2026-11').json()
    row = data['campaigns'][0]
    assert Decimal(row['revenue']['value']) == Decimal('300.00')
    assert row['drr']['value'] is None and row['drr']['reason']


def test_price_effect_percentages_require_sufficient_base(client, populated, monkeypatch):
    from apps.api.services import price_effect_v2
    item = dict(id='sku', code='sku', name='Товар', provider='wb', week='2026-10-12',
        price_before='100', price_after='120', units_before='5', units_change=20,
        revenue_before='500', revenue_change=10, conclusion={'title': 'Предварительно', 'text': 'Мало наблюдений'})
    monkeypatch.setattr(price_effect_v2, 'report', lambda *args, **kwargs: {'items': [item]})
    result = client.get('/v3/sales/prices?period=2026-10&provider=wb').json()['effects'][0]
    assert result['units_change']['value'] is None and result['units_change']['reason']
    assert result['revenue_change']['value'] is None and result['revenue_change']['reason']
    assert result['before']['value'] == '100'


def test_f6b_advertising_keeps_kopecks_and_reconciles_campaign_and_product_totals(client,populated,engine):
    from datetime import date
    from apps.api.marketplace_work_models import MarketplaceAccount
    with Session(engine) as db:
        account=db.scalar(select(MarketplaceAccount).where(MarketplaceAccount.provider=='wb'))
        for i,(campaign,sku,amount) in enumerate([('a','123','0.40'),('b','123','0.40'),('b','456','0.40')]):
            db.add(Fact(tenant_id='pa1',account_id=account.id,kind='ads',source_id='f6b-'+str(i),external_sku=sku,day=date(2026,12,1),category=campaign,
                amount=Decimal(amount),quantity=1,raw={'campaign_name':'Кампания '+campaign},payload_hash='fixture',job_id='fixture'))
        db.commit()
    data=client.get('/v3/sales/ads?period=2026-12').json()
    expected=Decimal('1.20')
    assert sum(Decimal(r['spend']['value']) for r in data['items'])==expected
    assert sum(Decimal(r['spend']['value']) for r in data['campaigns'])==expected
    assert Decimal(data['summary']['spend']['value'])==expected
    assert {r['name'] for r in data['campaigns']}=={'Кампания a','Кампания b'}
