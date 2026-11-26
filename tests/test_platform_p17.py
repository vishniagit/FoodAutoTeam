from tests.xlsx_golden import golden
"""P17: offline contracts, exact legacy reconciliation and real XLSX parsing."""
import base64
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from uuid import uuid4
import pytest
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_platform_api_core import client, engine, populated, offline, user  # noqa: F401
from apps.api.main import app
from apps.api.models import Audit, now
from apps.api.services.marketplace_reports import today as business_today
from apps.api.security import actor
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceJob as Job, MarketplaceFact as Fact


def ready_get(client, path):
    response = client.get(path)
    if response.status_code == 503:
        from apps.api.services import platform_snapshots
        from apps.api.platform_snapshot_models import PlatformReadSnapshot
        assert response.headers['Retry-After'] == '2'
        with Session(app.state.engine) as db:
            pending = [(r.tenant_id, r.kind, r.key) for r in db.scalars(select(PlatformReadSnapshot).where(PlatformReadSnapshot.payload.is_(None)))]
        for key in pending:
            assert platform_snapshots.refresh(app.state.engine, key)
        response = client.get(path)
    return response


@pytest.fixture(autouse=True)
def stored_reports(tmp_path, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'pa1')
    monkeypatch.setenv('MARKETPLACE_REPORTS_DB', str(tmp_path/'legacy.sqlite'))
    monkeypatch.setenv('WB_ACCOUNT_ID', 'one')
    monkeypatch.setenv('OZON_ACCOUNT_ID', 'one')
    monkeypatch.setenv('YANDEX_BUSINESS_ID', 'one')
    monkeypatch.delenv('MARKETPLACE_REPORTS_DATABASE_URL', raising=False)
    for key in ('WB_API_TOKEN', 'OZON_API_KEY', 'YANDEX_API_TOKEN'):
        monkeypatch.delenv(key, raising=False)
    from apps.api.services.marketplace_report_store import connection, engine_for
    engine_for.cache_clear()
    with connection():
        pass


@pytest.fixture
def sales_history(populated, engine):
    with Session(engine) as db:
        for provider in ('wb', 'ozon'):
            for month, end in [(9, 30), (10, 31)]:
                job = Job(tenant_id='pa1', account_id=provider, stream_id=provider+'-sales', kind='sales',
                    status='done', since=date(2026, month, 1), until=date(2026, month, end), next_attempt_at=now())
                db.add(job); db.flush()
                for n, category, amount, units in [(1, 'sale', '123.45', 3), (2, 'return', '12.34', 1)]:
                    db.add(Fact(tenant_id='pa1', account_id=provider, kind='sales', source_id=f'{month}:{n}',
                        external_sku='1', day=date(2026, month, 5), category=category, amount=Decimal(amount), quantity=units,
                        raw={}, payload_hash='0'*64, job_id=job.id))
        db.commit()


def workbook(response):
    assert response.status_code == 200, response.text
    return load_workbook(BytesIO(base64.b64decode(response.json()['content_base64'])))


@pytest.mark.parametrize('month,end', [(9, 30), (10, 31)])
@pytest.mark.parametrize('breakdown', ['sku', 'category', 'day'])
def test_marketplaces_matches_legacy_to_cent(client, sales_history, month, end, breakdown):
    old = client.get('/marketplace-reports', params={'since':f'2026-{month:02d}-01', 'until':f'2026-{month:02d}-{end}'}).json()
    new = client.get('/v3/sales/marketplaces', params={'period':f'2026-{month:02d}', 'breakdown':breakdown})
    assert new.status_code == 200, new.text
    for provider in ('wb', 'ozon'):
        before = next(r['report'] for r in old['sources'] if r['provider'] == provider)
        after = next(r for r in new.json()['sources'] if r['provider'] == provider)
        assert after['totals'] == before['totals']
        for metric in ('sales_amount', 'returns_amount', 'net_amount'):
            assert sum(Decimal(r[metric]) for r in after['rows']) == Decimal(before['totals'][metric])
    assert 'secret' not in new.text


def test_marketplaces_days_and_comparison_period(client, sales_history):
    """H18: days for the chart in any breakdown; the comparison period reads the same store."""
    data = client.get('/v3/sales/marketplaces', params={'period': '2026-10', 'breakdown': 'sku', 'provider': 'wb'}).json()
    assert data['previous'] is None
    [wb] = data['sources']
    assert wb['daily'] == [{'day': '2026-10-05', 'sales_quantity': 3, 'returns_quantity': 1,
                            'sales_amount': '123.45', 'returns_amount': '12.34', 'net_amount': '111.11'}]
    data = client.get('/v3/sales/marketplaces', params={'period': '2026-10', 'compare': 'previous_period'}).json()
    assert data['previous']['period'] == {'since': '2026-09-01', 'until': '2026-09-30'}
    previous = {s['provider']: s for s in data['previous']['sources']}
    assert previous['wb']['totals']['net_amount'] == '111.11' and previous['wb']['returns_share'] == '33'
    assert previous['wb']['daily'][0]['day'] == '2026-09-05'
    assert 'rows' not in previous['wb']
    assert previous['ozon']['complete'] and set(previous) >= {'wb', 'ozon'}
    year = client.get('/v3/sales/marketplaces', params={'period': '2026-10', 'compare': 'previous_year'}).json()
    assert year['previous']['period'] == {'since': '2025-10-01', 'until': '2025-10-31'}
    assert all(s['totals'] is None and s['reason'] for s in year['previous']['sources'])


@pytest.mark.parametrize('endpoint', ['marketplaces', 'signals', 'competition', 'decisions', 'focus'])
@pytest.mark.parametrize('role,status', [('head', 200), ('marketplace_manager', 200), ('designer', 403)])
def test_read_permissions_and_empty(client, endpoint, role, status):
    app.dependency_overrides[actor] = lambda: user(role)
    response = client.get('/v3/sales/'+endpoint, params={'period':'2026-10'})
    assert response.status_code == status, response.text


def test_missing_reports_and_invalid_periods(client):
    assert client.get('/v3/sales/decisions?offset=25').json()['offset'] == 25
    data = client.get('/v3/sales/marketplaces?period=2026-10').json()
    assert all(s['totals'] is None and s['reason'] and not s['complete'] for s in data['sources'])
    assert client.get('/v3/sales/marketplaces?period=90d').status_code == 422
    assert ready_get(client, '/v3/sales/signals?period=90d').status_code == 422
    app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.get('/v3/sales/marketplaces?period=2026-10').status_code == 403


@pytest.mark.parametrize('tab', ['overview', 'trends', 'abc', 'geo', 'funnel', 'prices', 'ads', 'signals', 'marketplaces', 'competition'])
def test_every_sales_export_opens_and_conditions(client, sales_history, tab, engine):
    book = golden(client.post('/v3/sales/export', json={'tab':tab, 'period':'2026-10', 'provider':'wb'}), engine, 'platform.sales.exported')
    assert 'Условия выгрузки' in book.sheetnames
    conditions = dict(book['Условия выгрузки'].values)
    assert conditions['Автор'] == 'Менеджер'
    assert isinstance(conditions['Период с'], datetime)
    assert len(book.sheetnames) >= 2
    if tab == 'marketplaces':
        rows = list(book['WB'].values)
        assert Decimal(str(rows[1][-1])) == Decimal('111.11')
        assert book['WB']['H2'].data_type == 'n' and '₽' in book['WB']['H2'].number_format
    if tab == 'overview':
        assert book['Сводка']['A2'].value == 3100.31
    if tab == 'abc':
        assert book['ABC']['C2'].data_type == 'n'
    assert book['Условия выгрузки']['B2'].data_type == 's'


@pytest.mark.parametrize('tab', ['overview', 'prices', 'signals', 'marketplaces'])
def test_export_does_not_expand_role(client, populated, tab):
    app.dependency_overrides[actor] = lambda: user('designer')
    assert client.post('/v3/sales/export', json={'tab':tab, 'period':'2026-10'}).status_code == 403
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    book = workbook(client.post('/v3/sales/export', json={'tab':tab, 'period':'2026-10'}))
    assert '3100.31' not in str([list(ws.values) for ws in book])


def test_sync_queues_only_idempotent_and_tenant_bound(client, engine):
    body = {'since':'2026-10-01', 'until':'2026-10-31', 'provider':'wb'}
    first = client.post('/v3/sales/marketplaces/sync', json=body)
    assert first.status_code == 202, first.text
    second = client.post('/v3/sales/marketplaces/sync', json=body)
    assert second.json()['id'] == first.json()['id']
    assert client.get('/v3/sales/marketplaces/jobs/'+first.json()['id']).status_code == 200
    with Session(engine) as db:
        jobs = list(db.scalars(select(Job)))
        assert len(jobs) == 1 and jobs[0].status == 'queued' and jobs[0].pages == 0
        assert db.scalar(select(Audit).where(Audit.action == 'marketplace_report.sync_requested'))
    app.dependency_overrides[actor] = lambda: user('product_manager')
    assert client.post('/v3/sales/marketplaces/sync', json=body).status_code == 403
    app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.get('/v3/sales/marketplaces/jobs/'+first.json()['id']).status_code == 403


def query_body(**changes):
    return dict(metrics=['revenue', 'units'], dimensions=['provider'], period={'since':'2026-10-01','until':'2026-10-31'}, **changes)


def test_report_and_dashboard_all_widgets_acl_and_comparison(client, populated, engine):
    body = query_body(compare='previous_period')
    result = client.post('/v3/reports/query', json=body).json()
    book = golden(client.post('/v3/reports/export', json=body), engine, 'platform.report.exported')
    assert book['Отчёт']['B2'].value == float(result['rows'][0]['metrics']['revenue']['value'])
    assert any('предыдущий период' in str(v) for v in next(book['Отчёт'].values))
    saved = client.post('/v3/reports', json={'name':'=SUM(A1)', 'query':body}).json()
    book = golden(client.post('/v3/reports/'+saved['id']+'/export'), engine, 'platform.report.exported')
    assert len(book.sheetnames) == 2
    dash = client.post('/v3/dashboards', json={'name':'Дашборд', 'widgets':[{'report_id':saved['id']}, {'report_id':saved['id']}]}).json()
    book = golden(client.post('/v3/dashboards/'+dash['id']+'/export'), engine, 'platform.dashboard.exported')
    assert len(book.sheetnames) == 3
    app.dependency_overrides[actor] = lambda: user(identity='stranger')
    assert client.post('/v3/reports/'+saved['id']+'/export').status_code == 403
    assert client.post('/v3/dashboards/'+dash['id']+'/export').status_code == 403
    app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.post('/v3/reports/'+saved['id']+'/export').status_code == 404


def test_xlsx_formula_injection_missing_values_and_dates(client, sales_history, engine):
    from apps.api.services.platform_exports import sheet, workbook as new_book
    book = new_book()
    ws = sheet(book, 'Данные', [{'name':'=HYPERLINK("bad")', 'price':{'value':None, 'complete':False, 'reason':'нет данных: закрыто'},
        'day':'2026-10-01'}], ['name','price','day'])
    assert ws['A2'].data_type == 's'
    assert ws['B2'].value == 'нет данных: закрыто'
    assert isinstance(ws['C2'].value, date)
    reserved = sheet(book, 'Условия выгрузки', [{'name':'обычный текст'}], ['name'], {'name':'=HYPERLINK("bad")'})
    assert reserved.title != 'Условия выгрузки'
    assert reserved['A1'].data_type == 's'
    reserved = sheet(book, 'Условия выгрузки', [{'parameter':'текст', 'value':'значение'}], ['parameter','value'])
    assert reserved.title != 'Условия выгрузки'


def test_decision_lifecycle_reuses_core_cas_idempotence_and_audit(client, sales_history, engine):
    data = ready_get(client, '/v3/sales/signals?period=2026-10&provider=wb').json()
    item = next(i for i in data['items'] if i['can_create'])
    body = dict(request_key=str(uuid4()), offer_id=item['offer_id'], kind='price', since=data['since'], until=data['until'],
        source_hash=item['source_hash'], note='Проверить цену по сигналу', due_on=str(business_today()))
    first = client.post('/v3/sales/decisions', json=body)
    assert first.status_code == 201, first.text
    task = client.get('/v3/tasks/'+first.json()['task_id'])
    assert task.status_code == 200, task.text
    assert task.json()['checklist'][0]['key'] == ''
    assert client.post('/v3/sales/decisions', json=body).json()['id'] == first.json()['id']
    detail = client.get('/v3/sales/decisions/'+first.json()['id'])
    assert detail.status_code == 200
    event = dict(request_key=str(uuid4()), revision=1, action='cancel', note='Отклонено после проверки', source_ref='Локальный документ')
    response = client.post('/v3/sales/decisions/'+first.json()['id']+'/events', json=event)
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'cancelled'
    assert client.post('/v3/sales/decisions/'+first.json()['id']+'/events', json=event).status_code == 200
    event['request_key'] = str(uuid4())
    assert client.post('/v3/sales/decisions/'+first.json()['id']+'/events', json=event).status_code == 409
    with Session(engine) as db:
        assert db.scalar(select(Audit).where(Audit.action == 'sales.decision_cancelled'))
    app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.get('/v3/sales/decisions/'+first.json()['id']).status_code == 404


def test_reject_signal_atomically_and_replay(client, sales_history):
    data = ready_get(client, '/v3/sales/signals?period=2026-10&provider=wb').json()
    item = next(i for i in data['items'] if i['can_create'])
    body = dict(request_key=str(uuid4()), offer_id=item['offer_id'], kind='price', since=data['since'], until=data['until'],
        source_hash=item['source_hash'], note='Отклонить: цена проверена', due_on=str(business_today()))
    first = client.post('/v3/sales/decisions/reject', json=body)
    assert first.status_code == 201, first.text
    assert first.json()['status'] == 'cancelled' and first.json()['revision'] == 2
    assert client.post('/v3/sales/decisions/reject', json=body).json()['id'] == first.json()['id']


def test_competitor_history_is_read_only_and_tenant_bound(client, populated, engine):
    from apps.api.competition_models import CompetitionWatch, CompetitionObservation
    with Session(engine) as db:
        db.add(CompetitionWatch(id='watch', source_key='p17-watch', tenant_id='pa1', offer_id='offer-wb', provider='wb', seller='Конкурент',
            url='https://example.invalid/item', region='Москва', unit='piece', own_quantity=1, rival_quantity=1, enabled=True))
        db.add(CompetitionObservation(tenant_id='pa1', watch_id='watch', request_key='P17-observe', observed_at=now(),
            price=Decimal('90.01'), own_price=Decimal('99.99'), available=True, condition='regular', note='Сохранённый снимок', actor='person'))
        db.commit()
    response = client.get('/v3/sales/competition/watch/history')
    assert response.status_code == 200, response.text
    assert response.json()['items'][0]['price'] == '90.01'
    app.dependency_overrides[actor] = lambda: user('designer')
    assert client.get('/v3/sales/competition/watch/history').status_code == 403
    app.dependency_overrides[actor] = lambda: user(tenant='other')
    assert client.get('/v3/sales/competition/watch/history').status_code == 404


@pytest.mark.parametrize('path', ['/v3/sales/marketplaces/jobs/missing', '/v3/sales/competition/missing/history', '/v3/sales/decisions/missing'])
def test_missing_objects(client, path):
    assert client.get(path).status_code == 404


def test_marketplace_search_sort_share_and_export_match(client, sales_history, engine):
    with Session(engine) as db:
        job = db.scalar(select(Job).where(Job.account_id == 'wb', Job.kind == 'sales', Job.since == date(2026, 10, 1)))
        for key, kind, amount, quantity in [('extra-sale', 'sale', '45.00', 4), ('extra-return', 'return', '2.80', 2)]:
            db.add(Fact(tenant_id='pa1', account_id='wb', kind='sales', source_id=key, external_sku='2',
                day=date(2026, 10, 5), category=kind, amount=Decimal(amount), quantity=quantity, raw={}, payload_hash='a'*64, job_id=job.id))
        db.commit()
    sorted_rows = client.get('/v3/sales/marketplaces?period=2026-10&provider=wb&sort=returns_share').json()['sources'][0]['rows']
    assert [r['key'] for r in sorted_rows] == ['2', '1']
    assert sorted_rows[0]['returns_share'] == '50'
    selected = client.get('/v3/sales/marketplaces?period=2026-10&provider=wb&q=2').json()['sources'][0]
    assert [r['key'] for r in selected['rows']] == ['2']
    book = workbook(client.post('/v3/sales/export', json={'tab':'marketplaces', 'period':'2026-10', 'provider':'wb', 'q':'2', 'sort':'returns_share'}))
    assert book['WB']['A1'].value == 'Название' and book['WB']['B2'].value == '2'
    assert Decimal(str(list(book['WB'].values)[1][-1])) == Decimal(selected['rows'][0]['net_amount'])
    assert dict(book['Условия выгрузки'].values)['Поиск'] == '2'
    assert client.get('/v3/sales/marketplaces?period=2026-10&sort=invalid').status_code == 422


def test_full_weekly_focus_reuses_all_legacy_cards_and_gates_finance(client, populated):
    response = ready_get(client, '/v3/sales/focus')
    assert response.status_code == 200, response.text
    assert {r['key'] for r in response.json()['items']} == {'month','leaders','price','funnel','wb','stuck','turnover','ozon-fees','trends','channels'}
    assert 'secret' not in response.text
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    response = ready_get(client, '/v3/sales/focus')
    assert response.status_code == 200, response.text
    assert 'ozon-fees' not in {r['key'] for r in response.json()['items']}


def test_report_export_preserves_partial_known_values_separately(client, populated, engine):
    from apps.api.report_models import FactSKUDay, BITS
    with Session(engine) as db:
        row = db.scalar(select(FactSKUDay).where(FactSKUDay.provider == 'wb', FactSKUDay.grain == 'provider', FactSKUDay.day == date(2026, 10, 1)))
        row.complete_mask &= ~BITS['revenue']
        db.commit()
    query = query_body()
    result = client.post('/v3/reports/query', json=query).json()
    metric = next(r['metrics']['revenue'] for r in result['rows'] if r['dimensions']['provider'] == 'wb')
    assert metric['value'] is None and metric['known_value'] is not None
    book = workbook(client.post('/v3/reports/export', json=query))
    rows = list(book['Отчёт'].values)
    known_column = next(i for i, name in enumerate(rows[0]) if 'известная часть' in name)
    row = next(r for r in rows[1:] if r[0] == 'WB')
    assert isinstance(row[1], str)  # Main metric remains unknown, never a partial zero.
    assert Decimal(str(row[known_column])) == Decimal(metric['known_value'])
    assert '₽' in book['Отчёт'].cell(2, known_column+1).number_format
