"""Synthetic cash-ledger contracts. No private spreadsheet rows or identities."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from apps.api.main import app
from apps.api.models import Audit
from apps.api.opex_models import CashImport, CashPayrollGrant, OpexEntry
from apps.api.security import actor
from apps.api.services import cash_ledger as service

URL = '/v2/finance/cash-ledger'


def payload(**changes):
    return {'id': str(uuid4()), 'paid_on': '2026-02-03', 'period': '2026-01-01', 'amount': '123.45',
            'account': 'manual', 'category_code': 'rent', 'kind': 'opex', **changes}


def create(client, **changes):
    r = client.post('/v3/expenses', json=payload(**changes))
    assert r.status_code == 201, r.text
    return r.json()


def test_accrual_month_cash_date_transfers_financing_and_ads(client):
    login(client)
    create(client, amount='100.12')
    create(client, kind='transfer', category_code='transfer', amount='2000.00')
    create(client, kind='financing', category_code='financing', amount='3000.00', direction='in')
    create(client, kind='cogs_payment', category_code='production', amount='4000.00')
    create(client, kind='financial_expense', category_code='interest', amount='5.01')
    create(client, category_code='ads', amount='20.02')
    create(client, amount='500.00', planned=True)
    with Session(app.state.engine) as db:
        totals = service.accrual_totals(db, 'demo', date(2026, 1, 15), date(2026, 1, 20))
        assert {key: totals[key] for key in ('count', 'ads_source', 'opex', 'financial_expense', 'bank_ads')} == {'count': 1, 'ads_source': 'unresolved', 'opex': '100.12', 'financial_expense': '5.01', 'bank_ads': '20.02'}
        assert totals['compatible_window'] is False
        assert service.accrual_totals(db, 'demo', date(2026, 2, 1), date(2026, 2, 28))['count'] == 0
    with Session(app.state.engine) as db:
        payments = list(db.scalars(select(OpexEntry).where(OpexEntry.tenant_id == 'demo')))
        assert len(payments) == 7 and all(row.day.month == 2 and row.period.month == 1 for row in payments)


def test_import_apply_retry_invalid_rows_monthly_plan_and_tenant(client):
    login(client)
    data = {'operations': [], 'issues': [], 'balances': [], 'accounts': [], 'reports': []}
    good = {'paid_on': '2026-02-03', 'period': '2026-01-01', 'account': 'manual', 'amount': '1.01', 'direction': 'out',
            'kind': 'unclassified', 'category_code': '', 'category': '', 'counterparty': '', 'note': '', 'planned': False,
            'review': True, 'source_key': 'a'*64, 'source': {'document': 'synthetic', 'line': 2}, 'issues': []}
    data['operations'] = [good, {**good, 'source_key': 'b'*64, 'paid_on': None, 'issues': [{'code': 'invalid_date'}]},
                          {**good, 'source_key': 'c'*64, 'planned': True, 'paid_on': None, 'issues': [{'code': 'payment_day_unknown'}]}]
    with Session(app.state.engine) as db:
        row = service.save_preview(db, {'tenant_id': 'demo', 'id': 'synthetic'}, 'Synthetic bank', data)
        identity = row.id; db.commit()
    result = client.post('/v3/finance/imports/'+identity+'/apply', json={'version': 1})
    assert result.status_code == 200, result.text
    assert result.json()['created'] == 2 and result.json()['invalid'] == 1
    assert client.post('/v3/finance/imports/'+identity+'/apply', json={'version': 2}).json()['unchanged']
    assert client.post('/v3/finance/imports/'+identity+'/apply', json={'version': 1}).status_code == 409
    from apps.api.opex_models import CashMonthlyPlan
    with Session(app.state.engine) as db:
        row = db.scalar(select(OpexEntry).where(OpexEntry.tenant_id == 'demo', OpexEntry.source_key == 'a'*64))
        assert row.amount == Decimal('1.01') and row.review
        plan = db.scalar(select(CashMonthlyPlan).where(CashMonthlyPlan.tenant_id == 'demo', CashMonthlyPlan.source_key == 'c'*64))
        assert plan.amount == Decimal('1.01') and plan.period == date(2026, 1, 1)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert client.post('/v3/finance/imports/'+identity+'/apply', json={'version': 2}).status_code == 404


def test_bank_advertising_replaces_marketplace_ads_once_and_months_must_match(client):
    from test_opex import finance_fixture
    from apps.api.opex_models import CashPolicy
    login(client); params = finance_fixture(client, Decimal('20'))
    from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job
    from apps.api.models import now
    with Session(app.state.engine) as db:
        account = db.scalar(select(Offer.account_id).where(Offer.tenant_id == 'demo', Offer.external_sku == '123'))
        job = Job(tenant_id='demo', account_id=account, stream_id='synthetic', kind='ads', since=date(2026, 1, 1),
                  until=date(2026, 1, 31), status='done', next_attempt_at=now()); db.add(job); db.flush()
        db.add(Fact(tenant_id='demo', account_id=account, kind='ads', source_id='synthetic-ad', external_sku='123',
            day=date(2026, 1, 31), category='11', amount=Decimal('6.00'), quantity=1, raw={}, payload_hash='0'*64, job_id=job.id)); db.commit()
    create(client, paid_on='2026-02-03', period='2026-01-01', amount='10.00')
    create(client, paid_on='2026-02-03', period='2026-01-01', amount='7.00', category_code='ads')
    base = client.get('/v2/finance/overview', params=params).json()['total']
    assert base['profit_after_opex'] == '44.00' and base['bank_ads'] == '7.00' and base['marketplace_ads'] == '6.00'
    with Session(app.state.engine) as db:
        db.add(CashPolicy(tenant_id='demo', ads_source='bank')); db.commit()
    result = client.get('/v2/finance/overview', params=params).json()['total']
    assert result['profit_after_opex'] == '43.00' and result['ads_source'] == 'bank' and result['ads_adjustment'] == '6.00'
    partial = client.get('/v2/finance/overview?since=2026-01-15&until=2026-01-31').json()['total']
    assert partial['profit_after_opex'] is None and not partial['accrual_compatible_window']


def test_history_survives_delete_and_is_private(client):
    login(client); row = create(client)
    assert client.delete('/v3/expenses/'+row['id']+'?version=1&confirm=true').status_code == 200
    history = client.get('/v3/expenses/'+row['id']+'/history')
    assert history.status_code == 200
    assert [r['version'] for r in history.json()['items']] == [2, 1]
    assert history.json()['items'][0]['snapshot']['deleted_at']
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert client.get('/v3/expenses/'+row['id']+'/history').status_code == 404


def test_changed_source_coordinate_is_a_conflict_not_a_second_payment(client):
    import copy
    login(client)
    operation = {'paid_on': '2026-02-03', 'period': '2026-02-01', 'account': 'manual', 'amount': '1.01', 'direction': 'out',
        'kind': 'opex', 'category_code': 'rent', 'category': 'Аренда', 'counterparty': '', 'note': '', 'planned': False, 'review': False,
        'source_key': 'a'*64, 'source': {'document': 'synthetic', 'sheet': 'CSV', 'line': 2, 'column': 'F', 'account': 'manual', 'hash': 'a'*64}, 'issues': []}
    data = {'operations': [operation], 'issues': [], 'balances': [], 'accounts': [], 'reports': []}
    user = {'tenant_id': 'demo', 'id': 'synthetic', 'roles': ['head']}
    with Session(app.state.engine) as db:
        first = service.save_preview(db, user, 'Synthetic bank', data)
        assert service.apply_import(db, user, first, first.version)['created'] == 1; db.commit()
        corrected = copy.deepcopy(data); corrected['operations'][0].update(amount='2.02', source_key='b'*64)
        corrected['operations'][0]['source']['hash'] = 'b'*64
        second = service.save_preview(db, user, 'Synthetic corrected bank', corrected)
        assert second.snapshot['operations'][0]['issues'][0]['code'] == 'changed_source_row'
        assert service.apply_import(db, user, second, second.version)['created'] == 0
        db.commit()
        assert len(list(db.scalars(select(OpexEntry)))) == 1


def statement_operation(line, document='synthetic-v1', **changes):
    operation = {'paid_on': '2026-02-03', 'period': '2026-02-01', 'account': 'manual', 'amount': '10.00', 'direction': 'out',
        'kind': 'opex', 'category_code': 'rent', 'category': 'Аренда', 'counterparty': '', 'note': '', 'planned': False, 'review': False,
        'source': {'document': document, 'sheet': 'затраты факт', 'line': line, 'column': 'F', 'account': 'manual'}, 'issues': []}
    operation.update(changes)
    operation['source_key'] = sha256(repr((document, line, operation['amount'], operation['paid_on'])).encode()).hexdigest()
    return operation


def test_updated_workbook_with_inserted_rows_and_a_new_identity_imports_only_new_payments(client):
    login(client)
    user = {'tenant_id': 'demo', 'id': 'synthetic', 'roles': ['head']}
    empty = {'issues': [], 'balances': [], 'accounts': [], 'reports': []}
    first = [statement_operation(2), statement_operation(3, amount='20.00'), statement_operation(4, amount='20.00'),
             statement_operation(5, paid_on='2026-02-20', period='2026-02-01', amount='30.00', planned=True)]
    with Session(app.state.engine) as db:
        batch = service.save_preview(db, user, 'v1', {**empty, 'operations': first})
        assert service.apply_import(db, user, batch, batch.version)['created'] == 4; db.commit()
        # New upload: another document identity, a row inserted on top, a third equal payment,
        # a planned payment now appears as factual, and one row lost its date.
        # Neither passage of time nor three indistinguishable payments is proof.
        second = [statement_operation(2, 'synthetic-v2', amount='5.00'), statement_operation(3, 'synthetic-v2'),
                  statement_operation(4, 'synthetic-v2', amount='20.00'), statement_operation(5, 'synthetic-v2', amount='20.00'),
                  statement_operation(6, 'synthetic-v2', amount='20.00'),
                  statement_operation(7, 'synthetic-v2', paid_on='2026-02-20', period='2026-02-01', amount='30.00'),
                  statement_operation(8, 'synthetic-v2', paid_on=None, amount='7.00', issues=[{'code': 'invalid_date'}])]
        batch = service.save_preview(db, user, 'v2', {**empty, 'operations': second})
        summary = service.preview_summary(db, user, batch)
        assert summary['already_imported'] == 2
        assert summary['undated'] == [{'period': '2026-02-01', 'count': 1, 'amount': '7.00'}]
        assert not any(i['problems'][0]['code'] == 'changed_source_row' for i in batch.snapshot['issues'])
        result = service.apply_import(db, user, batch, batch.version)
        assert (result['created'], result['already_imported'], result['settled_plans'], result['invalid']) == (1, 2, 0, 4)
        db.commit()
        rows = list(db.scalars(select(OpexEntry).where(OpexEntry.deleted_at.is_(None))))
        assert sorted(str(r.amount) for r in rows) == ['10.00', '20.00', '20.00', '30.00', '5.00']
        assert sum(r.planned for r in rows) == 1
        totals = service.accrual_totals(db, 'demo', date(2026, 2, 1), date(2026, 2, 28))
        assert totals['pending_import'] == {'amount': '7.00', 'count': 1}
        assert totals['unresolved_out']['count'] >= 1


def test_newer_plan_sheet_replaces_only_its_own_document_and_months(client):
    login(client)
    user = {'tenant_id': 'demo', 'id': 'synthetic', 'roles': ['head']}
    empty = {'issues': [], 'balances': [], 'accounts': [], 'reports': []}
    def plan(document, period, amount):
        return statement_operation(3, document, paid_on=None, period=period, amount=amount, planned=True, review=True,
                                   source={'document': document, 'sheet': 'план затрат', 'line': 3, 'column': period, 'account': 'manual'})
    from apps.api.opex_models import CashMonthlyPlan
    with Session(app.state.engine) as db:
        old = service.save_preview(db, user, 'old plan', {**empty, 'operations': [plan('p1', '2026-03-01', '100.00'), plan('p1', '2033-08-01', '999.00')]})
        service.apply_import(db, user, old, old.version); db.commit()
        new = service.save_preview(db, user, 'new plan', {**empty, 'operations': [plan('p2', '2026-03-01', '150.00')]})
        assert service.apply_import(db, user, new, new.version)['replaced_monthly_plans'] == 0; db.commit()
        assert sorted((str(p.period), str(p.amount)) for p in db.scalars(select(CashMonthlyPlan))) == [('2026-03-01', '100.00'), ('2026-03-01', '150.00'), ('2033-08-01', '999.00')]


def test_label_rule_classifies_existing_and_future_operations_of_a_workbook_article(client, monkeypatch, moscow_instant):
    monkeypatch.setattr(service, 'now', lambda: moscow_instant)
    login(client)
    user = {'tenant_id': 'demo', 'id': 'synthetic', 'roles': ['head']}
    empty = {'issues': [], 'balances': [], 'accounts': [], 'reports': []}
    unknown = dict(kind='unclassified', category_code='', category='спец вб', review=True)
    with Session(app.state.engine) as db:
        # Import the later spelling first. The display spelling comes from the
        # earliest payment date and must be independent of insertion order.
        batch = service.save_preview(db, user, 'v1', {**empty, 'operations': [
            statement_operation(3, paid_on='2026-02-03', amount='11.00', category='Спец ВБ ',
                                kind='unclassified', category_code='', review=True),
            statement_operation(2, paid_on='2026-02-02', **unknown)]})
        service.apply_import(db, user, batch, batch.version); db.commit()
    login(client, 'viewer')
    assert client.get('/v3/finance/rules/unknown').status_code == 403
    with Session(app.state.engine) as db:
        db.add(CashPayrollGrant(tenant_id='demo', subject_hash=sha256(b'private-owner').hexdigest(), source_ref='synthetic-owner-request')); db.commit()
    app.dependency_overrides[actor] = lambda: {'id': 'private-owner', 'tenant_id': 'demo', 'roles': ['admin'], 'demo': False}
    items = client.get('/v3/finance/rules/unknown').json()['items']
    expected = {'label': 'спец вб', 'display_label': 'спец вб', 'direction': 'out', 'count': 2, 'amount': '21.00',
                'source_id': None, 'operations': 2, 'monthly_plans': 0, 'version': 0, 'rule_id': None}
    assert [{key: item[key] for key in expected} for item in items] == [expected]
    r = client.put('/v3/finance/rules', json={'label': 'спец вб', 'category_code': 'services', 'kind': 'opex'})
    assert r.status_code == 200, r.text
    assert r.json()['reclassified'] == 2 and r.json()['match_text'] == 'статья:out:спец вб'
    with Session(app.state.engine) as db:
        rows = list(db.scalars(select(OpexEntry)))
        assert {(r.kind, r.category_code, r.review) for r in rows} == {('opex', 'services', False)}
        batch = service.save_preview(db, user, 'v2', {**empty, 'operations': [statement_operation(4, 'synthetic-v2', amount='12.00', **unknown)]})
        service.apply_import(db, user, batch, batch.version); db.commit()
        latest = db.scalar(select(OpexEntry).where(OpexEntry.amount == Decimal('12.00')))
        assert (latest.kind, latest.category_code, latest.review) == ('opex', 'services', False)
    assert client.put('/v3/finance/rules', json={'label': 'спец вб', 'category_code': 'nope', 'kind': 'opex'}).status_code == 422
