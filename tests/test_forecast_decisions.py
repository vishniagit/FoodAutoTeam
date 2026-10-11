from copy import deepcopy
from datetime import timedelta
import pytest
from sqlalchemy.orm import Session
from apps.api.domains.forecast_decisions import router
from apps.api.forecast_models import ForecastDecision
from apps.api.models import SKU, now
from apps.api.workspace_models import SalesDay
from test_planning import planning, sales, BODY


@pytest.fixture
def saved(planning):
    c, engine, identity = planning
    c.app.include_router(router)
    return c, engine, identity


def create(saved, **overrides):
    c, _, _ = saved
    result = c.post('/forecast-decisions', json={**BODY, 'title': 'Forecast snapshot', **overrides})
    assert result.status_code == 201, result.text
    return result.json()


def test_snapshot_replays_after_live_inputs_change(saved):
    c, engine, _ = saved
    sales(engine, [3]*30)
    row = create(saved, season='1.125', manual_daily='3.777', correction_reason='Promotion planned')
    assert c.get(f"/forecast-decisions/{row['id']}/replay").json()['matches']
    before = deepcopy(row['result_snapshot'])
    with Session(engine) as db:
        db.get(SKU, 'one').stock = 500
        for sale in db.query(SalesDay).filter_by(tenant_id='one'): sale.units = 90
        db.commit()
    assert c.get(f"/forecast-decisions/{row['id']}/replay").json()['matches']
    stored = c.get('/forecast-decisions').json()[0]
    assert stored['result_snapshot'] == before and stored['input_snapshot']['sku']['stock'] == 5


def test_adjusted_quantity_requires_reason_and_keeps_frozen_inputs(saved):
    c, engine, _ = saved
    sales(engine, [3]*30)
    row = create(saved)
    path = f"/forecast-decisions/{row['id']}/decision"
    assert c.post(path, json={'version': 1, 'action': 'approve', 'quantity': 45}).status_code == 422
    result = c.post(path, json={'version': 1, 'action': 'approve', 'quantity': 45, 'reason': 'Planned promotion'})
    assert result.status_code == 200, result.text
    changed = result.json()
    assert changed['selected_quantity'] == 45 and changed['version'] == 2
    assert changed['input_snapshot'] == row['input_snapshot'] and changed['result_snapshot'] == row['result_snapshot']
    assert c.post(path, json={'version': 2, 'action': 'reject', 'reason': 'Changed mind'}).status_code == 422
    assert not changed['external_writes']


def test_defer_then_stale_cas_and_reject_history(saved):
    c, _, _ = saved
    sales(saved[1], [3]*30)
    row = create(saved)
    path = f"/forecast-decisions/{row['id']}/decision"
    assert c.post(path, json={'version': 1, 'action': 'defer'}).status_code == 422
    assert c.post(path, json={'version': 1, 'action': 'defer', 'reason': 'Wait for supply'}).status_code == 200
    assert c.post(path, json={'version': 1, 'action': 'reject', 'reason': 'New demand plan'}).status_code == 409
    result = c.post(path, json={'version': 2, 'action': 'reject', 'reason': 'New demand plan'}).json()
    assert [h['action'] for h in result['history']] == ['defer', 'reject']
    assert result['selected_quantity'] is None


@pytest.mark.parametrize('quantity', [9, 11, 9995])
def test_adjustments_respect_moq_pack_and_shelf_capacity(saved, quantity):
    c, _, _ = saved
    sales(saved[1], [3]*30)
    row = create(saved)
    assert c.post(f"/forecast-decisions/{row['id']}/decision", json={'version': 1, 'action': 'approve',
        'quantity': quantity, 'reason': 'Manual adjustment'}).status_code == 422


def test_missing_observations_and_manual_forecast_do_not_bypass_block(saved):
    c, _, _ = saved
    row = create(saved, manual_daily='5', correction_reason='Launch estimate')
    assert row['result_snapshot']['confidence']['observed_days'] == 0
    assert row['result_snapshot']['confidence']['probability'] is None
    assert c.get(f"/forecast-decisions/{row['id']}/replay").json()['matches']
    assert c.post(f"/forecast-decisions/{row['id']}/decision", json={'version': 1, 'action': 'approve',
        'quantity': 50, 'reason': 'Override missing history'}).status_code == 422


def test_missing_dates_stockouts_and_future_rows_are_explicit(saved):
    c, engine, _ = saved
    sales(engine, [3]*30, offset=2)
    sales(engine, [900], channel='Ozon', offset=2, stock=0)
    with Session(engine) as db:
        db.add(SalesDay(tenant_id='one', sku_id='one', channel='WB', account='future',
            day=now().date()+timedelta(days=1), units=10000, stock=50, revenue=0))
        db.commit()
    row = create(saved)
    confidence = row['result_snapshot']['confidence']
    assert confidence['missing_dates_in_observed_span'] == 2
    assert confidence['stockout_days'] == 1 and confidence['observed_days'] == 29
    assert confidence['days_since_last_observed'] == 3
    assert row['result_snapshot']['forecast']['daily'] == '3.00'


def test_permissions_cost_redaction_and_tenant(saved):
    c, engine, identity = saved
    sales(engine, [3]*30)
    row = create(saved)
    assert row['input_snapshot']['sku']['cost'] == '444.00'
    identity['roles'] = ['logistician']
    assert 'cost' not in c.get('/forecast-decisions').json()[0]['input_snapshot']['sku']
    assert c.post('/forecast-decisions', json={**BODY, 'title': 'Not authorized'}).status_code == 403
    assert c.post(f"/forecast-decisions/{row['id']}/decision", json={'version': 1, 'action': 'approve'}).status_code == 403
    identity['roles'] = ['head']; identity['tenant_id'] = 'two'
    assert c.get('/forecast-decisions').json() == []
    assert c.get(f"/forecast-decisions/{row['id']}/replay").status_code == 404
    assert c.post(f"/forecast-decisions/{row['id']}/decision", json={'version': 1, 'action': 'approve'}).status_code == 404


def test_snapshot_payload_cannot_be_injected(saved):
    c, _, _ = saved
    result = c.post('/forecast-decisions', json={**BODY, 'title': 'Injected snapshot', 'result_snapshot': {'recommendation': 500}})
    assert result.status_code == 422
