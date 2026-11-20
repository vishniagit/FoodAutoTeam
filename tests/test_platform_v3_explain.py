from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.models import Audit
from apps.api.opex_models import CashAccount, OpexEntry
from apps.api.security import actor
from apps.api.services import attention_rules
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401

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
