from copy import deepcopy
from dataclasses import FrozenInstanceError
from datetime import date, timedelta
from decimal import Decimal
import json
import pytest
from apps.api.services import scoped_forecast as model
from apps.api.services.seasonal_forecast import ManualProfile

AT = date(2026, 1, 1)


def observations(count=56, units=7, channel='WB', label='main'):
    return [model.RawObservation(AT-timedelta(days=index), channel, label, units, 100) for index in range(1, count+1)]


def captured(rows=None, scope=None):
    return model.capture(rows if rows is not None else observations(), scope or model.Scope(), AT, 'Europe/Moscow', date(2025, 1, 1))


@pytest.mark.parametrize('scope', [model.Scope(manual_account_label='main'), model.Scope(channel='manual'),
    model.Scope('WB', ' main'), model.Scope('WB', 'a\nb'), model.Scope('WB', '')])
def test_explicit_scope_validation(scope):
    with pytest.raises(ValueError): captured(scope=scope)


def test_channel_and_exact_manual_label_is_not_authenticated_account():
    rows = observations(units=7)+observations(units=100, channel='Ozon')+observations(units=9, label='other')
    result = model.forecast(captured(rows, model.Scope('WB', 'main')), 'baseline')
    assert result['forecast']['daily'] == '7.000000' and result['coverage']['registered_labels_count'] == 1
    assert result['source']['account_basis'] == 'manual_recorded_label_not_authenticated_cabinet'
    assert not result['source']['coverage_all_accounts_verified']
    result = model.forecast(captured(rows, model.Scope('WB')), 'baseline')
    assert result['forecast']['daily'] == '16.000000' and result['coverage']['registered_labels_count'] == 2


def test_missing_labels_actual_oos_overlap_separated_no_zero_imputation():
    a = observations(); b = observations(label='second')
    b = [row for row in b if row.day != AT-timedelta(days=1)]
    a[1] = model.RawObservation(a[1].day, 'WB', 'main', 7, 0)
    result = model.forecast(captured(a+b), 'baseline')
    assert result['coverage']['incomplete_account_dates'] == 1
    assert result['coverage']['recorded_oos_dates'] == 1 and result['coverage']['censored_dates'] == 2
    assert result['coverage']['censor_overlap_dates'] == 0
    assert result['forecast']['daily'] == '14.000000' and result['forecast']['observed_days'] == 54


def test_cutoff_current_future_outside_window_labels_do_not_enter_source():
    old = captured(); rows = observations()+[model.RawObservation(AT, 'Ozon', 'future', 999, 100),
        model.RawObservation(AT+timedelta(days=10), 'Ozon', 'future', 999, 100),
        model.RawObservation(date(2024, 12, 31), 'Ozon', 'old', 999, 100)]
    assert captured(rows) == old
    assert model.source_hash(captured(rows)) == model.source_hash(old)


def test_source_order_is_canonical_frozen_and_replay_json_roundtrip():
    source = captured(); reverse = captured(list(reversed(observations())))
    assert model.source_hash(source) == model.source_hash(reverse)
    with pytest.raises(FrozenInstanceError): source.as_of = date(2025, 1, 1)
    snapshot = model.freeze(source, 'baseline')
    assert model.replay(json.loads(json.dumps(snapshot)))['matches']
    changed = deepcopy(snapshot); changed['result']['source']['raw'][0][3] += 1
    assert not model.replay(changed)['matches']
    changed = deepcopy(snapshot); changed['algorithm_version'] = 'weighted56-v1'
    with pytest.raises(ValueError): model.replay(changed)


@pytest.mark.parametrize('mode', ['baseline', 'seasonal'])
def test_empty_or_short_history_unknown_not_zero_and_manual_cannot_repair(mode):
    for rows in ([], observations(13)):
        result = model.forecast(captured(rows), mode, manual_daily=Decimal('999'), correction_reason='Manual scenario')
        assert result['state'] == 'insufficient_data' and result['forecast']['daily'] is None
        assert result['forecast']['weeks'] == result['forecast']['daily_forecast'] == []
        assert not result['forecast']['manual_daily_applied']


def test_row_cap_bounded_iteration_no_partial_reliable_forecast():
    seen = []
    def rows():
        for index in range(model.MAX_ROWS+100):
            seen.append(index)
            yield model.RawObservation(AT-timedelta(days=index//100+1), 'WB', f'a{index%100}', 1, 100)
    source = model.capture(rows(), model.Scope(), AT, 'Europe/Moscow', date(2024, 1, 1))
    assert len(seen) == model.MAX_ROWS+1 and source.raw == () and source.blocker == 'source_row_limit_exceeded'
    result = model.forecast(source, 'baseline', manual_daily=Decimal(1), correction_reason='Manual override')
    assert not result['forecast']['reliable'] and result['forecast']['daily'] is None
    assert model.replay(model.freeze(source, 'baseline'))['matches']


def test_utf8_byte_cap_not_character_count():
    rows = [model.RawObservation(AT-timedelta(days=index//100+1), 'WB', 'я'*90+str(index%100), 1, 100) for index in range(12000)]
    source = captured(rows)
    assert source.blocker == 'source_bytes_limit_exceeded' and not source.raw


@pytest.mark.parametrize('row,blocker', [(model.RawObservation(AT-timedelta(days=1), 'WB', 'main', True, 1), 'invalid_source_values'),
    (model.RawObservation(AT-timedelta(days=1), 'WB', 'main', -1, 1), 'invalid_source_values'),
    (model.RawObservation(AT-timedelta(days=1), 'WB', 'main', 1, 10_000_001), 'invalid_source_values')])
def test_invalid_values_fail_closed(row, blocker):
    source = captured(observations()+[row])
    assert source.blocker == blocker and source.raw == ()


def test_duplicate_and_aggregated_units_overflow_block_all_math():
    assert captured(observations()+observations(1)).blocker == 'duplicate_daily_account_source'
    rows = observations(units=10_000_000)+observations(units=1, label='second')
    result = model.forecast(captured(rows), 'baseline')
    assert result['source']['blocker'] == 'aggregated_daily_units_limit_exceeded' and result['forecast']['daily'] is None


def test_rolling_union_uses_only_prior_labels_excludes_new_target_without_future_leak():
    rows = observations()+[model.RawObservation(AT-timedelta(days=1), 'Ozon', 'new', 5, 100)]
    result = model.forecast(captured(rows), 'baseline')
    testing = result['backtest']
    assert testing['available'] and testing['excluded_targets'] == 1
    assert all(row['registered_labels_count'] == 1 and row['training_until_exclusive'] == row['day'] for row in testing['rows'])
    assert testing['mae'] == '0.00' and not testing['manual_scenario_included']


@pytest.mark.parametrize('mode', ['baseline', 'seasonal'])
def test_observed_zero_actual_has_mae_zero_and_mape_undefined(mode):
    result = model.forecast(captured(observations(units=0)), mode)
    assert result['forecast']['reliable'] and Decimal(result['forecast']['daily']) == 0
    assert result['backtest']['mae'] == '0.00' and result['backtest']['mape_pct'] is None
    assert result['backtest']['mape_missing_reason'] == 'zero_actual_demand'


def test_manual_decimal_flat_forecast_and_global_inventory_explicit_no_allocation():
    inv = model.GlobalInventory(Decimal(1000), Decimal(900), Decimal(50), AT, True)
    snapshot = model.freeze(captured(scope=model.Scope('WB', 'main')), 'seasonal', manual_daily=Decimal('1.125'),
        correction_reason='Manual researched estimate', inventory=inv)
    result = snapshot['result']
    assert result['forecast']['daily'] == '1.125000' and result['forecast']['weeks'][0] == '7.875000'
    assert result['forecast']['daily_forecast'][0]['units'] == '1.125000'
    assert result['inventory']['registered'] == '1000' and result['inventory']['scope'] == 'tenant_sku_global_not_allocated_to_demand_scope'
    assert not result['recommendation_integrated'] and not result['inventory']['physical_or_platform_verified']
    assert model.replay(snapshot)['matches']


def test_manual_monthly_profile_replay_backtest_excludes_current_manual_profile():
    profile = ManualProfile((Decimal(2),)*12, 'Research source', 3, date(2025, 1, 1), date(2026, 12, 31))
    source = captured()
    regular = model.forecast(source, 'seasonal')
    snapshot = model.freeze(source, 'seasonal', manual_profile=profile)
    assert snapshot['result']['backtest'] == regular['backtest']
    assert snapshot['result']['forecast']['profile']['state'] == 'manual'
    assert model.replay(snapshot)['matches']


@pytest.mark.parametrize('kwargs', [{'manual_daily': 1.5, 'correction_reason': 'source'}, {'season': float('nan')},
    {'manual_daily': Decimal('NaN'), 'correction_reason': 'source'}, {'inventory': model.GlobalInventory(1.5, None, None, AT, True)}])
def test_float_or_nonfinite_inputs_rejected(kwargs):
    with pytest.raises(ValueError): model.forecast(captured(), 'baseline', **kwargs)


def test_source_date_timezone_and_window_bounds():
    with pytest.raises(ValueError): model.capture([], model.Scope(), AT, 'not/a-zone', date(2025, 1, 1))
    with pytest.raises(ValueError): model.capture([], model.Scope(), AT, 'Europe/Moscow', date(2020, 1, 1))
    with pytest.raises(ValueError): model.capture([], model.Scope(), AT, 'Europe/Moscow', AT+timedelta(days=1))


def test_direct_constructor_does_not_bypass_limits_or_mutability_and_reason_bound():
    source = model.CapturedSource(model.Scope(), AT, 'Europe/Moscow', date(2025, 1, 1), observations())
    with pytest.raises(ValueError): model.forecast(source, 'baseline')
    with pytest.raises(ValueError): model.forecast(captured(), 'baseline', correction_reason={'unbounded': 'private'})
    with pytest.raises(ValueError): model.forecast(captured(), 'baseline', correction_reason='x'*1001)


def test_large_complete_snapshot_stays_within_frozen_byte_bound():
    rows = [model.RawObservation(AT-timedelta(days=day), 'WB', f'account{account:03}', 1, 100) for day in range(1, 366) for account in range(100)]
    source = captured(rows)
    assert source.blocker is None
    snapshot = model.freeze(source, 'baseline')
    assert len(json.dumps(snapshot, ensure_ascii=False).encode('utf-8')) <= model.MAX_BYTES
    assert snapshot['result']['forecast']['daily'] == '100.000000'
    assert model.replay(snapshot)['matches']


def test_stale_or_impossible_global_inventory_not_presented_current():
    for inventory in (model.GlobalInventory(Decimal(10), Decimal(11), Decimal(0), AT, True),
                      model.GlobalInventory(Decimal(10), Decimal(10), Decimal(0), AT-timedelta(days=1), True)):
        result = model.forecast(captured(), 'baseline', inventory=inventory)
        assert result['inventory']['state'] == 'unknown_or_inconsistent'
        assert result['forecast']['reliable']  # Demand source does not invent inventory allocation.
