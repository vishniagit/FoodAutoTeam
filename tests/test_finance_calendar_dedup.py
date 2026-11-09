"""Cash projections deduplicate explicit obligations, never amounts or labels."""
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.opex_models import OpexEntry
from apps.api.security import actor
from apps.api.services import finance_management, order_payments
from apps.api.workspace_models import CashEntry, PurchaseOrder
from test_api import client


@pytest.fixture
def calendar(client, monkeypatch):
    user = {'id': 'calendar-review', 'tenant_id': 'calendar-review', 'roles': ['head'], 'demo': True}
    app.dependency_overrides[actor] = lambda: user
    monkeypatch.setattr(order_payments, 'now', lambda: datetime(2026, 11, 5, 12, tzinfo=timezone.utc))
    with Session(app.state.engine) as db:
        db.add(PurchaseOrder(id='calendar-order', tenant_id=user['tenant_id'], supplier_id='supplier',
            sku_id='sku', quantity=2, unit_cost=Decimal('50.00'), expected_on=date(2026, 11, 16),
            status='approved', approved_by='head', version=1))
        db.add(CashEntry(id='calendar-legacy', tenant_id=user['tenant_id'], day=date(2026, 11, 4),
            label='Explicit old cash projection', amount=Decimal('-40.00'), actual=False))
        db.commit()
    return client, user


def action(version, **changes):
    return {'version': version, 'order_version': 1, 'idempotency_key': str(uuid4()),
        'source_ref': 'Declared supplier terms', 'source_note': 'Reviewed source document', **changes}


def supplier_plan(calendar, *, linked=False, ready=True):
    client, _ = calendar
    stage = {'stage_id': 'advance', 'label': 'Advance', 'due_on': '2026-11-04', 'amount': '40.00'}
    if linked:
        with Session(app.state.engine) as db:
            source = db.get(CashEntry, 'calendar-legacy')
            stage.update(cash_entry_id=source.id,
                cash_source_hash=order_payments.digest(order_payments.cash_snapshot(source)))
    else:
        # An unrelated old projection must not accidentally alter these tests.
        with Session(app.state.engine) as db:
            db.get(CashEntry, 'calendar-legacy').actual = True
            db.commit()
    response = client.put('/order-payments/orders/calendar-order/terms', json=action(0, stages=[stage,
        {'stage_id': 'balance', 'label': 'Balance', 'due_on': '2026-11-16', 'amount': '60.00'}]))
    assert response.status_code == 200, response.text
    if ready:
        response = client.post('/order-payments/orders/calendar-order/confirm', json=action(1))
        assert response.status_code == 200, response.text
    return response.json()


def cash(calendar, identity, amount, *, planned=True, kind='cogs_payment', linked=True,
         paid_on=date(2026, 11, 4), direction='out', **changes):
    _, user = calendar
    with Session(app.state.engine) as db:
        db.add(OpexEntry(id=identity, tenant_id=user['tenant_id'], day=paid_on,
            period=paid_on.replace(day=1), amount=Decimal(amount), category='Same display label',
            counterparty='PRIVATE-NAME' if kind == 'salary' else 'Supplier', created_by=user['id'],
            planned=planned, kind=kind, category_code='salary' if kind == 'salary' else 'goods',
            direction=direction, links={'purchase_order_id': 'calendar-order'} if linked else {}, **changes))
        db.commit()


def report(calendar):
    response = calendar[0].get('/v2/finance/management/cash-calendar?since=2026-11-02')
    assert response.status_code == 200, response.text
    return response.json()


def entries(data):
    return [row for week in data['weeks'] for row in week['entries']]


def outgoing(data):
    return sum((Decimal(week['outgoing']) for week in data['weeks']), Decimal(0))


def test_ready_supplier_schedule_replaces_only_explicit_goods_cash_projection(calendar):
    supplier_plan(calendar)
    cash(calendar, 'same-obligation', '100.00')
    cash(calendar, 'unrelated-identical-amount', '100.00', linked=False)
    cash(calendar, 'delivery-cost', '15.00', kind='opex')
    cash(calendar, 'linked-income', '12.00', direction='in')
    data = report(calendar)
    assert outgoing(data) == Decimal('215.00')
    identities = {row['id'] for row in entries(data)}
    assert 'cash-plan:same-obligation' not in identities
    assert {'cash-plan:unrelated-identical-amount', 'cash-plan:delivery-cost', 'cash-plan:linked-income'} <= identities


@pytest.mark.parametrize('state', ['draft', 'cancelled', 'stale_order', 'stale_cash'])
def test_unverified_supplier_schedule_never_hides_explicit_ledger_plan(calendar, state):
    supplier_plan(calendar, linked=state == 'stale_cash', ready=state != 'draft')
    if state == 'cancelled':
        response = calendar[0].post('/order-payments/orders/calendar-order/cancel', json=action(2))
        assert response.status_code == 200, response.text
    elif state in ('stale_order', 'stale_cash'):
        with Session(app.state.engine) as db:
            if state == 'stale_order':
                db.get(PurchaseOrder, 'calendar-order').version += 1
            else:
                db.get(CashEntry, 'calendar-legacy').label = 'Changed after confirmation'
            db.commit()
    cash(calendar, 'preserved-plan', '100.00')
    data = report(calendar)
    assert 'cash-plan:preserved-plan' in {row['id'] for row in entries(data)}
    if state.startswith('stale'):
        assert 'supplier_sources' in {warning['code'] for warning in data['warnings']}


def test_fully_paid_ready_schedule_does_not_resurrect_old_goods_plan(calendar):
    supplier_plan(calendar)
    for version, stage, amount in [(2, 'advance', '40.00'), (3, 'balance', '60.00')]:
        response = calendar[0].post('/order-payments/orders/calendar-order/payments',
            json=action(version, stage_id=stage, amount=amount, paid_on='2026-11-04'))
        assert response.status_code == 200, response.text
    cash(calendar, 'outdated-cash-plan', '100.00')
    assert outgoing(report(calendar)) == 0


def test_newly_ready_plan_cannot_hide_cash_before_its_schedule_was_read(calendar, monkeypatch):
    supplier_plan(calendar, ready=False)
    cash(calendar, 'cash-during-confirmation', '100.00')
    original = order_payments.calendar

    def confirm_after_schedule_read(db, user, start):
        result = original(db, user, start)
        order_payments.save(db, user, 'calendar-order', order_payments.ActionInput(**action(1)), 'confirm')
        return result

    monkeypatch.setattr(order_payments, 'calendar', confirm_after_schedule_read)
    data = report(calendar)
    assert outgoing(data) == Decimal('100.00')
    assert 'cash-plan:cash-during-confirmation' in {row['id'] for row in entries(data)}
    assert any(warning['code'] == 'supplier_sources' for warning in data['warnings'])


def test_explicit_old_cash_link_and_bank_advance_do_not_double_supplier_schedule(calendar):
    supplier_plan(calendar, linked=True)
    # An advance before the visible window reduces the unpaid supplier obligation.
    cash(calendar, 'bank-advance', '40.00', planned=False, paid_on=date(2026, 10, 30))
    data = report(calendar)
    assert outgoing(data) == Decimal('60.00')
    assert all(row['source'] != 'legacy_cash_plan' for row in entries(data))


@pytest.mark.parametrize('kind', ['opex', 'salary'])
def test_other_costs_linked_to_order_do_not_settle_goods_obligation(calendar, kind):
    supplier_plan(calendar)
    cash(calendar, 'bank-goods-advance', '20.00', planned=False, paid_on=date(2026, 10, 30))
    cash(calendar, 'other-cost', '15.00', planned=False, kind=kind)
    data = report(calendar)
    assert outgoing(data) == Decimal('95.00')
    if kind == 'salary':
        assert 'PRIVATE-NAME' not in str(data) and 'other-cost' not in str(data)
        assert any(row['source'] == 'private_aggregate' and row['amount'] == '15.00' for row in entries(data))


def test_unlinked_bank_amount_is_not_guessed_as_supplier_payment(calendar):
    supplier_plan(calendar)
    cash(calendar, 'unrelated-bank', '40.00', planned=False, linked=False)
    assert outgoing(report(calendar)) == Decimal('140.00')


def test_unknown_marketplace_payout_date_stays_out_of_weekly_balance(calendar, monkeypatch):
    with Session(app.state.engine) as db:
        db.get(CashEntry, 'calendar-legacy').actual = True
        db.commit()
    monkeypatch.setattr(finance_management.payout_register_v2, 'listing', lambda db, user: {'items': [{
        'key': 'marketplace-period', 'channel': 'Marketplace', 'since': '2026-10-01', 'until': '2026-10-31',
        'amount': '1000.00', 'report_amount': '1000.00', 'received': '250.00', 'complete': True}]})
    data = report(calendar)
    assert data['unscheduled'][0]['amount'] == '750.00'
    assert all(week['income'] == '0.00' for week in data['weeks'])
    assert all(row['source'] != 'marketplace_payout' for row in entries(data))
