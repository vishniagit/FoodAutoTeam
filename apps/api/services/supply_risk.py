"""Pure conditional projection for a delayed purchase order, never a stock write.

Receipts enter at start of each business day, followed by that day's frozen
forecast. Unserved forecast demand is reported, not carried as a real backlog.
Registered available stock is not evidence of physical stock or cabinet coverage.
Callers must freeze and verify tenant/source versions before storing any result.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext
from typing import Literal

ALGORITHM = 'supply-delay-daily-v1'
MAX_HORIZON = 84
MAX_INCOMING = 500
MAX_UNITS = Decimal('10000000')
Basis = Literal['saved_seasonal_daily', 'saved_manual_daily', 'current_calculated_seasonal_daily']


@dataclass(frozen=True)
class DemandDay:
    day: date
    units: Decimal | None


@dataclass(frozen=True)
class ForecastSnapshot:
    as_of: date
    days: tuple[DemandDay, ...]
    basis: Basis
    source_ref: str
    reliable: bool
    current: bool


@dataclass(frozen=True)
class AvailableStock:
    units: Decimal | None
    as_of: date
    source_ref: str
    consistent: bool = True


@dataclass(frozen=True)
class Incoming:
    order_id: str
    day: date
    units: Decimal
    confirmed: bool


@dataclass(frozen=True)
class DelayScenario:
    order_id: str
    remaining_units: Decimal
    previous_on: date
    expected_on: date
    as_of: date
    horizon_days: int
    stock: AvailableStock
    forecast: ForecastSnapshot
    incoming: tuple[Incoming, ...] = ()


@dataclass(frozen=True)
class ProjectionDay:
    day: date
    opening_units: Decimal
    incoming_units: Decimal
    demand_units: Decimal
    closing_units: Decimal
    unmet_units: Decimal


@dataclass(frozen=True)
class Projection:
    days: tuple[ProjectionDay, ...]
    first_shortage_on: date | None
    first_shortage_units: Decimal | None
    shortage_days: int
    total_unmet_units: Decimal


@dataclass(frozen=True)
class DelayRisk:
    state: Literal['insufficient_data', 'shortage_risk', 'no_shortage_in_horizon']
    reasons: tuple[str, ...]
    as_of: date
    until: date
    baseline: Projection | None
    delayed: Projection | None
    additional_unmet_units: Decimal | None
    same_order_rows_excluded: int
    unconfirmed_rows_excluded: int
    outside_horizon_rows_excluded: int
    missing_demand_dates: tuple[date, ...]
    unknown_demand_dates: tuple[date, ...]
    demand_basis: Basis
    stock_source_ref: str
    forecast_source_ref: str
    algorithm: str = ALGORITHM
    arrival_timing: str = 'start_of_business_day'
    unmet_basis: str = 'unserved_forecast_not_confirmed_backlog'
    stock_basis: str = 'registered_available_snapshot_not_physical_verification'
    external_sources_verified: bool = False
    external_writes: int = 0
    limitations: tuple[str, ...] = (
        'future_stock_expiry_not_modelled',
        'future_reservations_not_modelled',
        'only_explicit_confirmed_expected_incoming',
        'saved_demand_not_observed_future_sales',
    )


def _day(value: date) -> None:
    if type(value) is not date or not 2000 <= value.year <= 2100:
        raise ValueError('Expected calendar date in 2000..2100')


def _units(value: Decimal) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or not 0 <= value <= MAX_UNITS:
        raise ValueError('Units require an exact finite Decimal in 0..10000000')
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -6:
        raise ValueError('Units support at most six decimal places')


def _ref(value: str) -> None:
    if not isinstance(value, str) or not 1 <= len(value) <= 200 or value != value.strip() or any(ord(char) < 32 for char in value):
        raise ValueError('Expected bounded source/order reference')


def _flag(value: bool) -> None:
    if type(value) is not bool:
        raise ValueError('Expected strict boolean source flag')


def _validate(scenario: DelayScenario) -> None:
    if not isinstance(scenario, DelayScenario):
        raise ValueError('Expected typed DelayScenario')
    for day in (scenario.as_of, scenario.previous_on, scenario.expected_on):
        _day(day)
    _ref(scenario.order_id)
    _units(scenario.remaining_units)
    if type(scenario.horizon_days) is not int or not 1 <= scenario.horizon_days <= MAX_HORIZON:
        raise ValueError('Horizon must be a strict integer in 1..84')
    if scenario.expected_on <= scenario.previous_on:
        raise ValueError('Delay requires a later expected arrival date')
    if not isinstance(scenario.stock, AvailableStock) or not isinstance(scenario.forecast, ForecastSnapshot):
        raise ValueError('Expected typed stock and forecast snapshots')
    _day(scenario.stock.as_of)
    _day(scenario.forecast.as_of)
    _ref(scenario.stock.source_ref)
    _ref(scenario.forecast.source_ref)
    _flag(scenario.stock.consistent)
    _flag(scenario.forecast.current)
    _flag(scenario.forecast.reliable)
    if scenario.stock.units is not None:
        _units(scenario.stock.units)
    if scenario.forecast.basis not in ('saved_seasonal_daily', 'saved_manual_daily', 'current_calculated_seasonal_daily'):
        raise ValueError('Forecast requires explicit saved daily basis')
    if not isinstance(scenario.forecast.days, tuple) or len(scenario.forecast.days) > MAX_HORIZON:
        raise ValueError('Forecast supports up to 84 frozen daily values')
    seen: set[date] = set()
    for demand in scenario.forecast.days:
        if not isinstance(demand, DemandDay):
            raise ValueError('Expected typed daily demand')
        _day(demand.day)
        if demand.day in seen:
            raise ValueError('Duplicate forecast date; do not sum duplicate forecasts')
        seen.add(demand.day)
        if demand.units is not None:
            _units(demand.units)
    if not isinstance(scenario.incoming, tuple) or len(scenario.incoming) > MAX_INCOMING:
        raise ValueError('Incoming supports up to 500 frozen rows')
    seen_incoming: set[str] = set()
    for row in scenario.incoming:
        if not isinstance(row, Incoming):
            raise ValueError('Expected typed incoming rows')
        _ref(row.order_id)
        _day(row.day)
        _units(row.units)
        _flag(row.confirmed)
        identity = row.order_id
        if identity in seen_incoming:
            raise ValueError('Duplicate incoming order; dated split schedules require a separate explicit source')
        seen_incoming.add(identity)


def _project(stock: Decimal, dates: tuple[date, ...], demand: dict[date, Decimal],
             incoming: dict[date, Decimal], target_day: date, target_units: Decimal) -> Projection:
    balance = stock
    rows: list[ProjectionDay] = []
    first: date | None = None
    first_units: Decimal | None = None
    shortage_days = 0
    total_unmet = Decimal(0)
    for day in dates:
        received = incoming.get(day, Decimal(0)) + (target_units if day == target_day else Decimal(0))
        opening = balance
        net = opening + received - demand[day]
        unmet = max(Decimal(0), -net)
        balance = max(Decimal(0), net)
        if unmet > 0:
            shortage_days += 1
            if first is None:
                first, first_units = day, unmet
        total_unmet += unmet
        rows.append(ProjectionDay(day, opening, received, demand[day], balance, unmet))
    return Projection(tuple(rows), first, first_units, shortage_days, total_unmet)


def assess_delay(scenario: DelayScenario) -> DelayRisk:
    """Compare original versus delayed arrival using exactly dated frozen demand."""
    _validate(scenario)
    dates = tuple(scenario.as_of + timedelta(days=offset) for offset in range(scenario.horizon_days))
    _day(dates[-1])
    end = dates[-1]
    reasons: list[str] = []
    if scenario.stock.units is None:
        reasons.append('unknown_available_stock')
    if scenario.stock.as_of != scenario.as_of:
        reasons.append('stock_snapshot_date_mismatch')
    if not scenario.stock.consistent:
        reasons.append('inconsistent_registered_stock')
    if scenario.forecast.as_of != scenario.as_of:
        reasons.append('forecast_snapshot_date_mismatch')
    if not scenario.forecast.current:
        reasons.append('stale_forecast_source')
    if not scenario.forecast.reliable:
        reasons.append('unreliable_demand_basis')
    if scenario.previous_on < scenario.as_of:
        reasons.append('original_arrival_before_projection')
    if scenario.expected_on > end:
        reasons.append('delayed_arrival_outside_forecast_horizon')
    rows_by_date = {row.day: row.units for row in scenario.forecast.days}
    missing = tuple(day for day in dates if day not in rows_by_date)
    unknown = tuple(day for day in dates if day in rows_by_date and rows_by_date[day] is None)
    if missing:
        reasons.append('missing_daily_demand')
    if unknown:
        reasons.append('unknown_daily_demand')
    same_order = unconfirmed = outside = 0
    relevant: list[Incoming] = []
    for incoming in scenario.incoming:
        if incoming.order_id == scenario.order_id:
            same_order += 1
        elif not incoming.confirmed:
            unconfirmed += 1
        elif incoming.day < scenario.as_of:
            if 'confirmed_incoming_before_projection' not in reasons:
                reasons.append('confirmed_incoming_before_projection')
        elif incoming.day > end:
            outside += 1
        else:
            relevant.append(incoming)
    baseline = delayed = None
    difference = None
    state: Literal['insufficient_data', 'shortage_risk', 'no_shortage_in_horizon'] = 'insufficient_data'
    if not reasons:
        # Validation bounds plus 500 rows and 84 days fit exactly inside 40 digits.
        with localcontext() as context:
            context.prec = 40
            incoming_by_date: dict[date, Decimal] = {}
            for incoming in relevant:
                incoming_by_date[incoming.day] = incoming_by_date.get(incoming.day, Decimal(0)) + incoming.units
            demand: dict[date, Decimal] = {}
            for day in dates:
                units = rows_by_date[day]
                if units is None:
                    raise ValueError('Unknown demand cannot be projected')
                demand[day] = units
            stock = scenario.stock.units
            if stock is None:
                raise ValueError('Unknown stock cannot be projected')
            baseline = _project(stock, dates, demand, incoming_by_date, scenario.previous_on, scenario.remaining_units)
            delayed = _project(stock, dates, demand, incoming_by_date, scenario.expected_on, scenario.remaining_units)
            difference = delayed.total_unmet_units - baseline.total_unmet_units
            state = 'shortage_risk' if delayed.shortage_days else 'no_shortage_in_horizon'
    return DelayRisk(state, tuple(reasons), scenario.as_of, end, baseline, delayed, difference,
                     same_order, unconfirmed, outside, missing, unknown, scenario.forecast.basis,
                     scenario.stock.source_ref, scenario.forecast.source_ref)
