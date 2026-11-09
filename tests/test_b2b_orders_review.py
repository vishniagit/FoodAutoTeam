"""Independent review of order limits, redaction and shared-source allocation."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_api import client as client
from test_b2b_orders import ROOT, confirmed, create, dispatch, event, orders as orders, payment
from test_b2b_orders_postgres import USER, create as native_create, event as native_event, setup
from test_postgres import postgres as postgres

from apps.api.calculation_models import CalculationRecord as Record
from apps.api.main import app as main_app
from apps.api.opex_models import OpexEntry
from apps.api.services import b2b_orders as service
from apps.api.workspace_models import InventoryIssue


@pytest.mark.parametrize('changes', [
    {'quantity': True}, {'quantity': 1.0}, {'quantity': 0}, {'quantity': 1000001},
    {'unit_price': True}, {'unit_price': 0.1}, {'unit_price': '0'},
    {'unit_price': '0.001'}, {'unit_price': 'NaN'}, {'unit_price': 'Infinity'},
    {'unit_price': '1000000000.01'},
])
def test_review_line_rejects_inexact_unbounded_or_nonfinite_values(changes):
    with pytest.raises(ValidationError):
        service.LineInput.model_validate({'sku_id': 'synthetic', 'sku_version': 1,
                                         'quantity': 1, 'unit_price': '0.01', **changes})


def test_review_repeat_rechecks_payment_source_after_completion(orders):
    api, _, ids = orders
    order, body = create(api, ids)
    response, _ = event(api, order, 'confirm')
    assert response.status_code == 200, response.text
    order, _ = dispatch(api, response.json(), ids, 10)
    response, _ = payment(api, order, ids)
    assert response.status_code == 200, response.text
    response, _ = event(api, response.json(), 'complete')
    assert response.status_code == 200, response.text
    completed = response.json()

    with Session(main_app.state.engine) as db:
        source = db.get(OpexEntry, ids['cash'])
        source.amount = Decimal('999.99')
        source.version += 1
        db.commit()
    actual = api.get(ROOT + '/' + completed['id']).json()
    assert actual['status'] == 'completed' and not actual['summary']['complete']

    body.update(request_key=str(uuid4()), reference='REVIEW-REPEAT', repeat_of=completed['id'])
    response = api.post(ROOT, json=body)
    # The previous implementation checked only the stored completed status.
    # An edited incoming operation must invalidate its use as repeat evidence.
    assert response.status_code == 409, response.text


def test_review_customer_order_responses_omit_private_cash_and_costs(orders):
    api, user, ids = orders
    secrets = ['REVIEW-PRIVATE-ACCOUNT', 'REVIEW-PRIVATE-COUNTERPARTY', 'REVIEW-PRIVATE-BANK-NOTE']
    with Session(main_app.state.engine) as db:
        source = db.get(OpexEntry, ids['cash'])
        source.account, source.counterparty, source.note = secrets
        source.version += 1
        db.commit()
    order = confirmed(api, ids)
    order, _ = dispatch(api, order, ids)
    response, _ = payment(api, order, ids)
    assert response.status_code == 200, response.text
    user['roles'] = ['marketplace_manager']
    for path in (ROOT, ROOT + '/' + order['id']):
        response = api.get(path)
        assert response.status_code == 200, response.text
        assert all(value not in response.text for value in secrets)
        assert 'unit_cost' not in response.text and '"cogs"' not in response.text
        assert '"contribution"' not in response.text


def test_review_native_shared_inventory_issue_has_one_allocation(postgres):
    ids = setup(postgres)
    with Session(postgres) as db:
        issue = InventoryIssue(tenant_id='one', reference='REVIEW-SHARED-ISSUE',
            sku_id=ids['sku'], quantity=1, purpose='Synthetic shared source',
            allocations=[], actor='synthetic-review')
        db.add(issue)
        db.commit()
        issue_id = issue.id
    candidates = [native_create(postgres, ids, 'REVIEW-NATIVE-' + str(i)) for i in (1, 2)]
    candidates = [native_event(postgres, order, 'confirm') for order in candidates]
    with Session(postgres) as db:
        source = service.issue_options(db, USER, ids['sku'])['items'][0]

    def allocate(order):
        return native_event(postgres, order, 'shipment', sku_id=ids['sku'], quantity=1,
            inventory_issue_id=issue_id, source_hash=source['source_hash'])

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(allocate, candidates))
    assert sum(result == 422 for result in results) == 1
    with Session(postgres) as db:
        items = service.listing(db, USER)['items']
        assert sum(row['lines'][0]['shipped_quantity'] for row in items) == 1
        assert db.scalar(select(func.count()).select_from(Record).where(
            Record.tenant_id == USER['tenant_id'], Record.snapshot['action'].as_string() == 'shipment')) == 1
