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
    r = client.post(URL, json=payload(**changes))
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
    january = client.get(URL+'?since=2026-01-01&until=2026-01-31').json()
    assert january['count'] == 0
    february = client.get(URL+'?since=2026-02-01&until=2026-02-28').json()
    assert february['count'] == 7


def test_cash_crud_idempotency_cas_rules_and_audit_contains_no_payload(client):
    login(client)
    identity = str(uuid4()); row = create(client, id=identity, counterparty='Synthetic supplier', note='Synthetic note')
    same = client.post(URL, json=payload(id=identity, counterparty='Synthetic supplier', note='Synthetic note'))
    assert same.status_code == 201 and same.json()['version'] == 1
    assert client.post(URL, json=payload(id=identity, amount='1.00')).status_code == 409
    body = payload(id=identity, version=1, counterparty='Synthetic supplier', amount='0.01', create_rule=True)
    edited = client.patch(URL+'/operations/'+identity, json=body)
    assert edited.status_code == 200, edited.text
    assert edited.json()['version'] == 2 and edited.json()['amount'] == '0.01'
    assert client.patch(URL+'/operations/'+identity, json=body).status_code == 409
    assert client.get(URL+'/rules').json()['items'][0]['match_text'] == 'synthetic supplier'
    assert client.delete(URL+'/operations/'+identity+'?version=1').status_code == 409
    assert client.delete(URL+'/operations/'+identity+'?version=2').status_code == 200
    with Session(app.state.engine) as db:
        audit = list(db.scalars(select(Audit).where(Audit.action.like('cash.%'))))
        assert audit
        assert all('Synthetic' not in str(r.detail) and '123.45' not in str(r.detail) for r in audit)


def test_payroll_requires_real_personal_grant_across_rows_edits_attachments(client):
    login(client)
    assert client.post(URL, json=payload(kind='salary', category_code='salary')).status_code == 403
    with Session(app.state.engine) as db:
        for subject in ('demo:head', 'private-owner'):
            db.add(CashPayrollGrant(tenant_id='demo', subject_hash=sha256(subject.encode()).hexdigest(), source_ref='synthetic-owner-request'))
        db.commit()
    assert client.get(URL+'/dictionary').json()['payroll_access'] is False
    app.dependency_overrides[actor] = lambda: {'id': 'private-owner', 'tenant_id': 'demo', 'roles': ['admin'], 'demo': False}
    salary = create(client, kind='salary', category_code='salary', counterparty='Synthetic employee')
    assert 'finance.payroll' in client.get('/me').json()['permissions']
    assert client.get(URL+'?since=2026-02-01&until=2026-02-28').json()['count'] == 1
    # Reclassification cannot disclose earlier payroll versions or their files.
    changed = client.patch(URL+'/operations/'+salary['id'], json=payload(id=salary['id'], version=1, category_code='rent', kind='opex', counterparty=''))
    assert changed.status_code == 200
    app.dependency_overrides.pop(actor)
    assert client.get(URL+'?since=2026-02-01&until=2026-02-28').json()['items'] == []
    assert client.get('/attachments/cash_operation/'+salary['id']).status_code == 404
    assert client.get(URL+'/operations/'+salary['id']+'/history').status_code == 404
    assert client.delete(URL+'/operations/'+salary['id']+'?version=1').status_code == 404
    assert 'salary' not in [c['code'] for c in client.get(URL+'/dictionary').json()['categories']]
    assert 'Synthetic employee' not in client.get('/v2/finance/opex?since=2026-02-01&until=2026-02-28').text


def test_other_tenant_and_readonly_actor_cannot_mutate_or_observe(client):
    login(client); row = create(client)
    login(client, 'analyst')
    assert client.get(URL).status_code == 200
    assert client.post(URL, json=payload()).status_code == 403
    assert client.delete(URL+'/operations/'+row['id']+'?version=1').status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert client.get(URL+'?since=2026-02-01&until=2026-02-28').json()['items'] == []
    assert client.post(URL, json=payload(id=row['id'])).status_code == 404
    assert client.patch(URL+'/operations/'+row['id'], json=payload(version=1)).status_code == 404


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
    result = client.post(URL+'/imports/'+identity+'/apply', json={'version': 1})
    assert result.status_code == 200, result.text
    assert result.json()['created'] == 2 and result.json()['invalid'] == 1
    assert client.post(URL+'/imports/'+identity+'/apply', json={'version': 2}).json()['unchanged']
    assert client.post(URL+'/imports/'+identity+'/apply', json={'version': 1}).status_code == 409
    review = client.get(URL+'?since=2026-02-01&until=2026-02-28&review=true').json()
    assert review['count'] == 0 and review['protected_review_count'] == 1
    matrix = client.get(URL+'/analytics?since=2026-01-01&until=2026-01-31').json()['matrix']
    assert matrix[0]['plan'] == '1.01'
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert client.post(URL+'/imports/'+identity+'/apply', json={'version': 2}).status_code == 404


def test_cashflow_includes_known_unclassified_movements_without_counting_them_as_profit(client):
    login(client)
    assert client.post(URL+'/accounts', json={'code': 'test-bank', 'name': 'Synthetic bank', 'opening_on': '2026-01-01', 'opening_balance': '100.00'}).status_code == 201
    create(client, account='test-bank', amount='12.34', kind='unclassified', category_code='', period='2026-02-01')
    data = client.get(URL+'/analytics?since=2026-02-01&until=2026-02-28').json()
    bank = next(a for a in data['cashflow'] if a['code'] == 'test-bank')
    assert bank['closing'] == '87.66' and bank['months'][0]['payments'] == '12.34'
    assert data['accrual']['count'] == 0 and data['review_count'] == 1


def test_recurring_last_day_and_explicit_settlement_prevent_double_plan(client):
    login(client)
    r = client.post(URL+'/recurring', json={'amount': '10.01', 'account': 'manual', 'category_code': 'rent', 'kind': 'opex',
        'day_of_month': 31, 'starts_on': '2026-02-01', 'ends_on': '2026-03-31', 'note': 'Synthetic recurring'})
    assert r.status_code == 201 and r.json()['created'] == 2, r.text
    feb = client.get(URL+'?since=2026-02-01&until=2026-02-28').json()['items'][0]
    assert feb['paid_on'] == '2026-02-28' and feb['planned']
    actual = create(client, amount='10.01', paid_on='2026-02-28', period='2026-02-01')
    body = {'version': 1, 'actual_id': actual['id'], 'actual_version': 1}
    assert client.post(URL+'/operations/'+feb['id']+'/settle', json=body).status_code == 200
    assert client.post(URL+'/operations/'+feb['id']+'/settle', json=body).status_code == 409


def test_recurring_retry_does_not_duplicate_a_month_and_conflicting_key_is_rejected(client):
    login(client)
    body = {'id': str(uuid4()), 'amount': '10.01', 'account': 'manual', 'category_code': 'rent', 'kind': 'opex',
        'day_of_month': 15, 'starts_on': '2026-01-01', 'ends_on': '2026-02-28', 'note': ''}
    first = client.post(URL+'/recurring', json=body)
    assert first.status_code == 201 and first.json()['created'] == 2
    retry = client.post(URL+'/recurring', json=body)
    assert retry.status_code == 201 and retry.json()['unchanged']
    assert client.post(URL+'/recurring', json={**body, 'amount': '10.02'}).status_code == 409


def test_excel_paste_preserves_decimal_and_reports_unknown_category(client):
    login(client)
    result = client.post(URL+'/paste/preview', json={'text': '03.02.2026\t12,34\tаренда\tSynthetic\tNote\nwrong\t12\tаренда\n04.02.2026\t1.00\tunknown'})
    assert result.status_code == 200
    items = result.json()['items']
    assert items[0]['operation']['amount'] == '12.34' and items[1]['errors'] and items[2]['errors']
    assert client.post(URL+'/paste/preview', json={'text': '03.02.2026\t12,34\tзп'}).status_code == 403


def test_payout_proposals_are_readonly_exact_amount_window_and_confirmation_is_idempotent(client):
    login(client)
    row = create(client, direction='in', category_code='income', kind='marketplace_income', amount='123.45', counterparty='Synthetic РВБ', paid_on='2026-02-03')
    expected = client.post('/payout-reconciliation/expected', json={'amount': '123.45', 'currency': 'RUB', 'reference': 'Synthetic payout',
        'source_ref': 'synthetic-report', 'source_transaction_id': 'synthetic-period', 'source_note': 'Synthetic expected payment',
        'idempotency_key': str(uuid4()), 'channel': 'WB', 'account': 'Synthetic account', 'expected_on': '2026-01-31'})
    assert expected.status_code == 201, expected.text
    proposals = client.get(URL+'/payouts').json()['proposals']
    assert len(proposals) == 1 and proposals[0]['receipt']['id'] == row['id']
    assert client.get('/payout-reconciliation/receipts').json()['items'] == []
    body = {'operation_id': row['id'], 'operation_version': 1, 'expected_id': expected.json()['id'], 'expected_version': 1, 'request_key': str(uuid4())}
    result = client.post(URL+'/payouts/confirm', json=body)
    assert result.status_code == 200, result.text
    assert client.post(URL+'/payouts/confirm', json=body).json()['unchanged']
    assert client.get(URL+'/payouts').json()['proposals'] == []
    receipts = client.get('/payout-reconciliation/receipts').json()['items']
    assert len(receipts) == 1 and receipts[0]['state'] == 'matched'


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
    assert client.put(URL+'/policy', json={'version': 1, 'ads_source': 'marketplace'}).status_code == 403


def test_history_survives_delete_and_is_private(client):
    login(client); row = create(client)
    assert client.delete(URL+'/operations/'+row['id']+'?version=1').status_code == 200
    history = client.get(URL+'/operations/'+row['id']+'/history')
    assert history.status_code == 200
    assert [r['version'] for r in history.json()['items']] == [2, 1]
    assert history.json()['items'][0]['snapshot']['deleted_at']
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert client.get(URL+'/operations/'+row['id']+'/history').status_code == 404


def test_opening_balance_requires_personal_grant_cas_and_private_basis(client):
    login(client); create(client)
    assert client.get(URL+'/accounts/manual').status_code == 403
    assert client.patch(URL+'/accounts/manual', json={'version': 1, 'opening_on': '2026-01-01', 'opening_balance': '10.01', 'note': 'Synthetic basis'}).status_code == 403
    with Session(app.state.engine) as db:
        db.add(CashPayrollGrant(tenant_id='demo', subject_hash=sha256(b'private-owner').hexdigest(), source_ref='synthetic')); db.commit()
    app.dependency_overrides[actor] = lambda: {'id': 'private-owner', 'tenant_id': 'demo', 'roles': ['admin'], 'demo': False}
    assert client.get(URL+'/accounts/manual').json()['opening_verified'] is False
    body = {'version': 1, 'opening_on': '2026-01-01', 'opening_balance': '10.01', 'note': 'Synthetic basis'}
    assert client.patch(URL+'/accounts/manual', json=body).status_code == 200
    assert client.patch(URL+'/accounts/manual', json=body).status_code == 409
    account = client.get(URL+'/accounts/manual').json()
    assert account['version'] == 2 and account['opening_balance'] == '10.01'
    with Session(app.state.engine) as db:
        assert 'Synthetic basis' not in str(list(db.scalars(select(Audit.detail).where(Audit.action == 'cash.account_opening_confirmed'))))


def test_future_payment_is_a_plan_and_unreviewed_plan_does_not_enter_forecast(client):
    from datetime import timedelta
    from apps.api.models import now
    login(client)
    tomorrow = now().date()+timedelta(days=2)
    assert client.post(URL, json=payload(paid_on=str(tomorrow))).status_code == 422
    planned = create(client, paid_on=str(tomorrow), period=str(tomorrow.replace(day=1)), planned=True)
    assert planned['planned'] is True
    assert client.post(URL+'/accounts', json={'code': 'future-bank', 'name': 'Synthetic bank', 'opening_on': str(now().date()), 'opening_balance': '100.00'}).status_code == 201
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo', day=tomorrow, period=tomorrow.replace(day=1), account='future-bank',
            amount=Decimal('20.00'), category='На проверке', kind='opex', category_code='rent', planned=True, review=True,
            created_by='synthetic')); db.commit()
    report = client.get(URL+'/analytics', params={'since':str(now().date()), 'until':str(now().date())}).json()
    account = next(a for a in report['cashflow'] if a['code']=='future-bank')
    assert account['planned_30']=='0.00' and account['forecast']['closing_cash']=='100.00'


def test_unknown_opening_keeps_known_monthly_movements_without_inventing_balances(client):
    login(client); create(client, paid_on='2026-02-03', amount='12.34')
    report = client.get(URL+'/analytics?since=2026-02-01&until=2026-02-28').json()
    manual = next(a for a in report['cashflow'] if a['code']=='manual')
    assert manual['opening'] is None and manual['closing'] is None and manual['forecast'] is None
    assert manual['months'] == [{'period': '2026-02-01', 'income': '0.00', 'payments': '12.34', 'transfers': '0.00', 'opening': None, 'closing': None}]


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
    assert client.get(URL+'/rules/labels').status_code == 403  # article names may be private without a payroll grant
    with Session(app.state.engine) as db:
        db.add(CashPayrollGrant(tenant_id='demo', subject_hash=sha256(b'private-owner').hexdigest(), source_ref='synthetic-owner-request')); db.commit()
    app.dependency_overrides[actor] = lambda: {'id': 'private-owner', 'tenant_id': 'demo', 'roles': ['admin'], 'demo': False}
    assert client.get(URL+'/rules/labels').json()['items'] == [{'label': 'спец вб', 'display_label': 'спец вб', 'direction': 'out', 'count': 2, 'amount': '21.00',
        'source_id': None, 'operations': 2, 'monthly_plans': 0, 'version': 0, 'rule_id': None}]
    r = client.post(URL+'/rules/label', json={'label': 'спец вб', 'category_code': 'services', 'kind': 'opex'})
    assert r.status_code == 200, r.text
    assert r.json()['reclassified'] == 2 and r.json()['match_text'] == 'статья:out:спец вб'
    with Session(app.state.engine) as db:
        rows = list(db.scalars(select(OpexEntry)))
        assert {(r.kind, r.category_code, r.review) for r in rows} == {('opex', 'services', False)}
        batch = service.save_preview(db, user, 'v2', {**empty, 'operations': [statement_operation(4, 'synthetic-v2', amount='12.00', **unknown)]})
        service.apply_import(db, user, batch, batch.version); db.commit()
        latest = db.scalar(select(OpexEntry).where(OpexEntry.amount == Decimal('12.00')))
        assert (latest.kind, latest.category_code, latest.review) == ('opex', 'services', False)
    assert client.post(URL+'/rules/label', json={'label': 'спец вб', 'category_code': 'nope', 'kind': 'opex'}).status_code == 422
