"""General expense journal: exact money, tenant rights, CAS and finance totals."""
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.models import Audit, now
from apps.api.opex_models import OpexEntry
from apps.api.security import actor

URL = '/v2/finance/opex'


def payload(**changes):
    return {'day': '2026-01-15', 'amount': '123.45', 'category': 'Аренда', 'note': 'Офис', **changes}


def create(client, **changes):
    response = client.post(URL, json=payload(**changes))
    assert response.status_code == 200, response.text
    return response.json()


def test_create_exact_decimal_partial_edit_stale_versions_delete_and_audit(client):
    login(client)
    row = create(client, amount='123456789012.78')
    assert row['amount'] == '123456789012.78' and row['version'] == 1 and row['created_by']
    edited = client.patch(URL+'/'+row['id'], json={'version': 1, 'amount': '0.01'})
    assert edited.status_code == 200, edited.text
    assert edited.json()['category'] == 'Аренда' and edited.json()['version'] == 2
    assert edited.json()['amount'] == '0.01'
    for method in ('patch', 'delete'):
        response = (client.patch(URL+'/'+row['id'], json={'version': 1, 'note': 'stale'}) if method == 'patch'
                    else client.delete(URL+'/'+row['id'], params={'version': 1}))
        assert response.status_code == 409 and 'Запись изменили' in response.json()['detail']
    assert client.delete(URL+'/'+row['id'], params={'version': 2}).json()['deleted']
    assert client.patch(URL+'/'+row['id'], json={'version': 3, 'note': 'deleted'}).status_code == 404
    assert client.delete(URL+'/'+row['id'], params={'version': 3}).status_code == 404
    report = client.get(URL, params={'since': '2026-01-01', 'until': '2026-01-31'}).json()
    assert report['count'] == 0 and report['total'] == '0.00' and report['categories'] == []
    with Session(app.state.engine) as db:
        stored = db.get(OpexEntry, row['id'])
        assert stored.deleted_at and stored.version == 3 and stored.amount == Decimal('.01')
        audit = list(db.scalars(select(Audit).where(Audit.action.like('opex.%')).order_by(Audit.created_at)))
        assert [item.action for item in audit] == ['opex.created', 'opex.updated', 'opex.deleted']
        assert audit[0].detail['after']['amount'] == row['amount']
        assert audit[1].detail['before']['amount'] == row['amount']
        assert audit[2].detail['after']['deleted_at']


def test_creation_retry_is_idempotent_and_rejects_different_payload(client):
    login(client)
    identity = str(uuid4())
    first = create(client, id=identity)
    assert create(client, id=identity) == first
    assert client.post(URL, json=payload(id=identity, amount='99.00')).status_code == 409
    with Session(app.state.engine) as db:
        assert len(list(db.scalars(select(Audit).where(Audit.action == 'opex.created')))) == 1


def test_other_tenant_cannot_read_edit_delete_or_reuse_an_identity(client):
    login(client)
    row = create(client)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    report = client.get(URL, params={'since': row['day'], 'until': row['day']}).json()
    assert report['items'] == report['categories'] == report['suggestions'] == [] and report['count'] == 0
    assert client.patch(URL+'/'+row['id'], json={'version': 1, 'amount': '1.00'}).status_code == 404
    assert client.delete(URL+'/'+row['id'], params={'version': 1}).status_code == 404
    assert client.post(URL, json=payload(id=row['id'])).status_code == 404
    assert client.get('/v2/finance/overview?since=2026-01-01&until=2026-01-31').json()['total']['opex'] is None


def test_permissions_are_enforced_on_every_api_operation(client):
    login(client)
    row = create(client)
    login(client, 'analyst')
    assert client.get(URL).status_code == 200
    assert client.post(URL, json=payload()).status_code == 403
    assert client.patch(URL+'/'+row['id'], json={'version': 1, 'amount': '1.00'}).status_code == 403
    assert client.delete(URL+'/'+row['id'], params={'version': 1}).status_code == 403
    login(client, 'designer')
    assert client.get(URL).status_code == 403
    login(client, 'finance')
    assert client.patch(URL+'/'+row['id'], json={'version': 1, 'amount': '2.00'}).status_code == 200


@pytest.mark.parametrize('changes', [
    {'amount': '0'}, {'amount': '-0.01'}, {'amount': '1.001'}, {'amount': 'NaN'}, {'amount': 'Infinity'},
    {'amount': '12345678901234567.89'}, {'category': '  '}, {'category': 'a'*61}, {'note': 'x'*501},
    {'day': 'not-a-date'}, {'tenant_id': 'other'},
])
def test_invalid_expense_is_rejected_without_creating_audit(client, changes):
    login(client)
    assert client.post(URL, json=payload(**changes)).status_code == 422
    with Session(app.state.engine) as db:
        assert db.scalar(select(OpexEntry.id)) is None
        assert db.scalar(select(Audit.id).where(Audit.action.like('opex.%'))) is None


def test_explicit_null_is_not_a_valid_patch_and_labels_are_trimmed(client):
    login(client)
    row = create(client, category='  Аренда  ', note='  Счёт 17  ')
    assert row['category'] == 'Аренда' and row['note'] == 'Счёт 17'
    for field in ('day', 'amount', 'category', 'note'):
        assert client.patch(URL+'/'+row['id'], json={'version': 1, field: None}).status_code == 422


def test_period_boundaries_pagination_category_totals_and_deleted_rows(client):
    login(client)
    with Session(app.state.engine) as db:
        for index in range(202):
            db.add(OpexEntry(tenant_id='demo', id=f'row-{index:03}', day=date(2026, 1, 1) if index < 101 else date(2026, 1, 31),
                             amount=Decimal('.01'), category='Аренда' if index < 101 else 'Сервисы', created_by='fixture'))
        for day, deleted, tenant in [(date(2025, 12, 31), None, 'demo'), (date(2026, 2, 1), None, 'demo'),
                                     (date(2026, 1, 1), now(), 'demo'), (date(2026, 1, 1), None, 'other')]:
            db.add(OpexEntry(tenant_id=tenant, day=day, deleted_at=deleted, amount=Decimal('999.99'), category='Исключено', created_by='fixture'))
        db.commit()
    params = {'since': '2026-01-01', 'until': '2026-01-31'}
    first = client.get(URL, params=params).json()
    assert first['count'] == 202 and first['total'] == '2.02' and first['items'][0]['day'] == '2026-01-31'
    assert first['categories'] == [{'category': 'Аренда', 'amount': '1.01', 'count': 101}, {'category': 'Сервисы', 'amount': '1.01', 'count': 101}]
    pages = [client.get(URL, params={**params, 'offset': offset}).json() for offset in (0, 100, 200)]
    assert [len(page['items']) for page in pages] == [100, 100, 2]
    assert [page['pagination']['has_more'] for page in pages] == [True, True, False]
    assert len({row['id'] for page in pages for row in page['items']}) == 202
    assert all(page['total'] == '2.02' for page in pages)
    assert client.get(URL, params={'since': '2026-02-01', 'until': '2026-01-01'}).status_code == 422
    assert client.get(URL+'?offset=-1').status_code == 422


def finance_fixture(client, cost):
    from test_money_v2 import seed
    from apps.api.models import SKU
    end = date(2026, 1, 31)
    sku = seed([('wb', 'sales', '123', end, 'sale', Decimal('100'), 1, {'forPay': '80.00'})], end-timedelta(days=30), end)
    with Session(app.state.engine) as db:
        db.get(SKU, sku).cost = cost if cost is not None else Decimal(0)
        db.commit()
    return {'since': '2026-01-01', 'until': '2026-01-31'}


def test_finance_subtracts_only_active_expenses_within_inclusive_period(client):
    login(client)
    params = finance_fixture(client, Decimal('20'))
    create(client, day=params['since'], amount='10.11')
    create(client, day=params['until'], amount='20.22', category='Сервисы')
    create(client, day='2025-12-31', amount='999.99')
    create(client, day='2026-02-01', amount='999.99')
    removed = create(client, amount='500.00')
    assert client.delete(URL+'/'+removed['id'], params={'version': 1}).status_code == 200
    result = client.get('/v2/finance/overview', params=params).json()['total']
    assert Decimal(result['profit']) == 60
    assert result['opex_count'] == 2 and result['opex'] == '30.33' and result['profit_after_opex'] == '29.67'


def test_unknown_profit_and_empty_journal_stay_unknown(client):
    login(client)
    params = finance_fixture(client, None)
    report = client.get('/v2/finance/overview', params=params).json()['total']
    assert report['opex_count'] == 0 and report['opex'] is None and report['profit_after_opex'] is None
    create(client)
    report = client.get('/v2/finance/overview', params=params).json()['total']
    assert report['opex'] == '123.45' and report['profit'] is None and report['profit_after_opex'] is None


def test_monthly_average_counts_partial_calendar_months_and_year_boundaries(client):
    login(client)
    create(client, day='2026-01-31', amount='100.01')
    create(client, day='2026-02-01', amount='100.00')
    report = client.get(URL, params={'since': '2026-01-31', 'until': '2026-02-01'}).json()
    assert report['months'] == 2 and report['monthly_average'] == '100.01'
    report = client.get(URL, params={'since': '2025-12-31', 'until': '2026-02-01'}).json()
    assert report['months'] == 3 and report['monthly_average'] == '66.67'
