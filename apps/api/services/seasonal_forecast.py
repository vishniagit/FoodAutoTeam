"""Pure bounded seasonal demand estimate; no database, provider or business writes.

Input is one explicitly aggregated daily series. Missing dates and stocked-out
observations are censored, never replaced by zero demand. Callers must freeze
all inputs plus ALGORITHM for reproducible saved decisions.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext
from typing import Iterable

ALGORITHM = 'seasonal-calendar56-v1'
MAX_SOURCE_ROWS = 1100
MIN_COVERED_DATES = 14
TRAINING_DAYS = 56
MIN_FACTOR = Decimal('0.1')
MAX_FACTOR = Decimal('5')
UNIT_PRECISION = Decimal('0.000001')


@dataclass(frozen=True)
class Observation:
    day: date
    units: int
    stock: int


@dataclass(frozen=True)
class ManualProfile:
    factors: tuple[Decimal, ...]
    source: str
    version: int
    effective_from: date
    effective_until: date


def _date(value: date) -> None:
    if type(value) is not date or not 2000 <= value.year <= 2100:
        raise ValueError('Business dates must be calendar dates in 2000..2100')


def normalize(observations: Iterable[Observation]) -> tuple[Observation, ...]:
    result: list[Observation] = []
    identities: set[date] = set()
    for row in observations:
        if len(result) >= MAX_SOURCE_ROWS:
            raise ValueError('Seasonal source exceeds 1100 daily observations')
        if not isinstance(row, Observation):
            raise ValueError('Expected typed daily observations')
        _date(row.day)
        for value in (row.units, row.stock):
            if type(value) is not int or not 0 <= value <= 10_000_000:
                raise ValueError('Daily units and recorded stock must be bounded integers')
        if row.day in identities:
            raise ValueError('Duplicate calendar day; aggregate sources explicitly before forecasting')
        identities.add(row.day)
        result.append(row)
    return tuple(sorted(result, key=lambda row: row.day))


def validate_manual(profile: ManualProfile) -> None:
    if len(profile.factors) != 12:
        raise ValueError('Manual profile requires exactly 12 monthly factors')
    if type(profile.version) is not int or not 1 <= profile.version <= 2147483647:
        raise ValueError('Manual profile requires a positive strict version')
    if not isinstance(profile.source, str) or not 3 <= len(profile.source.strip()) <= 500:
        raise ValueError('Manual profile requires a bounded source reference')
    _date(profile.effective_from)
    _date(profile.effective_until)
    if profile.effective_until < profile.effective_from:
        raise ValueError('Manual profile validity is reversed')
    for value in profile.factors:
        if not isinstance(value, Decimal) or not value.is_finite() or not MIN_FACTOR <= value <= MAX_FACTOR:
            raise ValueError('Manual factors must be finite exact Decimals in 0.1..5')
        if value.as_tuple().exponent < -4:
            raise ValueError('Manual factors support at most 4 decimal places')


def _year(rows: tuple[Observation, ...], year: int) -> tuple[list[int], list[Decimal]]:
    months = [[row.units for row in rows if row.day.year == year and row.day.month == month and row.stock > 0] for month in range(1, 13)]
    counts = [len(month) for month in months]
    means = [sum((Decimal(value) for value in month), Decimal(0)) / len(month) if month else Decimal(0) for month in months]
    return counts, means


def _profile(rows: tuple[Observation, ...], as_of: date, manual: ManualProfile | None, training_days: int) -> tuple[tuple[Decimal, ...], dict]:
    ones = (Decimal(1),) * 12
    latest = as_of.year - 1
    counts, means = _year(rows, latest)
    base = {'source': 'prior_complete_calendar_year', 'coverage_year': latest, 'monthly_covered_dates': counts,
            'minimum_monthly_covered_dates': MIN_COVERED_DATES, 'normalization': 'month_daily_mean_divided_by_mean_of_12_month_daily_means',
            'source_years': [], 'verification': 'observed_history_estimate_not_accuracy_guarantee'}
    if manual is not None:
        validate_manual(manual)
        metadata = {**base, 'source': 'manual_monthly_profile', 'manual_source': manual.source.strip(), 'manual_version': manual.version,
                    'effective_from': manual.effective_from.isoformat(), 'effective_until': manual.effective_until.isoformat(),
                    'verification': 'manual_assumptions_not_externally_verified', 'normalization': 'manual_factors_used_as_declared'}
        if manual.effective_from > as_of - timedelta(days=training_days) or manual.effective_until < as_of + timedelta(days=83):
            return ones, {**metadata, 'state': 'fallback', 'reason': 'manual_profile_does_not_cover_training_and_forecast'}
        return manual.factors, {**metadata, 'state': 'manual', 'reason': 'explicit_manual_profile'}
    if any(count < MIN_COVERED_DATES for count in counts):
        return ones, {**base, 'state': 'fallback', 'reason': 'prior_year_month_coverage_incomplete'}
    previous_counts, previous_means = _year(rows, latest - 1)
    years = [latest]
    if all(count >= MIN_COVERED_DATES for count in previous_counts):
        means = [(first + second) / 2 for first, second in zip(means, previous_means)]
        years.append(latest - 1)
    denominator = sum(means, Decimal(0)) / 12
    if denominator == 0:
        return ones, {**base, 'state': 'fallback', 'reason': 'all_monthly_demand_zero', 'source_years': years}
    factors = tuple(mean / denominator for mean in means)
    if any(not MIN_FACTOR <= factor <= MAX_FACTOR for factor in factors):
        return ones, {**base, 'state': 'fallback', 'reason': 'monthly_factor_outside_supported_bounds', 'source_years': years}
    return factors, {**base, 'state': 'estimated', 'reason': 'two_year_estimate' if len(years) == 2 else 'one_year_estimate',
                     'source_years': years, 'comparison_monthly_covered_dates': previous_counts if len(years) == 2 else None}


def _units(value: Decimal) -> str:
    return format(value.quantize(UNIT_PRECISION), '.6f')


def _forecast(rows: tuple[Observation, ...], as_of: date, manual: ManualProfile | None, training_days: int) -> dict:
    cutoff = tuple(row for row in rows if row.day < as_of)
    factors, profile = _profile(cutoff, as_of, manual, training_days)
    start = as_of - timedelta(days=training_days)
    window = tuple(row for row in cutoff if row.day >= start)
    observed = tuple(row for row in window if row.stock > 0)
    weights = [(row.day - start).days + 1 for row in observed]
    denominator = sum(weights)
    baseline = sum((Decimal(row.units) / factors[row.day.month - 1] * weight for row, weight in zip(observed, weights)), Decimal(0)) / denominator if denominator else Decimal(0)
    daily = []
    for offset in range(84):
        day = as_of + timedelta(days=offset)
        daily.append({'day': day.isoformat(), 'units': _units(baseline * factors[day.month - 1])})
    weeks = [_units(sum((Decimal(row['units']) for row in daily[index:index + 7]), Decimal(0))) for index in range(0, 84, 7)]
    return {'algorithm_version': ALGORITHM, 'as_of': as_of.isoformat(), 'cutoff': 'strictly_before_business_date',
            'state': 'estimated' if len(observed) >= MIN_COVERED_DATES else 'insufficient_data',
            'reason': 'stocked_calendar_training_coverage' if len(observed) >= MIN_COVERED_DATES else ('no_stocked_training_observations' if not observed else 'fewer_than_14_stocked_training_dates'),
            'reliable': len(observed) >= MIN_COVERED_DATES, 'reliability_basis': 'minimum_training_coverage_not_measured_accuracy',
            'baseline_deseasonalized_daily': _units(baseline), 'daily': _units(sum((Decimal(row['units']) for row in daily), Decimal(0)) / 84),
            'weeks': weeks, 'daily_forecast': daily, 'profile': {**profile, 'factors': [str(value) for value in factors]},
            'training': {'from': start.isoformat(), 'until_exclusive': as_of.isoformat(), 'calendar_days': training_days,
                         'observed_stocked_dates': len(observed), 'recorded_stockout_dates': len(window) - len(observed),
                         'missing_dates': training_days - len(window), 'weight_basis': f'calendar_recency_1_through_{training_days}'},
            'excluded_future_or_current_dates': len(rows) - len(cutoff),
            'limitations': {'missing_dates_zero_imputed': False, 'stock_basis': 'recorded_SKU_series_stock_not_verified_physical_availability',
                            'coverage_all_accounts_verified': False, 'units_rounding': 'daily_to_6_decimals_then_weekly_sum',
                            'accuracy_guaranteed': False, 'external_writes': 0}}


def forecast(observations: Iterable[Observation], as_of: date, manual_profile: ManualProfile | None = None,
             *, training_days: int = TRAINING_DAYS) -> dict:
    _date(as_of)
    rows = normalize(observations)
    with localcontext() as context:
        context.prec = 40
        return _forecast(rows, as_of, manual_profile, training_days)


def backtest(observations: Iterable[Observation], as_of: date, targets: int = 14) -> dict:
    _date(as_of)
    if type(targets) is not int or not 1 <= targets <= 14:
        raise ValueError('Rolling validation supports 1..14 targets')
    rows = normalize(observations)
    eligible = [row for row in rows if row.day < as_of and row.stock > 0][-targets:]
    result = []
    errors: list[Decimal] = []
    relative: list[Decimal] = []
    with localcontext() as context:
        context.prec = 40
        for actual in eligible:
            prediction = _forecast(rows, actual.day, None, TRAINING_DAYS)
            if not prediction['reliable']:
                continue
            predicted = Decimal(prediction['daily_forecast'][0]['units'])
            error = abs(predicted - actual.units)
            errors.append(error)
            if actual.units > 0:
                relative.append(error / actual.units * 100)
            result.append({'day': actual.day.isoformat(), 'actual': actual.units, 'predicted': _units(predicted),
                           'profile_years': prediction['profile']['source_years'], 'training_until_exclusive': actual.day.isoformat()})
        return {'algorithm_version': ALGORITHM, 'available': bool(errors), 'requested_targets': targets, 'sample_count': len(errors),
                'mape_sample_count': len(relative), 'mae': _units(sum(errors, Decimal(0)) / len(errors)) if errors else None,
                'mape_pct': _units(sum(relative, Decimal(0)) / len(relative)) if relative else None,
                'mape_missing_reason': 'zero_actual_demand' if errors and not relative else ('insufficient_training_coverage' if not errors else None),
                'rows': result, 'basis': 'rolling_origin_recomputed_prior_facts_only_no_manual_assumptions', 'accuracy_guaranteed': False}
