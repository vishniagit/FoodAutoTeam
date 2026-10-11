from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext

import pytest

from apps.api.services.supply_risk import (
    AvailableStock, DelayScenario, DemandDay, ForecastSnapshot, Incoming, assess_delay,
)

DAY = date(2030, 1, 1)
D = Decimal


def scenario(**changes):
    days = tuple(DemandDay(DAY + timedelta(days=i), D('5')) for i in range(4))
    value = DelayScenario('target', D('20'), DAY, DAY + timedelta(days=2), DAY, 4,
        AvailableStock(D('5'), DAY, 'stock:v3'),
        ForecastSnapshot(DAY, days, 'saved_seasonal_daily', 'forecast:v8', True, True))
    return replace(value, **changes)


def test_delay_compares_exact_original_and_new_arrival_and_first_shortage():
    report = assess_delay(scenario())
    assert report.state == 'shortage_risk'
    assert report.baseline.total_unmet_units == 0
    assert report.delayed.first_shortage_on == DAY + timedelta(days=1)
    assert report.delayed.first_shortage_units == 5
    assert report.delayed.total_unmet_units == report.additional_unmet_units == 5
    assert [row.closing_units for row in report.delayed.days] == [D('0'), D('0'), D('15'), D('10')]
    assert report.delayed.days[1].unmet_units == 5
    assert report.external_writes == 0
    assert report.external_sources_verified is False
    assert report.unmet_basis == 'unserved_forecast_not_confirmed_backlog'


def test_receipts_are_available_at_start_of_arrival_day_not_after_demand():
    report = assess_delay(scenario(stock=AvailableStock(D('10'), DAY, 'stock')))
    assert report.state == 'no_shortage_in_horizon'
    assert report.delayed.days[2].opening_units == 0
    assert report.delayed.days[2].incoming_units == 20
    assert report.delayed.days[2].closing_units == 15
    assert report.delayed.first_shortage_on is None
    assert report.delayed.first_shortage_units is None


@pytest.mark.parametrize('day,confirmed', [(DAY, True), (DAY+timedelta(days=3), False)])
def test_target_incoming_excluded_whatever_its_date_and_added_only_once(day, confirmed):
    rows = (Incoming('target', day, D('999'), confirmed),)
    plain = assess_delay(scenario())
    report = assess_delay(scenario(incoming=rows))
    assert report.delayed == plain.delayed
    assert report.baseline == plain.baseline
    assert report.same_order_rows_excluded == 1
    assert report.unconfirmed_rows_excluded == 0


def test_multiple_confirmed_orders_dates_merge_but_no_unconfirmed_credit():
    rows = (Incoming('a', DAY + timedelta(days=1), D('2'), True),
            Incoming('b', DAY + timedelta(days=1), D('3'), True),
            Incoming('c', DAY + timedelta(days=3), D('1'), True),
            Incoming('unconfirmed', DAY, D('999'), False),
            Incoming('future', DAY + timedelta(days=10), D('999'), True))
    report = assess_delay(scenario(incoming=tuple(reversed(rows))))
    assert report.state == 'no_shortage_in_horizon'
    assert report.delayed.days[1].incoming_units == 5
    assert report.delayed.days[3].incoming_units == 1
    assert report.unconfirmed_rows_excluded == report.outside_horizon_rows_excluded == 1
    assert assess_delay(scenario(incoming=rows)) == report


def test_partial_order_uses_remaining_units_not_original_quantity():
    report = assess_delay(scenario(remaining_units=D('1')))
    assert report.baseline.total_unmet_units == report.delayed.total_unmet_units == 14
    assert report.additional_unmet_units == 0
    assert report.delayed.shortage_days == 3
    assert sum(day.incoming_units for day in report.delayed.days) == 1


def test_known_zero_demand_is_valid_not_missing_and_zero_stock_is_valid():
    value = scenario(stock=AvailableStock(D('0'), DAY, 'stock'), remaining_units=D('0'))
    value = replace(value, forecast=replace(value.forecast, days=tuple(replace(day, units=D('0')) for day in value.forecast.days)))
    report = assess_delay(value)
    assert report.state == 'no_shortage_in_horizon'
    assert report.delayed.total_unmet_units == 0


def test_no_daily_imputation_or_extrapolation():
    value = scenario()
    missing_day = value.forecast.days[1].day
    days = (value.forecast.days[0], replace(value.forecast.days[2], units=None), value.forecast.days[3])
    report = assess_delay(replace(value, forecast=replace(value.forecast, days=days)))
    assert report.state == 'insufficient_data'
    assert report.reasons == ('missing_daily_demand', 'unknown_daily_demand')
    assert report.missing_demand_dates == (missing_day,)
    assert report.unknown_demand_dates == (DAY + timedelta(days=2),)
    assert report.baseline is report.delayed is report.additional_unmet_units is None


@pytest.mark.parametrize('change,reason', [
    ('unknown_stock', 'unknown_available_stock'),
    ('stale_stock', 'stock_snapshot_date_mismatch'),
    ('inconsistent_stock', 'inconsistent_registered_stock'),
    ('stale_forecast_date', 'forecast_snapshot_date_mismatch'),
    ('source_changed', 'stale_forecast_source'),
    ('unreliable', 'unreliable_demand_basis'),
    ('past_original', 'original_arrival_before_projection'),
    ('beyond_horizon', 'delayed_arrival_outside_forecast_horizon'),
    ('past_incoming', 'confirmed_incoming_before_projection'),
])
def test_insufficient_sources_never_produce_risk_or_safe_confirmation(change, reason):
    value = scenario()
    if change == 'unknown_stock': value = replace(value, stock=replace(value.stock, units=None))
    elif change == 'stale_stock': value = replace(value, stock=replace(value.stock, as_of=DAY-timedelta(days=1)))
    elif change == 'inconsistent_stock': value = replace(value, stock=replace(value.stock, consistent=False))
    elif change == 'stale_forecast_date': value = replace(value, forecast=replace(value.forecast, as_of=DAY-timedelta(days=1)))
    elif change == 'source_changed': value = replace(value, forecast=replace(value.forecast, current=False))
    elif change == 'unreliable': value = replace(value, forecast=replace(value.forecast, reliable=False))
    elif change == 'past_original': value = replace(value, previous_on=DAY-timedelta(days=1))
    elif change == 'beyond_horizon': value = replace(value, expected_on=DAY+timedelta(days=4))
    elif change == 'past_incoming': value = replace(value, incoming=(Incoming('past', DAY-timedelta(days=1), D('1'), True),))
    report = assess_delay(value)
    assert report.state == 'insufficient_data'
    assert reason in report.reasons
    assert report.delayed is report.baseline is None


@pytest.mark.parametrize('units', [1, 1.1, True, D('NaN'), D('Infinity'), D('-1'), D('10000001'), D('0.0000001')])
def test_non_exact_or_unbounded_units_rejected(units):
    with pytest.raises(ValueError):
        assess_delay(scenario(remaining_units=units))


@pytest.mark.parametrize('horizon', [0, 85, True, 3.0])
def test_horizon_strict_and_bounded(horizon):
    with pytest.raises(ValueError): assess_delay(scenario(horizon_days=horizon))


def test_duplicate_demand_and_incoming_do_not_double_count():
    value = scenario()
    with pytest.raises(ValueError, match='Duplicate forecast'):
        assess_delay(replace(value, forecast=replace(value.forecast, days=(value.forecast.days[0],)*2)))
    row = Incoming('other', DAY, D('1'), True)
    with pytest.raises(ValueError, match='Duplicate incoming'):
        assess_delay(replace(value, incoming=(row, row)))


def test_input_row_bounds_and_strict_calendar_dates():
    value = scenario()
    with pytest.raises(ValueError): assess_delay(replace(value, as_of=datetime(2030, 1, 1)))
    with pytest.raises(ValueError): assess_delay(replace(value, incoming=tuple(Incoming(str(i), DAY, D('1'), True) for i in range(501))))
    with pytest.raises(ValueError): assess_delay(replace(value, forecast=replace(value.forecast, days=tuple(DemandDay(DAY+timedelta(days=i), D('1')) for i in range(85)))))


def test_same_day_or_earlier_expected_date_is_not_a_delay():
    with pytest.raises(ValueError): assess_delay(scenario(expected_on=DAY))
    with pytest.raises(ValueError): assess_delay(scenario(expected_on=DAY-timedelta(days=1)))


def test_sorted_calendar_projection_preserves_daily_seasonality_not_flat_average():
    value = scenario(stock=AvailableStock(D('0'), DAY, 'stock'))
    days = tuple(DemandDay(DAY+timedelta(days=i), D(number)) for i, number in enumerate(['0','12','0','0']))
    report = assess_delay(replace(value, forecast=replace(value.forecast, days=tuple(reversed(days)))))
    assert report.baseline.total_unmet_units == 0
    assert report.delayed.first_shortage_on == DAY+timedelta(days=1)
    assert report.additional_unmet_units == 12


def test_exact_decimal_projection_independent_of_ambient_precision():
    value = scenario(stock=AvailableStock(D('0.123456'), DAY, 'stock'), remaining_units=D('0.000001'))
    value = replace(value, forecast=replace(value.forecast, days=tuple(replace(day, units=D('0.100001')) for day in value.forecast.days)))
    normal = assess_delay(value)
    with localcontext() as context:
        context.prec = 2
        low_precision = assess_delay(value)
    assert normal == low_precision
    assert normal.delayed.total_unmet_units == D('0.276547')


def test_saved_manual_daily_basis_retained_and_physical_verification_not_inferred():
    value = scenario()
    report = assess_delay(replace(value, forecast=replace(value.forecast, basis='saved_manual_daily')))
    assert report.demand_basis == 'saved_manual_daily'
    assert report.stock_basis == 'registered_available_snapshot_not_physical_verification'
    assert 'future_stock_expiry_not_modelled' in report.limitations
    assert report.external_sources_verified is False


def test_duplicate_order_on_different_dates_cannot_fake_split_quantities():
    value = scenario(incoming=(Incoming('other', DAY, D('5'), True), Incoming('other', DAY+timedelta(days=1), D('5'), True)))
    with pytest.raises(ValueError, match='Duplicate incoming order'):
        assess_delay(value)


@pytest.mark.parametrize('reference', [' target', 'target ', 'target\n', '', 'x'*201])
def test_noncanonical_order_reference_cannot_bypass_target_exclusion(reference):
    with pytest.raises(ValueError, match='reference'):
        assess_delay(scenario(order_id=reference))
    with pytest.raises(ValueError, match='reference'):
        assess_delay(scenario(incoming=(Incoming(reference, DAY, D('1'), True),)))


@pytest.mark.parametrize('flag', [0, 1, 'true', None])
def test_confirmed_status_requires_strict_boolean(flag):
    with pytest.raises(ValueError, match='strict boolean'):
        assess_delay(scenario(incoming=(Incoming('other', DAY, D('1'), flag),)))
