from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.finance_source_models import FinancialLinkedSource
from apps.api.marketplace_work_models import MarketplaceStream
from apps.api.marketplace_work_models import MarketplaceFact, MarketplaceOffer
from apps.api.models import Audit, now
from apps.api.opex_models import CashAccount, OpexEntry
from apps.api.security import actor
from apps.api.services import attention_rules
from apps.api.platform_models import AttentionSettings
from apps.api.report_models import FactSKUDay
from apps.api.warehouse_stock_models import IntegrationKey, WarehouseStockSnapshot
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401


def test_stock_total_matches_filtered_rows_and_explanation(client, engine, populated):
    with Session(engine) as db:
        db.get(MarketplaceOffer, 'empty-wb').confirmed_by = None
        db.add(MarketplaceOffer(id='known-empty-wb', tenant_id='pa1', account_id='wb',
                               external_sku='3', sku_id='empty', unit_factor=2, confirmed_by='person'))
        for provider, offer, warehouse, day, quantity, updated in [
            ('wb', '2', 'Неизвестная комплектация', 14, 8, now()),
            ('wb', '3', 'Подтверждённый склад', 15, 5, now()),
            ('wb', 'unmapped', 'Несопоставленный товар', 20, 100, now()),
            ('ozon', '1', 'Основной', 16, 0, now()),
            ('ozon', '2', 'Центральный', 17, 2, now() - timedelta(hours=3)),
            ('ym', '1', 'Основной', 18, 0, now()),
        ]:
            db.add(MarketplaceFact(tenant_id='pa1', account_id=provider, kind='stocks',
                                   source_id=warehouse, external_sku=offer, warehouse=warehouse,
                                   day=date(2026, 11, day), category='quantity', quantity=quantity,
                                   updated_at=updated, raw={}, payload_hash='stock', job_id='fixture'))
        db.commit()

    for provider, units, day, warning in [
        ('all', 5, 18, 'Устаревшие строки остатков: 1. Строки без подтверждённого коэффициента единиц: 1'),
        ('wb', 3, 15, 'Строки без подтверждённого коэффициента единиц: 1'),
        ('ozon', 2, 17, 'Устаревшие строки остатков: 1'),
        ('ym', 0, 18, attention_rules.LABELS['stock']),
    ]:
        response = client.get('/v3/supply/stock', params={'provider': provider})
        assert response.status_code == 200, response.text
        data = response.json()['data']
        assert data['units'] == units == sum(row['available'] for row in data['products'] if row['available'] is not None)
        assert data['as_of'] == str(date(2026, 11, day)) == max(row['snapshot_on'] for row in data['products'])
        assert (data['attention'] or {}).get('text') == warning
        filters = {'view': 'stock', 'provider': provider, 'displayed': str(units)}
        panel = explain(client, 'supply', 'stock', filters=filters, period=dict.fromkeys(('since', 'until'), data['as_of']))
        assert Decimal(panel['value']) == units
        assert panel['formula'][0]['label'] == 'Сумма известных остатков'
        assert panel['attention'] == ([data['attention']] if warning else [])
        check_sum(panel)

    explain(client, 'supply', 'stock', filters={'view': 'stock', 'provider': 'wb', 'displayed': '13'}, status=409)


def test_stock_total_when_no_quantity_is_known(client, engine, populated):
    empty = client.get('/v3/supply/stock', params={'provider': 'ozon'}).json()
    assert empty['reason'] and not empty['data']['products']
    assert empty['data']['as_of'] is None and empty['data']['units'] is None

    with Session(engine) as db:
        db.get(MarketplaceOffer, 'offer-wb').confirmed_by = None
        db.commit()
    unknown = client.get('/v3/supply/stock', params={'provider': 'wb'}).json()['data']
    assert unknown['as_of'] == '2026-11-13'
    assert unknown['units'] is None
    assert unknown['attention'] == unknown['products'][0]['attention']
    panel = explain(client, 'supply', 'stock', filters={'view': 'stock', 'provider': 'wb'})
    assert panel['value'] is None and panel['attention'] == [unknown['attention']]


def test_stock_row_explanation_reconciles_provider_offers_and_snapshot(client, engine, populated):
    day = date(2026, 11, 13)
    with Session(engine) as db:
        for provider, available in [('ozon', 0), ('ym', 21)]:
            db.add(MarketplaceFact(
                tenant_id='pa1', account_id=provider, kind='stocks', source_id='regional',
                external_sku='1', day=day, category='quantity', quantity=available,
                warehouse='Основной', raw={}, payload_hash='stock', job_id='fixture',
            ))
        db.commit()
    stock = client.get('/v3/supply/stock').json()['data']['products']
    row = next(row for row in stock if row['id'] == 'sku' and row['provider'] == 'ozon')
    scope = {'view': 'stock', 'provider': 'all', 'row_provider': row['provider'], 'sku': row['id'],
             'offers': [offer['external_sku'] for offer in row['offers']], 'snapshot_on': row['snapshot_on'],
             'displayed': str(row['available'])}
    assert scope['snapshot_on'] == str(day)
    panel = explain(client, 'supply', 'stock', filters=scope, period={'since': str(day), 'until': str(day)})
    assert Decimal(panel['value']) == row['available'] == 0
    assert Decimal(panel['breakdown']['items'][0]['value']) == 0
    explain(client, 'supply', 'stock', filters={**scope, 'snapshot_on': '2026-11-12'}, status=404)
    explain(client, 'supply', 'stock', filters={**scope, 'displayed': '21'}, status=409)

OCTOBER = {'since': '2026-10-01', 'until': '2026-10-31'}


def explain(client, source, metric, *, status=200, **kwargs):
    result = client.post('/v3/explain', json={'source': source, 'metric': metric, 'period': OCTOBER, **kwargs})
    assert result.status_code == status, result.text
    return result.json()


def check_sum(data):
    terms = [Decimal(part['value']) * (-1 if part['operator'] == '−' else 1)
             for part in data['formula'] if part['value'] is not None]
    assert sum(terms) == Decimal(data['value'])
    if data['breakdown']:
        assert data['breakdown']['reconciled'] is True
        assert sum(Decimal(group['value']) for group in data['breakdown']['items'] if group['value'] is not None) == Decimal(data['value'])


def test_reports_sales_and_myday_same_facts_and_full_path(client, populated):
    query = {'period': OCTOBER, 'metrics': ['units', 'revenue', 'margin'], 'dimensions': ['provider']}
    result = client.post('/v3/reports/query', json=query)
    assert result.status_code == 200, result.text
    result = result.json()
    for source, metric in [('report', 'revenue'), ('sales_summary', 'units'), ('myday_kpi', 'units')]:
        top = explain(client, source, metric, compare='previous_period')
        assert top['value'] == result['totals']['metrics'][metric]['value']
        check_sum(top)
        path = []
        data = top
        for dimension, key in [('provider', 'wb'), ('category', 'Еда'), ('sku', 'sku'), ('day', '2026-10-12')]:
            assert data['breakdown']['dimension'] == dimension
            path.append({'dimension': dimension, 'key': key})
            data = explain(client, source, metric, path=path)
        assert data['rows']['total'] == 1
        assert data['rows']['items'][0]['day'] == '2026-10-12'
        assert Decimal(data['rows']['items'][0]['value']) == Decimal(data['value'])
    ratio = explain(client, 'report', 'margin')
    numerator, denominator, multiplier = [Decimal(part['value']) for part in ratio['formula']]
    assert (numerator / denominator * multiplier).quantize(Decimal('.01')) == Decimal(ratio['value'])


def ledger(engine):
    with Session(engine) as db, db.begin():
        db.add(CashAccount(tenant_id='pa1', code='manual', name='Расчётный счёт',
                           opening_on=date(2026, 10, 1), opening_balance=Decimal(1000)))
        db.add(OpexEntry(id='rent', tenant_id='pa1', day=date(2026, 10, 2), amount=Decimal('75.14'),
                         category='Аренда', category_code='rent', counterparty='Арендодатель', created_by='fixture'))
        db.add(OpexEntry(id='service', tenant_id='pa1', day=date(2026, 10, 8), amount=Decimal('24.86'),
                         category='Услуги', category_code='services', counterparty='Сервис', created_by='fixture', review=True))


def test_myday_content_explains_the_managers_visible_queue(client, populated):
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    day = client.get('/v3/myday').json()
    result = explain(client, 'myday_kpi', 'content', filters={'role': 'marketplace_manager'})
    queue = day['content_queue']
    assert queue
    assert Decimal(result['value']) == len(queue) == result['rows']['total']
    assert result['rows']['items'][0]['key'] == f"{queue[0]['provider']}:{queue[0]['external_id']}"
    assert result['rows']['items'][0]['label'] == queue[0]['name']


def test_pnl_budget_expenses_and_cashflow_reconcile(client, populated, engine):
    ledger(engine)
    base = client.get('/v3/pnl?months=2026-10&fresh=true')
    assert base.status_code == 200, base.text
    month = base.json()['months'][0]
    row = next(row for row in month['rows'] if row['code'] == 'company_opex')
    for source in ('pnl', 'budget'):
        data = explain(client, source, 'company_opex', filters={'fresh': True})
        assert data['value'] == row['amount']
        check_sum(data)
        leaf = explain(client, source, 'company_opex', filters={'fresh': True},
                       path=[{'dimension': 'category', 'key': 'ledger:rent'}])
        assert leaf['rows']['total'] == 1
        assert leaf['rows']['items'][0]['key'] == 'cash:rent'
    total = explain(client, 'cashflow', 'expense_total')
    assert Decimal(total['value']) == Decimal(100)
    check_sum(total)
    leaf = explain(client, 'cashflow', 'expense_total', path=[
        {'dimension': 'category', 'key': 'rent'}, {'dimension': 'counterparty', 'key': 'Арендодатель'}])
    assert leaf['rows']['items'][0]['key'] == 'rent'
    movement = explain(client, 'cashflow', 'payments', filters={'view': 'dds', 'account': 'manual'},
                       path=[{'dimension': 'month', 'key': '2026-10-01'}])
    assert Decimal(movement['value']) == sum(Decimal(row['value']) for row in movement['rows']['items'])
    assert movement['rows']['total'] == 2


def test_unit_and_marketplace_finance_adapter(client, engine, populated, monkeypatch):
    from apps.api.services import platform_snapshots, insight_analyses
    original = platform_snapshots.read
    def source(db, who, kind, params, compute):
        if kind != 'product_economics':
            return original(db, who, kind, params, compute)
        return {'items': [{'offer_id': 'offer-wb', 'sku_id': 'sku', 'name': 'Товар', 'account': 'WB',
            'price': '50.00', 'unit_cost': '40.00', 'expenses': '20.00', 'profit': '-10.00', 'margin': '-20.00',
            'actual': {}, 'price_day': '2026-10-31', 'actions': []}]}
    monkeypatch.setattr(platform_snapshots, 'read', source)
    unit = explain(client, 'unit', 'profit', filters={'offer': 'offer-wb'})
    check_sum(unit)
    assert unit['attention'][0]['level'] == 'critical'
    assert unit['rows']['items'][0]['day'] == '2026-10-31'
    explain(client, 'unit', 'profit', filters={'offer': 'foreign'}, status=404)
    totals = insight_analyses.margins
    with Session(engine) as db:
        from apps.api.report_schemas import ReportPeriod
        baseline = totals(db, user(), ReportPeriod.model_validate(OCTOBER), 'wb')[0]
    finance = explain(client, 'marketplace_finance', 'profit', filters={'provider': 'wb'})
    assert Decimal(finance['value']) == Decimal(baseline['profit'])
    check_sum(finance)


def test_guards_missing_data_unknown_path_and_metric(client, populated):
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    hidden = explain(client, 'sales_summary', 'revenue')
    assert hidden['hidden'] and hidden['value'] is None and not hidden['formula'] and hidden['rows'] is None
    assert explain(client, 'sales_summary', 'units')['breakdown']['items']
    explain(client, 'sales_summary', 'units', filters={'tenant_id': 'other'}, status=404)
    explain(client, 'sales_summary', 'unknown', status=422)
    explain(client, 'sales_summary', 'units', path=[{'dimension': 'provider', 'key': 'unknown'}], status=422)
    explain(client, 'pnl', 'company_opex', status=403)
    app.dependency_overrides[actor] = lambda: user('buyer')
    explain(client, 'sales_summary', 'units', status=403)
    empty = explain(client, 'report', 'units', period={'since': '2020-01-01', 'until': '2020-01-31'})
    assert empty['value'] is None and empty['gaps']


def test_threshold_settings_are_scoped_versioned_and_audited(client, engine):
    default = client.get('/v3/settings/attention').json()
    assert default['can_write'] and default['version'] == 0
    assert default['rules']['sales_drop']['critical'] == '-40'
    body = {'version': 0, 'rules': {'sales_drop': {'serious': '-10', 'critical': '-30'}}}
    result = client.put('/v3/settings/attention', json=body)
    assert result.status_code == 200, result.text
    assert result.json()['version'] == 1
    assert client.put('/v3/settings/attention', json=body).status_code == 409
    with Session(engine) as db:
        settings = attention_rules.read(db, user())
        assert attention_rules.evaluate(settings, 'sales_drop', -15).level == 'serious'
        assert attention_rules.evaluate(settings, 'sales_drop', -31).level == 'critical'
        audit = db.scalar(select(Audit).where(Audit.action == 'attention.thresholds_updated'))
        assert audit.detail['before']['version'] == 0 and audit.detail['after']['version'] == 1
    assert client.put('/v3/settings/attention', json={'version': 1, 'rules': {
        'sales_drop': {'enabled': False, 'serious': '-10', 'critical': '-30'}}}).status_code == 200
    with Session(engine) as db:
        assert attention_rules.evaluate(attention_rules.read(db, user()), 'sales_drop', -70) is None
    app.dependency_overrides[actor] = lambda: user('marketplace_manager', tenant='other')
    assert client.get('/v3/settings/attention').json()['version'] == 0
    assert client.put('/v3/settings/attention', json=body).status_code == 403


def test_source_freshness_uses_enabled_tenant_streams_and_source_norms(client, populated, engine):
    instant = now()
    with Session(engine) as db, db.begin():
        for provider, kind, days, error, enabled in (
            ('wb', 'sales', 3, None, True),
            ('wb', 'finance', 7, None, True),
            ('ozon', 'finance', 9, None, True),
            ('ym', 'sales', 10, 'disabled', False),
            ('ym', 'prices', None, 'private error details', True),
        ):
            db.add(MarketplaceStream(
                tenant_id='pa1', account_id=provider, kind=kind, interval_minutes=60,
                enabled=enabled, error=error, last_success_at=instant - timedelta(days=days) if days else None,
            ))
        for tenant, title in (('pa1', 'Тоня ПП · сверка'), ('pa1', '!ЮНИТ ОБЩИЙ'), ('other', 'ТОНЯ ПП')):
            db.add(FinancialLinkedSource(tenant_id=tenant, document_id=title, url='fixture',
                name=title, owner_subject='person', owner_roles=['head'], configuration={}, enabled=True,
                last_success_at=instant - timedelta(days=3)))
        db.add(IntegrationKey(tenant_id='pa1', system='onec_stock', key_hash='synthetic-test-hash',
                              prefix='fixture', created_by='person'))
        db.add(WarehouseStockSnapshot(tenant_id='pa1', as_of=(instant - timedelta(days=4)).date(),
            source='integration', payload_hash='fixture-warehouse', row_count=1, total=10,
            author='person', created_at=instant - timedelta(days=4)))
    checks = client.get('/v3/health').json()['stale_sources']
    assert {(item['source'], item['provider'], item['reason']) for item in checks} == {
        ('sales', 'wb', 'outdated'), ('finance', 'ozon', 'outdated'), ('prices', 'ym', 'failed'),
        ('tonya', None, 'outdated'), ('unit_sheet', None, 'outdated'), ('fulfillment', None, 'outdated'),
    }
    assert next(item for item in checks if item['source'] == 'prices')['age_days'] is None
    assert 'private error details' not in str(checks)
    assert client.put('/v3/settings/attention', json={'version': 0, 'rules': {},
        'freshness_days': {'sales': 4, 'tonya': 4}}).status_code == 200
    assert {item['source'] for item in client.get('/v3/health').json()['stale_sources']} == {
        'finance', 'prices', 'unit_sheet', 'fulfillment',
    }
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    assert {item['source'] for item in client.get('/v3/health').json()['stale_sources']} == {'prices', 'fulfillment'}


def test_drr_and_margin_goals_are_scoped_and_optional():
    settings = attention_rules.Thresholds(version=0, rules=attention_rules.DEFAULTS)
    signal = attention_rules.metric_attention
    assert signal(settings, 'drr', Decimal('10')) is None
    assert signal(settings, 'drr', Decimal('11')).threshold == 10
    assert signal(settings, 'drr', Decimal('15')).level == 'critical'
    settings.targets = attention_rules.Targets(drr=None, drr_providers={'wb': 12, 'ym': 0}, drr_categories={'Еда': 8},
        margin=20, margin_categories={'Еда': 25})
    assert signal(settings, 'drr', Decimal('50'), provider='ozon') is None
    assert signal(settings, 'drr', Decimal('0'), provider='ym') is None
    assert signal(settings, 'drr', Decimal('1'), provider='ym').level == 'critical'
    assert signal(settings, 'drr', Decimal('13'), provider='wb').threshold == 12
    assert signal(settings, 'drr', Decimal('9'), provider='wb', category='Еда').threshold == 8
    assert signal(settings, 'margin', Decimal('18')).threshold == 20
    assert signal(settings, 'margin', Decimal('23'), category='Еда').threshold == 25
    assert signal(settings, 'margin', Decimal('23'), category='Еда', policy=SimpleNamespace(min_margin_pct=22)) is None
    assert signal(settings, 'margin', Decimal('-1')).level == 'critical'


def test_rule_only_updates_keep_targets_and_read_legacy_settings(client, engine):
    with Session(engine) as db, db.begin():
        db.add(AttentionSettings(tenant_id='pa1', version=2, rules={'drr': {'enabled': False}}))
    legacy = client.get('/v3/settings/attention').json()
    assert legacy['targets']['drr'] == '10' and not legacy['rules']['drr']['enabled']
    updated = client.put('/v3/settings/attention', json={'version': 2, 'rules': {}, 'targets': {'drr': None, 'margin': '24'}})
    assert updated.status_code == 200
    assert client.put('/v3/settings/attention', json={'version': 3, 'rules': {'sales_drop': {'enabled': False}}}).status_code == 200
    assert client.get('/v3/settings/attention').json()['targets'] == updated.json()['targets']


def test_report_and_explanation_share_the_override_for_the_selected_category(client, populated, engine):
    with Session(engine) as db, db.begin():
        db.execute(update(FactSKUDay).where(FactSKUDay.tenant_id == 'pa1', FactSKUDay.provider == 'wb',
            FactSKUDay.grain == 'offer').values(ads=11))
    assert client.put('/v3/settings/attention', json={'version': 0, 'rules': {},
        'targets': {'drr_providers': {'wb': 20}, 'drr_categories': {'Еда': 8}}}).status_code == 200
    filters = {'provider': ['wb']}
    report = client.post('/v3/reports/query', json={'period': OCTOBER, 'metrics': ['drr'],
        'dimensions': ['category'], 'filters': filters}).json()
    assert report['totals']['metrics']['drr']['attention'] is None
    row = next(row for row in report['rows'] if row['dimensions']['category'] == 'Еда')
    signal = row['metrics']['drr']['attention']
    assert Decimal(signal['threshold']) == 8
    result = explain(client, 'report', 'drr', filters={'filters': filters, 'selection': {'category': 'Еда'}})
    assert result['attention'] == [signal]


def test_report_from_table_uses_same_filtered_rows(client, engine):
    from test_reports_v3 import seed_ai
    with Session(engine) as db:
        identity = seed_ai(db)
    app.dependency_overrides[actor] = lambda: user(tenant='p9')
    source = 'ai_table:' + identity
    filters = {'report_source': source, 'date_column': 'day'}
    baseline = client.post('/v3/reports/query', json={'source': source, 'period': OCTOBER,
        'date_column': 'day', 'metrics': ['amount'], 'dimensions': ['group']})
    assert baseline.status_code == 200, baseline.text
    root = explain(client, 'report', 'amount', filters=filters)
    assert root['value'] == baseline.json()['totals']['metrics']['amount']['value']
    check_sum(root)
    first = root['breakdown']
    path = [{'dimension': first['dimension'], 'key': first['items'][0]['key']}]
    group = explain(client, 'report', 'amount', filters=filters, path=path)['breakdown']
    assert {first['dimension'], group['dimension']} == {'day', 'group'}
    path.append({'dimension': group['dimension'], 'key': group['items'][0]['key']})
    leaves = explain(client, 'report', 'amount', filters=filters, path=path)
    assert leaves['rows']['total'] == 2
    assert sum(Decimal(row['value']) for row in leaves['rows']['items']) == Decimal(root['value'])
    app.dependency_overrides[actor] = lambda: user(tenant='pa1')
    explain(client, 'report', 'amount', filters=filters, status=404)


def test_default_thresholds_mark_boundaries_without_marking_gaps():
    settings = attention_rules.Thresholds(version=0, rules=attention_rules.DEFAULTS)
    evaluate = attention_rules.evaluate
    assert evaluate(settings, 'profit', 1, target=20, loss=1).level == 'serious'
    assert evaluate(settings, 'profit', -1, target=20, loss=-1).level == 'critical'
    assert evaluate(settings, 'sales_drop', -20).level == 'serious'
    assert evaluate(settings, 'sales_drop', -40).level == 'critical'
    assert evaluate(settings, 'stock', 0, target=7).level == 'critical'
    assert evaluate(settings, 'drr', 15, target=10).level == 'critical'
    assert evaluate(settings, 'returns', 15, target=10) is None
    assert evaluate(settings, 'budget', 100).level == 'serious'
    assert evaluate(settings, 'budget', 101).level == 'critical'
    assert evaluate(settings, 'price', 99, target=100).level == 'critical'
    assert evaluate(settings, 'profit', None, unavailable=True) is None


def test_contributor_without_amount_is_a_gap_not_a_broken_sum():
    from decimal import Decimal
    from apps.api.services.explain.finance import items
    ok = items("category", "Категории", [("a", "A", Decimal("-10"), None, True), ("b", "B", None, None, True)], Decimal("-10"))
    assert ok.reconciled is True and ok.items[1].value is None
    broken = items("category", "Категории", [("a", "A", Decimal("-9"), None, True)], Decimal("-10"))
    assert broken.reconciled is False


def test_dd1_migration_roundtrip_and_head_matches_models(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect
    engine = create_engine(f"sqlite:///{tmp_path / 'dd1.sqlite'}")
    config = Config('alembic.ini')
    with engine.connect() as conn:
        config.attributes['connection'] = conn
        command.upgrade(config, 'pp3a1b2c3d4e'); conn.commit()
        previous = set(inspect(conn).get_table_names())
        command.upgrade(config, 'head'); conn.commit()
        assert 'platform_attention_settings' in set(inspect(conn).get_table_names()) - previous
        command.check(config)
        command.downgrade(config, 'pp3a1b2c3d4e'); conn.commit()
        assert set(inspect(conn).get_table_names()) == previous
    engine.dispose()
