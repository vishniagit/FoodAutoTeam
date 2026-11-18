"""A16 rules, end-to-end SQLite reports and no-network sheet reconciliation."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import importlib.util
from io import BytesIO
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.models import Audit, Base
from apps.api.marketplace_work_models import (MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceJob as Job,
    MarketplaceSnapshot as RawSnapshot, MarketplaceFact as Raw)
from apps.api.marketplace_analytics_models import MarketplaceAnalyticsSnapshot as Snapshot, MarketplaceStockDay as StockDay
from apps.api.report_models import FactSKUDay as Fact, BITS
from apps.api.security import actor
from apps.api.services import finance_sources_download
from apps.api.services.finance_sources_download import SourceDownloadError
from apps.api.services.insights_v3 import stock_quantities
from apps.api.services.marketplace_analytics_data import sold_days
from apps.api.services.marketplace_analytics_rules import aggregate, build_views, recovery, ozon_replenishment, trend, PARAMS
from apps.api.services.marketplace_analytics_reconciliation import compare_value, reconcile, read_book
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.services import marketplace_analytics_worker as worker

loader = importlib.util.spec_from_file_location('teamview_reference', Path('tests/fixtures/teamview/load.py'))
fixture = importlib.util.module_from_spec(loader)
loader.loader.exec_module(fixture)
DAY = date(2026, 11, 17)
AT = datetime(2026, 11, 18, 4, tzinfo=timezone.utc)
BASE = '/v3/reports/marketplace-analytics'


# Source-dependent inputs, known anomalies, and platform model differences are
# checked separately. The fixture's stored confidence uses rounded ingredients.
COMMON_INPUTS = {'name', 'barcode', 'nmID', 'offer_id', 'snapshot_date', 'stock_now',
                 'sales_7d', 'sales_14d', 'sales_30d', 'sales_90d', 'sales_prev_30d', 'price_now',
                 'price_prev', 'revenue_now', 'revenue_prev', 'revenue_30d', 'revenue_90d',
                 'units_now', 'units_prev', 'competitor_price_now', 'std_daily_sales_90d',
                 'stock_history_days', 'days_in_stock', 'sales_per_active_day',
                 'stddev_units_active_days', 'cv_active', 'manager_comment',
                 'next_eta_date', 'days_until_eta', 'demand_until_eta', 'gap_before_eta',
                 'marketing_spike', 'marketing_spike_effect', 'promo_effect', 'promo_revenue_est',
                 'promo_velocity_30d_now', 'promo_velocity_30d_prev', 'promo_days_30d_now',
                 'promo_days_30d_prev', 'base_velocity_30d_now', 'base_velocity_30d_prev'}


def verify(provider, view, actual, expected):
    def key(row):
        return (row['nmID'], row.get('barcode', '')) if provider == 'wb' else row['offer_id']

    actual = {key(r): r for r in actual}
    assert set(actual) == {key(r) for r in expected}
    counts = {}
    failures = []
    for row in expected:
        k = key(row)
        ours = actual[k]
        for field, value in row.items():
            if field in COMMON_INPUTS:
                continue
            current = ours.get(field)
            if field == 'price_gap_pct' and provider == 'ozon' and not row['competitor_price_now']:
                continue
            numeric = isinstance(value, (int, float)) and isinstance(current, (int, float))
            # Ozon stores averages and intermediate columns at 2 dp. Source
            # cells that only give rounded spad/std can move downstream by 0.01.
            tolerance = .01000001 if provider == 'ozon' and field in ('cv_active_days', 'lost_sales', 'adjusted_demand',
                    'sales_per_active_day', 'price_effect', 'volume_effect', 'promo_share_30d_now', 'promo_share_30d_prev') else 1e-7
            match = abs(current-value) <= tolerance if numeric else compare_value(field, current, value)[0]
            counts.setdefault(field, [0, 0])
            counts[field][0] += match
            counts[field][1] += 1
            if not match:
                failures.append((field, k, current, value))
    print(provider, view, '  '.join(f'{k}: {good}/{n}' for k, (good, n) in counts.items()))
    return failures


@pytest.mark.parametrize('provider', ['wb', 'ozon'])
@pytest.mark.parametrize('suffix', ['', '-20261118-prod'])
def test_teamview_rules_fit_recorded_tables(provider, suffix):
    day, views, tables, _ = fixture.reference_views(provider, fixture.ROOT / f'{provider}{suffix}.xlsx')
    assert day == DAY
    failures = []
    for view, table in tables.items():
        failures.extend((view, *entry) for entry in verify(provider, view, views[view][0], table))
    assert not failures, failures[:60]



def test_dashboard_universes_layout_fixes_and_scenarios():
    _, wb, _, _ = fixture.reference_views('wb')
    _, ozon, _, _ = fixture.reference_views('ozon')
    dash = wb['dashboard'][1]
    assert dash['kpi']['revenue_30d'] == pytest.approx(3725582.84)
    assert dash['kpi']['urgent'] == 15 and dash['kpi']['active_sku'] == 55
    assert any(r['business_driver'] == 'OOS / Availability' and r['units_delta'] == -1633
               for r in dash['driver_summary'])
    assert all(r['delta'] < 0 and r['business_driver'] not in ('URGENT', 'SOON')
               for r in dash['sections']['negative'])
    dash = ozon['dashboard'][1]
    assert dash['kpi']['revenue_30d'] == 5291110 and dash['kpi']['new_sku'] == 5
    drivers = {r['business_driver']: r for r in dash['driver_summary']}
    assert drivers['Positive Price Response']['delta'] == 203939
    assert drivers['New SKU']['delta'] == 98102
    scenario = ozon['scenarios'][1]['kpi']
    assert scenario['revenue_30d'] == 5203823
    assert scenario['modeled_oos_recovery'] == pytest.approx(3471110.52)
    assert scenario['modeled_lost_units'] == pytest.approx(2649.26)
    assert scenario['healthy_count'] == 30 and scenario['capital_at_risk'] == 921662
    # Decimal half-up on the published rounded gaps differs at some ties.
    assert scenario['modeled_price_upside'] == pytest.approx(457089.38)
    assert all(abs(r['price_gap_pct']) > .1 for r in ozon['scenarios'][1]['sections']['price'])


def test_ozon_supply_and_recovery():
    _, views, _, _ = fixture.reference_views('ozon')
    rows = views['replenishment'][0]
    f = next(r for r in rows if r['buy_decision'] == 'BUY NOW' and r['stock_now'] > 0)
    pending = [(DAY+timedelta(days=3), 4), (DAY+timedelta(days=25), 5), (None, 8)]
    row = ozon_replenishment(dict(inbound=pending), f, f, DAY, PARAMS['ozon'])
    assert row['days_until_eta'] == 2 and row['next_inbound_qty'] == 4
    assert (row['inbound_21d'], row['inbound_30d'], row['inbound_without_eta']) == (4, 9, 8)
    assert row['final_recommended_qty'] == max(0, row['recommended_qty_raw'] - 4)
    summary = recovery('ozon', [
        dict(stock_before=0, stock_now=3, recovery_sales=2),
        dict(stock_before=0, stock_now=4, recovery_sales=0),
        dict(stock_before=0, stock_now=0, recovery_sales=0),
    ])
    assert summary['oos_before'] == 3 and summary['oos_now'] == 1
    assert summary['recovered'] == summary['suppressed'] == 1 and summary['recovery_rate'] == .5

def test_windows_stock_and_trend():
    dates = [DAY-timedelta(days=i) for i in range(180)]
    daily = {day: (0, 200-i) for i, day in enumerate(dates)}
    for i, units in ((0, 4), (6, 3), (7, 2), (29, 1), (30, 6), (59, 8), (60, 9), (89, 10), (90, 70)):
        daily[dates[i]] = (units, 200-i)
    stock = {dates[0]: 6, dates[1]: 0, dates[7]: 3}
    a = aggregate('ozon', DAY, daily, stock)
    assert [a[k] for k in ('sales_7d', 'sales_14d', 'sales_30d', 'sales_prev_30d', 'sales_90d')] == [7, 9, 10, 14, 43]
    assert [a[k] for k in ('stock_history_days', 'days_in_stock', 'days_oos', 'sales_per_active_day', 'stock_before')] == [3, 2, 1, 3, 3]
    assert a['std_daily_sales_90d'] == pytest.approx((311/90 - (43/90)**2)**.5)
    result = trend(a['revenue_series'], {'angle': .5}, PARAMS['ozon'])
    assert result['r2'] == pytest.approx(1) and result['status'] == 'Рост'
    assert result['angle_delta_pp'] == pytest.approx(result['angle'] - .5)
    views = build_views('ozon', DAY, [])
    assert not views['forecast'][0]
    del daily[DAY]
    assert aggregate('ozon', DAY, daily, stock)['sales_7d'] is None


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    import socket
    def fail(*args, **kwargs):
        raise AssertionError('A16 tests cannot access network')
    monkeypatch.setattr(socket.socket, 'connect', fail)


@pytest.fixture
def engine(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path/'a16.db'))
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def seed(db, provider='ozon'):
    db.add(Account(id='shop', tenant_id='a16', provider=provider, account_key='a16', label='Наш кабинет', secret_ref='fixture'))
    for external in ('first', 'second'):
        db.add(Offer(tenant_id='a16', account_id='shop', external_sku=external, article='12345', name='Товар'))
    for i, q in ((0, 4), (1, 2), (9, 0)):
        rows = [dict(sku='first', kind='stocks', category='available_stock_count', quantity=q),
                dict(sku='first', kind='stocks', category='available_stock_count', quantity=1),
                dict(sku='first', kind='stocks', category='reserved_stock_count', quantity=1000),
                dict(sku='second', kind='stocks', category='available_stock_count', quantity=2)]
        db.add(RawSnapshot(tenant_id='a16', account_id='shop', job_id=f'stock{i}', kind='stocks',
                           captured_at=AT-timedelta(hours=i+9), payload={'offers': ['first', 'second'], 'rows': rows}))
    db.commit()


def sale_facts(db, incomplete=False):
    base = dict(tenant_id='a16', account_id='shop', day=DAY, provider='ozon')
    bits = BITS['units'] | BITS['revenue_operational']
    db.add(Fact(**base, offer='', grain='provider', units=0, revenue_operational=0,
                complete_mask=0 if incomplete else bits))
    db.add(Fact(**base, offer='first', grain='offer', units=3, revenue_operational=900, complete_mask=bits))
    db.commit()


def test_worker_is_idempotent_waits_for_closed_sales_and_prunes(engine):
    with Session(engine) as db:
        seed(db)
        sale_facts(db, incomplete=True)
    assert worker.tick(engine, at=AT)['waiting'] == 1
    with Session(engine) as db:
        assert db.scalar(select(Snapshot)) is None
        stocks = list(db.scalars(select(StockDay)))
        assert len(stocks) == 1 and stocks[0].offer_key == '12345' and stocks[0].stock_end == 7
        ready = db.scalar(select(Fact).where(Fact.grain == 'provider'))
        ready.complete_mask = BITS['units'] | BITS['revenue_operational']
        worker.replace(db, 'a16', 'ozon', DAY-timedelta(days=400), AT, {'dashboard': ([], {})})
        db.commit()
    assert worker.tick(engine, at=AT)['rebuilt'] == 1
    assert worker.tick(engine, at=AT+timedelta(minutes=10))['rebuilt'] == 0
    with Session(engine) as db:
        history = list(db.scalars(select(Snapshot)))
        assert len(history) == 6 and {s.snapshot_date for s in history} == {DAY}
        snap = worker.latest(db, 'a16', 'ozon', 'forecast')
        assert snap.rows[0]['sales_7d'] is None and snap.summary['stock_history_days'] == 1
        row = worker.control(db, 'a16', 'ozon')
        row.requested_at = AT
        original = snap.id
        db.commit()
    assert worker.tick(engine, at=AT+timedelta(minutes=20))['rebuilt'] == 1
    with Session(engine) as db:
        assert worker.latest(db, 'a16', 'ozon', 'forecast').id == original



def test_wb_worker_replays_closing_stock_price_and_gross_sales_by_barcode(engine):
    bits = BITS['units'] | BITS['revenue_operational'] | BITS['returns_amount']
    first = datetime(2026, 11, 16, 21, 15, tzinfo=timezone.utc)
    with Session(engine) as db:
        db.add(Account(id='wb', tenant_id='a16', provider='wb', account_key='wb', label='Кабинет WB', secret_ref='fixture'))
        db.add(Offer(tenant_id='a16', account_id='wb', external_sku='12345', article='Vendor', name='Товар'))
        stock_rows = [dict(sku='12345', kind='stocks', category=category, quantity=amount)
                      for category, amount in (('quantity', 1), ('inWayToClient', 2), ('inWayFromClient', 1), ('reserved', 6))]
        payload = {'offers': ['12345'], 'rows': stock_rows}
        assert stock_quantities(payload) == {'12345': Decimal(1)}
        for job, stamp, values in (
            ('partial', first-timedelta(minutes=10), {**payload, 'result': {'coverage_scope': 'partial'}}),
            ('closing', first, payload),
            ('later', first+timedelta(hours=6), {'offers': ['12345'], 'rows': []}),
        ):
            db.add(RawSnapshot(tenant_id='a16', account_id='wb', job_id=job, kind='stocks',
                               captured_at=stamp, payload=values))
        for job, stamp, value in (('closing-price', first-timedelta(hours=1), '110'), ('later-price', first, '120')):
            db.add(RawSnapshot(tenant_id='a16', account_id='wb', job_id=job, kind='prices', captured_at=stamp,
                               payload={'rows': [dict(sku='12345', kind='prices', amount=value)]}))
        db.add(StockDay(tenant_id='a16', account_id='wb', provider='wb', offer_key='12345', day=DAY, stock_end=1, in_stock=True))
        db.add(StockDay(tenant_id='a16', account_id='wb', provider='wb', offer_key='12345',
                        day=DAY-timedelta(days=5), stock_end=42, in_stock=True))
        db.add(Snapshot(tenant_id='a16', provider='wb', snapshot_date=DAY, view='dashboard',
                        params_version=2, computed_at=AT, rows=[], summary={}))
        for i in range(90):
            day = DAY-timedelta(days=i)
            values = dict(tenant_id='a16', provider='wb', account_id='wb', day=day, complete_mask=bits)
            if i == 0:
                # The report can publish before sales on the snapshot day are complete.
                continue
            db.add(Fact(**values, grain='provider', offer='', units=0, revenue_operational=0, returns_amount=0))
            if i == 1:  # WB windows end the day before the snapshot date (owner sheet, 18.11)
                db.add(Fact(**values, grain='offer', offer='12345', units=5, revenue_operational=420, returns_amount=80))
                for code, units in (('4000000000001', 3), ('4000000000002', 2)):
                    db.add(Raw(tenant_id='a16', account_id='wb', external_sku='12345', day=day, quantity=units,
                               amount=100*units, kind='sales', category='sale', source_id=code,
                               raw={'barcode': code, 'finishedPrice': 90}, payload_hash='fixture', job_id='wb-sales'))
                db.add(Raw(tenant_id='a16', account_id='wb', external_sku='12345', day=day, quantity=-1,
                           amount=-80, kind='sales', category='return', source_id='return',
                           raw={'barcode': '4000000000001'}, payload_hash='fixture', job_id='wb-sales'))
        db.commit()
    assert worker.tick(engine, at=AT)['rebuilt'] == 1
    assert worker.tick(engine, at=AT+timedelta(minutes=1))['rebuilt'] == 0
    with Session(engine) as db:
        forecast = worker.latest(db, 'a16', 'wb', 'forecast', DAY).rows
        assert [(r['barcode'], r['sales_30d'], r['stock_now'], r['price_now']) for r in forecast] == [
            ('4000000000001', 3, 4, 110), ('4000000000002', 2, 4, 110)]
        rep = worker.latest(db, 'a16', 'wb', 'replenishment', DAY).rows
        assert [(r['days_to_oos'], r['risk_flag'], r['recommended_qty']) for r in rep] == [
            (pytest.approx(4 / (.7 * 3/7 + .3 * 3/30)), 'SOON', 9),
            (60, 'OK', 0)]
        drivers = worker.latest(db, 'a16', 'wb', 'drivers', DAY).rows
        assert sorted(r['revenue_now'] for r in drivers) == [200, 300]
        abc = worker.latest(db, 'a16', 'wb', 'abcxyz', DAY).rows
        assert len(abc) == 1 and abc[0]['nmID'] == '12345' and abc[0]['sales_30d'] == 5 and abc[0]['revenue_30d'] == 500
        assert worker.latest(db, 'a16', 'wb', 'dashboard', DAY).params_version == 3
        assert [(r.day, r.stock_end) for r in db.scalars(select(StockDay))] == [(DAY, 4)]
        accounts = {row.id: row for row in db.scalars(select(Account))}
        offers = worker.load_offers(db, 'a16', list(accounts))
        replay, _ = worker.calculate_views(db, 'a16', 'wb', accounts, offers, DAY, replay_stock=True)
        assert replay['forecast'][0] == forecast
        assert not db.dirty and not db.new and not db.deleted


def test_wb_gross_sales_uses_retained_raw_sales_only_on_covered_days(engine):
    older = DAY - timedelta(days=90)
    with Session(engine) as db:
        db.add(Job(tenant_id='a16', account_id='wb', stream_id='sales', kind='sales',
                   since=older, until=older, status='done', next_attempt_at=AT))
        for i, category, units, amount in ((0, 'sale', 2, 220), (1, 'return', -1, -110)):
            db.add(Raw(tenant_id='a16', account_id='wb', external_sku='12345', day=older, quantity=units,
                       amount=amount, kind='sales', category=category, source_id=str(i), raw={},
                       payload_hash='fixture', job_id='wb-sales'))
        db.commit()
        daily, coverage, _, _ = sold_days(db, 'a16', 'wb', ['wb'], older, older+timedelta(days=1), PARAMS['wb'], set())
        assert daily == {('wb', '12345'): {older: (2, 220)}}
        assert coverage == {('wb', older): (True, True), ('wb', older+timedelta(days=1)): (False, False)}

def test_reconciliation_tolerances_missing_and_failure(engine):
    assert compare_value('price_now', 100, 101)[0]
    assert not compare_value('sales_30d', 20, 19)[0]
    assert compare_value('price_gap_pct', .2, .205)[0]
    assert compare_value('days_to_oos', 1/3, '0.3333333333333333')[0]
    assert not compare_value('risk_flag', 'REAL RISK', 'SOON')[0]
    day, views, tables, blocks = fixture.reference_views('ozon')
    tables['forecast'][1]['stock_now'] = 100_000
    tables['forecast'].pop()
    views['forecast'][0].pop(0)
    result = reconcile('ozon', views, tables, blocks)
    assert {row['missing_in'] for row in result['missing']} == {'sheet', 'platform'}
    assert any(row['column'] == 'stock_now' for row in result['differences'])
    with Session(engine) as db:
        seed(db)
        sale_facts(db)
    worker.tick(engine, at=AT)
    with Session(engine) as db:
        worker.control(db, 'a16', 'ozon').enabled = True
        db.commit()
    def bad(*args):
        raise SourceDownloadError('source_timeout')
    worker.tick(engine, at=AT+timedelta(hours=3), loader=bad)
    with Session(engine) as db:
        assert worker.control(db, 'a16', 'ozon').last_error == 'source_timeout'
        assert worker.latest(db, 'a16', 'ozon', 'reconciliation') is None
        worker.control(db, 'a16', 'ozon').last_run_at = None
        db.commit()
    assert worker.tick(engine, at=AT+timedelta(hours=3),
                       loader=lambda _, p: read_book(fixture.ROOT/f'{p}.xlsx', p))['reconciled'] == 1
    with Session(engine) as db:
        assert worker.latest(db, 'a16', 'ozon', 'reconciliation').summary['columns']
        control = worker.control(db, 'a16', 'ozon')
        control.requested_at = AT+timedelta(hours=3)
        db.commit()
    later = AT+timedelta(hours=4)
    assert worker.tick(engine, at=later, loader=lambda *_: pytest.fail('second download'))['rebuilt'] == 1
    with Session(engine) as db:
        assert worker.utc(worker.latest(db, 'a16', 'ozon', 'reconciliation').computed_at) == later


def test_check_cli_reuses_google_loader_and_validates_date(monkeypatch, capsys):
    from scripts import teamview_check

    downloaded = []
    path = fixture.ROOT / 'wb-20261118-prod.xlsx'
    monkeypatch.setenv('DATABASE_URL', 'postgresql+psycopg://localhost/slimteam_stand')

    def download(sheet_id, target):
        assert sheet_id == worker.SHEET_IDS['wb']
        assert target.parent.name.startswith('codex-A16b-sheet-')
        target.write_bytes(path.read_bytes())
        downloaded.append(target)

    def check(engine, tenant, provider, day, tables, blocks):
        assert (engine.url.database, tenant, provider, day) == ('slimteam_stand', 'a16', 'wb', DAY)
        assert len(tables['forecast']) == 76 and blocks['dashboard']
        return {'columns': [dict(sheet='Forecast', block='', column='sales_30d', matched=74, checked=76)],
                'missing': []}

    monkeypatch.setattr(finance_sources_download, 'download', download)
    monkeypatch.setattr(teamview_check, 'check', check)
    args = ['--tenant', 'a16', '--provider', 'wb']
    teamview_check.main(args + ['--sheet-id', worker.SHEET_IDS['wb']])
    assert 'Forecast\t\tsales_30d\t74\t76' in capsys.readouterr().out
    assert len(downloaded) == 1 and not downloaded[0].parent.exists()
    with pytest.raises(SystemExit, match='2'):
        teamview_check.main(args + ['--xlsx', str(path), '--date', '2026-11-18'])
    assert 'В xlsx дата 2026-11-17' in capsys.readouterr().err


@pytest.fixture
def client(engine):
    previous = getattr(app.state, 'engine', None)
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    identity = {'id': 'a16-head', 'tenant_id': 'a16', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: identity.copy()
    yield TestClient(app), identity
    app.dependency_overrides.pop(actor, None)
    app.state.engine = previous


def test_http_empty_normal_rights_and_other_tenant(client, engine):
    http, who = client
    assert http.get(f'{BASE}/wb/snapshot').json()['reason']
    assert http.get(f'{BASE}/urgent').json() == {'items': []}
    assert http.get(f'{BASE}/wb/xlsx').status_code == 404
    assert http.post(f'{BASE}/wb/recompute').status_code == 409
    assert http.get(f'{BASE}/sources').status_code == 200
    assert http.get(f'{BASE}/wb/snapshot?view=scenarios').status_code == 404
    assert not http.get(f'{BASE}/wb/snapshot?view=reconciliation').json()['control']['enabled']
    with Session(engine) as db:
        seed(db)
        day, views, tables, blocks = fixture.reference_views('ozon')
        comparison = reconcile('ozon', views, tables, blocks)
        worker.replace(db, 'a16', 'ozon', day, AT, {**views, 'reconciliation': ([], comparison)})
        db.commit()
    compared = http.get(f'{BASE}/ozon/snapshot?view=reconciliation').json()
    assert compared['matches'] and {'stock_now', 'price_now'} <= {c['key'] for c in compared['columns']}
    assert next(c['kind'] for c in compared['columns'] if c['key'] == 'price_now') == 'money'
    assert http.get(f'{BASE}/ozon/snapshot?view=forecast').json()['dates'] == [str(DAY)]
    assert len(http.get(f'{BASE}/ozon/snapshot?view=forecast').json()['rows']) == 79
    assert len(http.get(f'{BASE}/urgent').json()['items']) == 5
    file = http.get(f'{BASE}/ozon/xlsx?view=forecast').content
    assert load_workbook(BytesIO(file), read_only=True).active['A1'].value == 'ID товара'
    body = {'source': 'mp_analytics:ozon:dashboard', 'metrics': ['revenue_30d'],
            'period': {'since': str(DAY), 'until': str(DAY)}}
    assert http.post('/v3/reports/query', json=body).json()['totals']['metrics']['revenue_30d']['complete']
    assert http.post(f'{BASE}/ozon/recompute').status_code == 202
    assert http.post(f'{BASE}/ozon/recompute').status_code == 202
    with Session(engine) as db:
        assert len(list(db.scalars(select(Audit).where(Audit.action == 'marketplace.analytics_requested')))) == 1
    control = {'sheet_id': worker.SHEET_IDS['ozon'], 'enabled': True, 'version': 1}
    assert http.put(f'{BASE}/ozon/control', json=control).json()['version'] == 2
    assert http.put(f'{BASE}/ozon/control', json=control).status_code == 409
    who['roles'] = ['marketplace_manager']
    assert http.get(f'{BASE}/ozon/snapshot').status_code == 200
    assert http.put(f'{BASE}/ozon/control', json=control).status_code == 403
    who['roles'] = ['viewer']
    for path in ('/ozon/snapshot', '/ozon/snapshot?view=reconciliation', '/urgent', '/sources', '/ozon/xlsx'):
        assert http.get(BASE + path).status_code == 403
    assert http.post(f'{BASE}/ozon/recompute').status_code == 403
    assert http.post('/v3/reports/query', json=body).status_code == 403
    who.update(roles=['head'], tenant_id='TENANT-B')
    assert http.get(f'{BASE}/ozon/snapshot').json()['rows'] == []
    assert http.get(f'{BASE}/ozon/xlsx').status_code == 404
    assert http.get(f'{BASE}/ozon/snapshot?view=reconciliation').json()['control']['version'] == 1


def test_a16_migration_up_and_down():
    path = Path('apps/api/migrations/versions/a16a1b2c3d4e_marketplace_analytics.py')
    spec = importlib.util.spec_from_file_location('a16_migration', path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine('sqlite://')
    with engine.begin() as db, Operations.context(MigrationContext.configure(db)):
        migration.upgrade()
        schema = inspect(db)
        assert set(schema.get_table_names()) == {'marketplace_stock_days', 'marketplace_analytics_snapshots', 'marketplace_analytics_controls'}
        assert schema.get_unique_constraints('marketplace_stock_days')[0]['column_names'] == ['tenant_id', 'account_id', 'offer_key', 'day']
        assert schema.get_unique_constraints('marketplace_analytics_snapshots')[0]['column_names'] == ['tenant_id', 'provider', 'snapshot_date', 'view']
        migration.downgrade()
        assert not inspect(db).get_table_names()
