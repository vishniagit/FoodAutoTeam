"""Own expenses read model behind the «Расходы» screen."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from test_api import client, login
from test_workspace import ledger
from apps.api.models import now


def test_expenses_sum_ledger_articles_and_list_reports_and_rules(client):
    login(client)
    today = now().date()
    body = ledger(client, [{'article': 'revenue', 'amount': '1000'}, {'article': 'commission', 'amount': '-150'}, {'article': 'ads', 'amount': '-40'},
                           {'article': 'bonus', 'amount': '-5'}])
    assert client.post('/ledger/import', json=body).status_code == 200
    # The demo lines are dated yesterday: a period of one day keeps the assertions to this report.
    data = client.get('/v2/finance/expenses', params={'since': str(today), 'until': str(today)}).json()
    assert data['since'] == str(today) and Decimal(data['total']) == Decimal('-195')
    articles = {a['key']: a for a in data['articles']}
    assert [a['key'] for a in data['articles']] == ['commission', 'ads', 'bonus']
    assert Decimal(articles['commission']['amount']) == -150 and articles['commission']['label'] == 'Комиссия'
    assert articles['bonus']['unknown'] and 'unknown' not in articles['ads']
    report = next(i for i in data['imports'] if i['source'] == 'week-2026-40')
    assert report['channel'] == 'WB' and report['account'] == 'main' and report['rows'] == 4 and report['unmatched'] == 1 and report['revision'] == 1
    assert data['unmatched'] == 1 and data['policies'] == []
    assert Decimal(data['summary']['debits']) == 195
    assert Decimal(data['summary']['credits']) == 0
    assert data['summary']['operations'] == 3 and data['summary']['unmatched'] == 1
    # A period without lines is an empty list, not zeros.
    empty = client.get('/v2/finance/expenses', params={'since': str(today-timedelta(days=40)), 'until': str(today-timedelta(days=31))}).json()
    assert empty['articles'] == [] and Decimal(empty['total']) == 0 and len(empty['imports']) == len(data['imports'])
    assert empty['summary']['unmatched'] == 0 and empty['summary']['operations'] == 0
    rules = {'channel': 'WB', 'account': 'main', 'version': 0, 'rules': [{'source_article': 'bonus', 'article_code': 'other', 'allocation': 'account_only'}],
             'source_note': 'Бонусы площадки считаем прочими расходами', 'idempotency_key': str(uuid4())}
    assert client.put('/finance-mapping/policy', json=rules).status_code == 200, 'rules are saved by the existing mapping route'
    policies = client.get('/v2/finance/expenses').json()['policies']
    assert len(policies) == 1 and policies[0]['version'] == 1 and policies[0]['rules'] == 1 and policies[0]['note'] == rules['source_note']
    assert client.get('/v2/finance/expenses', params={'since': '2026-02-02', 'until': '2026-02-01'}).status_code == 422


def test_expenses_require_finance_permission(client):
    login(client, 'designer')
    assert client.get('/v2/finance/expenses').status_code == 403


def test_expenses_gross_debits_do_not_disappear_when_same_article_is_reversed(client):
    login(client)
    today = now().date()
    body = ledger(client, [{'article': 'ads', 'amount': '-100'},
                           {'article': 'ads', 'amount': '40', 'reversal': True, 'correction_reason': 'Частичное сторно'},
                           {'article': 'compensation', 'amount': '15'}, {'article': 'revenue', 'amount': '900'}])
    assert client.post('/ledger/import', json=body).status_code == 200
    data = client.get('/v2/finance/expenses', params={'since': str(today), 'until': str(today)}).json()
    summary = data['summary']
    assert Decimal(summary['debits']) == 100
    assert Decimal(summary['credits']) == 55
    assert Decimal(summary['net_expense']) == 45 and Decimal(data['total']) == -45
    assert summary['operations'] == 3 and summary['unmatched'] == 0
    from apps.api.main import app
    from apps.api.security import actor
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'roles': ['head'], 'tenant_id': 'other', 'demo': False}
    other = client.get('/v2/finance/expenses').json()
    assert other['summary']['operations'] == 0 and other['imports'] == [] and other['articles'] == []


def test_expenses_keep_a_fully_reversed_article_distinct_from_an_empty_period(client):
    login(client)
    today = now().date()
    body = ledger(client, [{'article': 'ads', 'amount': '-100'},
                           {'article': 'ads', 'amount': '100', 'reversal': True, 'correction_reason': 'Полное сторно'}])
    assert client.post('/ledger/import', json=body).status_code == 200
    data = client.get('/v2/finance/expenses', params={'since': str(today), 'until': str(today)}).json()
    assert len(data['articles']) == 1 and data['articles'][0]['key'] == 'ads'
    assert Decimal(data['articles'][0]['amount']) == 0
    assert Decimal(data['summary']['debits']) == 100 and Decimal(data['summary']['credits']) == 100
    assert data['summary']['operations'] == 2
