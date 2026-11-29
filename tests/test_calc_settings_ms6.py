"""MS6 transactions and calculation consumers on local fixtures."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api.main import app
from apps.api.models import Audit, Base
from apps.api.platform_models import PlatformCalcSetting, PlatformDataVersion
from apps.api.security import actor
from apps.api.services import abc_v2, ads_bid, calc_settings as calc, lost_revenue, sku_unit_calculator
from apps.api.services import marketplace_price_rules, promo_capture, scoped_forecast, seasonal_forecast
from ms1_fixture import TENANT, seed
from test_platform_api_core import populated  # noqa: F401
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from test_platform_v3_ms1 import INPUTS

ROOT = '/v3/settings/calculations'


def identity(role='head', tenant=TENANT):
    return {'id': f'ms6-{role}', 'tenant_id': tenant, 'roles': [role], 'demo': False}


@pytest.fixture
def engine():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def access(engine, monkeypatch):
    user = identity()
    monkeypatch.setattr(app.state, 'engine', engine, raising=False)
    monkeypatch.setattr(app.state, 'request_limiter', RequestLimiter(config_from_env({})), raising=False)
    monkeypatch.setattr(app.state, 'request_metrics', RequestMetrics(), raising=False)
    monkeypatch.setitem(app.dependency_overrides, actor, lambda: user)
    return TestClient(app), user


def view(response):
    assert response.status_code == 200, response.text
    data = response.json()
    return data, {p['key']: p for section in data['sections'] for p in section['parameters']}


def save(db, changes, version=0):
    return calc.update(db, identity(), version, changes)


def test_settings_acl_empty_conflict_audit_reset_and_tenant_isolation(access, engine):
    client, user = access
    user.update(identity('marketplace_manager'))
    data, params = view(client.get(ROOT))
    assert data['version'] == 0 and not data['can_write'] and data['history'] == []
    assert set(params) == calc.PARAMETERS.keys() and all(p['value'] == p['default'] and not p['changed'] for p in params.values())
    body = {'version': 0, 'changes': {'unit.usn6_pct': '8,25', 'products.lost_days': 14}}
    assert client.put(ROOT, json=body).status_code == 403
    assert client.post(ROOT + '/reset', json={'version': 0, 'keys': ['products.lost_days']}).status_code == 403

    user.update(identity())
    data, params = view(client.put(ROOT, json=body))
    assert data['can_write'] and data['version'] == 1
    assert params['unit.usn6_pct']['value'] == '8.25' and params['unit.usn6_pct']['changed']
    assert {(e['actor'], e['key'], e['before'], e['after']) for e in data['history']} == {
        ('ms6-head', 'unit.usn6_pct', '6', '8.25'), ('ms6-head', 'products.lost_days', 28, 14)}
    assert client.put(ROOT, json=body).status_code == 409
    assert client.post(ROOT + '/reset', json={'version': 0, 'keys': ['products.lost_days']}).status_code == 409
    invalid = {'version': 1, 'changes': {'unit.usn6_pct': '12', 'products.lost_days': 181}}
    assert client.put(ROOT, json=invalid).status_code == 422
    assert client.put(ROOT, json={'version': 1, 'changes': {'abc.a_pct': '96'}}).status_code == 422
    assert client.post(ROOT + '/reset', json={'version': 1, 'keys': ['unrecognized']}).status_code == 422
    assert view(client.get(ROOT))[0]['version'] == 1

    user.update(identity('admin', 'other'))
    other, other_params = view(client.get(ROOT))
    assert other['history'] == [] and other_params['products.lost_days']['value'] == 28
    assert view(client.put(ROOT, json={'version': 0, 'changes': {'products.lost_days': 4}}))[0]['version'] == 1
    user.update(identity('admin'))
    data, params = view(client.post(ROOT + '/reset', json={'version': 1, 'keys': list(body['changes'])}))
    assert data['version'] == 2 and len(data['history']) == 4
    assert not params['products.lost_days']['changed']
    data, _ = view(client.put(ROOT, json={'version': 2, 'changes': {'unit.usn6_pct': '6,00'}}))
    assert data['version'] == 2 and len(data['history']) == 4
    with Session(engine) as db:
        assert db.scalars(select(PlatformCalcSetting).where(PlatformCalcSetting.tenant_id == TENANT)).all() == []
        assert {v.domain: v.version for v in db.scalars(select(PlatformDataVersion).where(
            PlatformDataVersion.tenant_id == TENANT))} == {'calc_settings': 2, 'all': 4, 'finance': 4,
                                                          'sales': 4, 'products': 4, 'supply': 4}
        assert len(db.scalars(select(Audit).where(Audit.tenant_id == TENANT, Audit.action == calc.ACTION)).all()) == 4


@pytest.mark.parametrize('key', calc.PARAMETERS)
def test_registry_bounds_and_default_type(key):
    p = calc.PARAMETERS[key]
    assert calc.normalize(key, p.default) == p.default
    assert p.label and p.screen and p.description and p.uses
    if p.kind in ('enum', 'json', 'bool'):
        for invalid in ('', 'неизвестное значение', 42):
            with pytest.raises(HTTPException):
                calc.normalize(key, invalid)
        return
    assert calc.normalize(key, p.minimum) is not None
    assert calc.normalize(key, p.maximum) is not None
    for raw in (True, 'NaN', '1e999', str(Decimal(p.maximum) + Decimal(p.step)),
                str(Decimal(p.minimum) - Decimal(p.step)), str(Decimal(p.minimum) + Decimal(p.step) / 10)):
        with pytest.raises(HTTPException) as error:
            calc.normalize(key, raw)
        assert error.value.status_code == 422


def test_lost_revenue_window_and_sample(engine, populated):
    with Session(engine) as db:
        start, end = seed(db)
        db.commit()
        baseline = lost_revenue.default_period(db, identity())
        assert (baseline.until - baseline.since).days == 27
        original = lost_revenue.estimates(db, identity(), ['sku'], baseline, 'wb')[0]
        assert original.amount == Decimal('9632.32')
        save(db, {'products.lost_days': 14})
        override = lost_revenue.default_period(db, identity())
        assert (override.until - override.since).days == 13
        short = lost_revenue.estimates(db, identity(), ['sku'], override, 'wb')[0]
        assert (short.amount, len(short.stockouts)) != (original.amount, len(original.stockouts))
        save(db, {'products.lost_min_stock_days': 13}, version=1)
        assert lost_revenue.estimates(db, identity(), ['sku'], baseline, 'wb')[0].amount is None


@pytest.mark.parametrize('key,code,old,new', [
    ('unit.usn6_pct', 'usn6', '202.00', '178.00'),
    ('unit.usn15_pct', 'usn15', '202.30', '178.50'),
    ('unit.osno_pct', 'osno', '178.50', '154.70'),
])
def test_tax_calculation(engine, key, code, old, new):
    inputs = sku_unit_calculator.CalculatorInput(**{**INPUTS, 'tax': code})
    with Session(engine) as db:
        baseline = sku_unit_calculator.calculate(inputs, rates=sku_unit_calculator.tax_rates(db, TENANT))
        assert baseline == sku_unit_calculator.calculate(inputs)
        assert baseline.profit == Decimal(old)
        next_rate = Decimal(calc.PARAMETERS[key].default) + (4 if code == 'usn6' else 10)
        save(db, {key: str(next_rate)})
        changed = sku_unit_calculator.calculate(inputs, rates=sku_unit_calculator.tax_rates(db, TENANT))
        assert changed.profit == Decimal(new)


def test_abc_xyz_and_position_defaults(engine):
    revenues = {'a': Decimal(60), 'b': Decimal(25), 'c': Decimal(10), 'd': Decimal(5)}
    with Session(engine) as db:
        assert abc_v2.revenue_limits(db, TENANT) == abc_v2.LIMITS
        assert abc_v2.variation_limits(db, TENANT) == abc_v2.XYZ
        old = abc_v2.classify(revenues)
        assert [old[key][0] for key in revenues] == ['A', 'A', 'B', 'C']
        save(db, {'abc.a_pct': 60, 'abc.b_pct': 80, 'abc.x_pct': 20, 'abc.y_pct': 40,
                  'abc.xyz_weeks': 4, 'ads.position_min': 2, 'ads.position_max': 8})
        new = abc_v2.classify(revenues, abc_v2.revenue_limits(db, TENANT))
        assert [new[key][0] for key in revenues] == ['A', 'B', 'C', 'C']
        limits = abc_v2.variation_limits(db, TENANT)
        assert [abc_v2.xyz(Decimal(s), limits) for s in ('.23', '.45')] == ['Y', 'Z']
        assert abc_v2.weekly(db, TENANT, lost_revenue.core.now().date())[1] == 4
        assert (calc.get(db, TENANT, 'ads.position_min'), calc.get(db, TENANT, 'ads.position_max')) == (2, 8)


def test_forecast_window_is_frozen_and_legacy_replays(engine):
    from datetime import date
    at = date(2026, 11, 20)
    raw = tuple(scoped_forecast.RawObservation(at - timedelta(days=i), 'WB', 'fixture', 50 if i > 20 else 10, 5)
                for i in range(1, 61))
    scope = scoped_forecast.Scope('WB', 'fixture')
    captured = scoped_forecast.capture(raw, scope, at, 'Europe/Moscow', at - timedelta(days=60))
    with Session(engine) as db:
        default = calc.get(db, TENANT, 'supply.forecast_days')
        assert default == seasonal_forecast.TRAINING_DAYS == 56
        save(db, {'supply.forecast_days': 20})
        changed = calc.get(db, TENANT, 'supply.forecast_days')
    for mode in ('baseline', 'seasonal'):
        before = scoped_forecast.freeze(captured, mode)
        after = scoped_forecast.freeze(captured, mode, training_days=changed)
        assert Decimal(after['result']['forecast']['daily']) == 10
        assert Decimal(before['result']['forecast']['daily']) > 10
        assert scoped_forecast.replay(before)['matches'] and scoped_forecast.replay(after)['matches']


def test_product_pulse_uses_adjusted_comparison(engine, populated, monkeypatch):
    from apps.api.services import product_pulse
    import ms1_fixture

    # Leave the shared 13 November sale outside the consecutive stockout days.
    as_of = date(2026, 12, 1)
    monkeypatch.setattr(ms1_fixture, 'today', lambda: as_of)
    monkeypatch.setattr(product_pulse, 'today', lambda: as_of)
    with Session(engine) as db:
        start, _ = seed(db)
        db.commit()
        def row():
            return next(r for r in product_pulse.pulse(db, identity(), 'sku', 28)['daily']
                        if r['provider'] == 'wb' and r['day'] == start + timedelta(days=13))
        assert row()['attention']['sales'].rule == 'sales_drop'
        save(db, {'products.pulse_compare_days': 1})
        assert 'sales' not in row()['attention']


def test_new_calculator_defaults_and_benchmark_window(engine, populated):
    from apps.api.report_models import FactSKUDay
    with Session(engine) as db:
        start, _ = seed(db)
        fact = db.scalar(select(FactSKUDay).where(FactSKUDay.account_id == 'wb', FactSKUDay.grain == 'offer',
            FactSKUDay.sku_id == 'sku', FactSKUDay.day == start))
        fact.commission = 0
        fact.logistics = 0
        db.commit()
        def assumptions():
            return sku_unit_calculator.assumptions(db, identity(), 'Еда', 'wb')
        before = assumptions()
        assert (before['turnover_days'], before['buyout']) == (30, Decimal(100))
        save(db, {'unit.turnover_days': 45, 'unit.buyout_pct': '80', 'unit.facts_days': 1})
        after = assumptions()
        assert (after['turnover_days'], after['buyout']) == (45, Decimal(80))
        assert after['commission']['value'] == Decimal(15) > before['commission']['value']
        assert after['logistics']['value'] == Decimal('40.55') > before['logistics']['value']


def test_price_floor_default_and_spp_sample(engine, populated):
    from apps.api.marketplace_work_models import MarketplaceFact, MarketplaceOffer
    from apps.api.models import now
    from apps.api.services.marketplace_data_policy import business_day
    at = now()
    with Session(engine) as db:
        db.add(MarketplaceFact(tenant_id=TENANT, account_id='wb', kind='sales', category='sale',
            source_id='ms6-sale', day=business_day(at)-timedelta(days=5), external_sku='1',
            raw={'priceWithDisc': 110, 'finishedPrice': 100}, payload_hash='fixture', job_id='fixture'))
        db.commit()
        offer = db.get(MarketplaceOffer, 'offer-wb')
        assert marketplace_price_rules.observations(db, offer, 'wb', at)[0][1:] == (Decimal(110), Decimal(100))
        assert marketplace_price_rules.floor_rows(db, identity(), ['sku'])['default_margin_pct'] is None
        save(db, {'prices.spp_sales_days': 2, 'prices.floor_margin_pct': '18.50'})
        assert marketplace_price_rules.observations(db, offer, 'wb', at) == []
        assert marketplace_price_rules.floor_rows(db, identity(), ['sku'])['default_margin_pct'] == Decimal('18.5')


def test_capture_window_and_ozon_refresh(engine, populated):
    from apps.api.marketplace_work_models import MarketplaceAccount
    from apps.api.models import now
    from tests.ms4_fixture import add_promo, stream
    with Session(engine) as db:
        wb, ozon = (db.get(MarketplaceAccount, key) for key in ('wb', 'ozon'))
        add_promo(db, wb, 'future', 120, 'Будущая акция', days=16)
        fact = add_promo(db, ozon, 'current', 123, 'Текущая акция')
        wb_stream, ozon_stream = stream(db, wb), stream(db, ozon)
        start, end = promo_capture.dates(fact.raw)
        at = now()
        freshness = at - timedelta(hours=6, minutes=1)
        ozon_stream.promo_state = {'promos': {fact.source_id: {
            'starts_at': start.isoformat(), 'ends_at': end.isoformat(), 'promo_type': 'regular',
            'joined_at': freshness.isoformat(), 'candidates_at': freshness.isoformat(),
        }}}
        db.commit()
        assert promo_capture.prepare(db, wb_stream, wb, at)[0] is None
        assert promo_capture.prepare(db, ozon_stream, ozon, at)[0]['promo_id'] == '123'
        save(db, {'prices.wb_promo_days': 20, 'prices.ozon_promo_hours': 8})
        assert promo_capture.prepare(db, wb_stream, wb, at)[0]['promo_id'] == '120'
        assert promo_capture.prepare(db, ozon_stream, ozon, at) == (None, freshness + timedelta(hours=8))


def test_bidding_dead_zone_and_ad_waste_window(engine, populated):
    from apps.api.ads_search_models import MarketplaceAdCluster
    from apps.api.domains.platform_v3.autopilot_schemas import BidSettings
    from apps.api.report_schemas import ReportPeriod
    from apps.api.services import ads_search
    from apps.api.services.marketplace_reports import today
    end = today() - timedelta(days=1)
    with Session(engine) as db:
        campaign = {'tenant_id': TENANT, 'account_id': 'wb', 'campaign_id': '81', 'external_sku': '1',
                    'phrase_key': 'ms6', 'phrase': 'батончик', 'job_id': 'fixture'}
        db.add_all(MarketplaceAdCluster(**campaign, day=day, metrics={'orders': 0, 'views': 300, 'clicks': 20},
                                       spend=spend)
                   for day, spend in ((end-timedelta(days=6), 350), (end, 25)))
        db.commit()
        bid = BidSettings(strategy='cpo', target_cpo='100', min_bid=70, max_bid=130)
        def proposed():
            zone = calc.get(db, TENANT, 'ads.dead_zone_pct') / 100
            return ads_bid.proposed_rate(Decimal(100), Decimal('.12'), bid, Decimal(20), zone)
        def waste():
            window = ReportPeriod(since=end-timedelta(days=6), until=end)
            return ads_search.advertising(db, identity(), window, 'wb', 'wb', '81', '1')['clusters'][0]['attention']
        assert proposed() == 112 and waste().rule == 'ad_cluster_waste'
        save(db, {'ads.dead_zone_pct': 15, 'ads.waste_days': 3})
        assert proposed() is None and waste() is None


def test_supply_parameters_and_stockout_count(engine, populated, monkeypatch):
    from apps.api.domains.workspace_v2 import supply_period
    from apps.api.services import insight_analyses, scoped_planning, stock_v2
    from apps.api.services.sales_coverage import SalesCoverage
    monkeypatch.setattr(SalesCoverage, 'complete', lambda *args: True)
    monkeypatch.setattr(stock_v2, 'overview', lambda *args: {'products': [
        {'id': 'sku', 'provider': 'wb', 'days': 16, 'quantity_complete': True},
        {'id': 'empty', 'provider': 'wb', 'days': 7, 'quantity_complete': True},
    ]})
    with Session(engine) as db:
        window = lost_revenue.core.period('2026-11')
        def values():
            since, until = supply_period(db, identity())
            parameters = scoped_planning.registered_parameters(db, TENANT, 'sku', None, until,
                {'safety_days': None, 'shelf_life_days': 180}, {'moq': 1, 'pack_size': 1})
            return (until-since).days+1, parameters['lead_days'], parameters['safety_days'], \
                insight_analyses.forecast(db, identity(), window)['ending']
        assert values() == (30, None, None, 1)
        save(db, {'supply.velocity_days': 20, 'supply.lead_days': 5, 'supply.safety_days': 3, 'supply.stockout_days': 17})
        assert values() == (20, 5, 3, 2)


@pytest.mark.parametrize('key,value', [('insights.change_pct', '81'), ('insights.change_money', '1700'),
                                       ('insights.change_units', 51)])
def test_significance_parameters_change_the_ranking(engine, monkeypatch, key, value):
    from test_insights_v3 import PARAMS, seed as seed_insights
    from apps.api.services import causes_v2, insights_v3, price_effect_v2
    monkeypatch.setattr(price_effect_v2, 'report', lambda *a, **kw: {'items': []})
    monkeypatch.setattr(causes_v2, 'drop_causes', lambda *a, **kw: {})
    user = identity(tenant='p9')
    with Session(engine) as db:
        seed_insights(db)
        assert insights_v3.compute(db, user, **PARAMS)['top_growth'][0]['delta'] == '1600.00'
        calc.update(db, user, 0, {key: value})
        assert insights_v3.compute(db, user, **PARAMS)['top_growth'] == []


@pytest.mark.parametrize('key,value', [('insights.anomaly_z', '6'), ('insights.anomaly_base', '11')])
def test_anomaly_threshold_and_minimum_base(engine, populated, key, value):
    from datetime import date
    from apps.api.report_models import FactSKUDay, BITS
    from apps.api.services import anomalies
    end = date(2026, 7, 15)
    with Session(engine) as db:
        # Base mean 10, standard deviation 1. The last day has z = 5.
        db.add_all(FactSKUDay(tenant_id=TENANT, day=end-timedelta(days=i), provider='wb', account_id='wb',
                             sku_id='sku', offer='anomaly', grain='offer', complete_mask=BITS['units'],
                             units=15 if i == 0 else (11 if i % 2 else 9))
                   for i in range(29))
        db.commit()
        def outliers():
            return [r for r in anomalies.calculate(db, identity(), days=1, end=end)['items'] if r['kind'] == 'sales']
        assert [r['z'] for r in outliers()] == [5]
        save(db, {key: value})
        assert outliers() == []


@pytest.mark.parametrize('key,value,steps', [('insights.elasticity_steps', 3, 2), ('insights.elasticity_units', 999, 0)])
def test_elasticity_minimums(engine, populated, monkeypatch, key, value, steps):
    from datetime import date
    from apps.api.services import insight_analyses, price_effect_v2
    from apps.api.services.sales_coverage import SalesCoverage
    weeks = [[units, Decimal(price)*units, Decimal(price)*units]
             for units, price in [(100, 100)]*3 + [(80, 110)]*5 + [(104, 90)]*5]
    monkeypatch.setattr(price_effect_v2, 'weekly', lambda *a, **kw: ({('sku', 'wb'): weeks}, date(2026, 8, 1)))
    monkeypatch.setattr(price_effect_v2, 'market_weeks', lambda *a, **kw: {'wb': [Decimal(1000)]*13})
    monkeypatch.setattr(SalesCoverage, 'complete', lambda *a: True)
    with Session(engine) as db:
        window = lost_revenue.core.period('2026-08-01:2026-10-30')
        def row():
            return insight_analyses.elasticity(db, identity(), window)['items'][0]
        assert row()['steps'] == 2 and row()['elasticity'] == '-1.83'
        save(db, {key: value})
        assert row()['steps'] == steps and row()['elasticity'] is None


def test_audit_failure_rolls_back_settings_and_cache_version(engine, monkeypatch):
    original_log = calc.log

    def fail_after_log(db, user, action, detail):
        original_log(db, user, action, detail)
        raise RuntimeError('audit unavailable')

    with Session(engine) as db:
        monkeypatch.setattr(calc, 'log', fail_after_log)
        with pytest.raises(RuntimeError, match='audit unavailable'):
            save(db, {'products.lost_days': 21})
        db.rollback()
    with Session(engine) as db:
        assert calc.get(db, TENANT, 'products.lost_days') == 28
        assert db.scalars(select(PlatformDataVersion)).all() == []
        assert db.scalars(select(Audit)).all() == []
