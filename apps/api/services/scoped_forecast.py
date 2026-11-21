"""Pure opt-in demand scope foundation; no database or external account authority.

These v2 sources and replay do not replace historical v1 algorithms. Registered
SKU inventory stays global; this module does not allocate it or create an order.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from types import SimpleNamespace
from typing import Iterable, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import seasonal_forecast as seasonal
from .operations import forecast as baseline, money
from .seasonal_planning import aggregate

ALGORITHMS = {'baseline': 'weighted56-scoped-v2', 'seasonal': 'seasonal-calendar56-scoped-v2'}
MAX_ROWS = 50_000
MAX_BYTES = 2 * 1024 * 1024
MAX_RAW_BYTES = MAX_BYTES - 64 * 1024  # Reserve bounded report/scenario metadata.


@dataclass(frozen=True)
class Scope:
    channel: Literal['WB', 'Ozon'] | None = None
    manual_account_label: str | None = None


@dataclass(frozen=True)
class RawObservation:
    day: date
    channel: str
    manual_account_label: str
    units: int
    registered_stock: int


@dataclass(frozen=True)
class CapturedSource:
    scope: Scope
    as_of: date
    timezone: str
    starts_on: date
    raw: tuple[RawObservation, ...]
    blocker: str | None = None


@dataclass(frozen=True)
class GlobalInventory:
    registered: Decimal | None
    available: Decimal | None
    in_transit: Decimal | None
    as_of: date | None
    consistent: bool


def _date(value):
    if type(value) is not date or not 2000 <= value.year <= 2100: raise ValueError('Unsupported business date')


def _label(value):
    return isinstance(value, str) and 1 <= len(value) <= 100 and value == value.strip() and not any(ord(char) < 32 or ord(char) == 127 for char in value)


def validate_scope(scope):
    if not isinstance(scope, Scope) or scope.channel not in (None, 'WB', 'Ozon'): raise ValueError('Unknown demand channel')
    if scope.manual_account_label is not None and (scope.channel is None or not _label(scope.manual_account_label)):
        raise ValueError('Exact manual account label requires a channel')


def _raw(row):
    return [row.day.isoformat(), row.channel, row.manual_account_label, row.units, row.registered_stock]


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def capture(rows: Iterable[RawObservation], scope: Scope, as_of: date, timezone: str, starts_on: date) -> CapturedSource:
    validate_scope(scope); _date(as_of); _date(starts_on)
    if starts_on > as_of or (as_of-starts_on).days > 1100: raise ValueError('Source calendar range exceeds bound')
    if not isinstance(timezone, str) or len(timezone) > 100: raise ValueError('Invalid timezone')
    try: ZoneInfo(timezone)
    except ZoneInfoNotFoundError: raise ValueError('Unknown timezone') from None
    accepted = []; identities = set(); byte_count = 2
    def blocked(code): return CapturedSource(scope, as_of, timezone, starts_on, (), code)
    for count, row in enumerate(rows, 1):
        if count > MAX_ROWS: return blocked('source_row_limit_exceeded')
        if not isinstance(row, RawObservation): return blocked('invalid_source_values')
        try: _date(row.day)
        except ValueError: return blocked('invalid_source_values')
        if row.channel not in ('WB', 'Ozon') or not _label(row.manual_account_label) or any(type(value) is not int or not 0 <= value <= 10_000_000 for value in (row.units, row.registered_stock)):
            return blocked('invalid_source_values')
        if not starts_on <= row.day < as_of: continue
        if scope.channel is not None and row.channel != scope.channel: continue
        if scope.manual_account_label is not None and row.manual_account_label != scope.manual_account_label: continue
        identity = (row.day, row.channel, row.manual_account_label)
        if identity in identities: return blocked('duplicate_daily_account_source')
        identities.add(identity)
        byte_count += len(_json(_raw(row)).encode('utf-8')) + int(bool(accepted))
        if byte_count > MAX_RAW_BYTES: return blocked('source_bytes_limit_exceeded')
        accepted.append(row)
    accepted.sort(key=lambda row: (row.day, row.channel, row.manual_account_label))
    return CapturedSource(scope, as_of, timezone, starts_on, tuple(accepted))


def source_dict(source):
    return {'scope': {'channel': source.scope.channel, 'manual_account_label': source.scope.manual_account_label},
        'as_of': source.as_of.isoformat(), 'timezone': source.timezone, 'from': source.starts_on.isoformat(),
        'cutoff': 'strictly_before_business_date', 'raw_columns': ['day', 'channel', 'manual_account_label', 'units', 'registered_stock'],
        'raw': [_raw(row) for row in source.raw], 'blocker': source.blocker,
        'coverage_all_accounts_verified': False, 'account_basis': 'manual_recorded_label_not_authenticated_cabinet'}


def source_hash(source): return sha256(_json(source_dict(source)).encode('utf-8')).hexdigest()


def _aggregate(raw, as_of, training_days=seasonal.TRAINING_DAYS):
    # Existing coverage kernel is explicitly registered-label union, not authority
    # over external accounts. Recompute this union separately for each backtest.
    return aggregate([_raw(row) for row in raw], as_of, training_days)


def _predict(observations, as_of, mode, season=Decimal(1), profile=None, training_days=seasonal.TRAINING_DAYS):
    if mode == 'seasonal': return seasonal.forecast(observations, as_of, manual_profile=profile, training_days=training_days)
    return baseline([SimpleNamespace(day=row.day, units=row.units, stock=row.stock) for row in observations], season=season, training_days=training_days)


def _backtest(source, mode, training_days):
    targets = sorted({row.day for row in source.raw})[-14:]
    rows = []; errors = []; relative = []; excluded = 0
    for target in targets:
        prior = [row for row in source.raw if row.day < target]
        labels = {(row.channel, row.manual_account_label) for row in prior}
        actual = [row for row in source.raw if row.day == target]
        if not labels or {(row.channel, row.manual_account_label) for row in actual} != labels or any(row.registered_stock == 0 for row in actual):
            excluded += 1; continue
        observations, _ = _aggregate(prior, target, training_days)
        predicted = _predict(observations, target, mode, training_days=training_days)
        if not predicted['reliable']: continue
        value = Decimal(predicted['daily_forecast'][0]['units'] if mode == 'seasonal' else predicted['daily'])
        units = sum(row.units for row in actual)
        error = abs(value-units); errors.append(error)
        if units > 0: relative.append(error/Decimal(units)*100)
        rows.append({'day': target.isoformat(), 'actual': units, 'predicted': str(value),
            'registered_labels_count': len(labels), 'training_until_exclusive': target.isoformat()})
    return {'available': bool(errors), 'sample_count': len(errors), 'mape_sample_count': len(relative),
        'mae': str(money(sum(errors)/len(errors))) if errors else None,
        'mape_pct': str(money(sum(relative)/len(relative))) if relative else None,
        'mape_missing_reason': 'zero_actual_demand' if errors and not relative else ('insufficient_training_or_coverage' if not errors else None),
        'excluded_targets': excluded, 'rows': rows, 'manual_scenario_included': False, 'accuracy_guaranteed': False}


def _inventory(value, as_of):
    if value is None: return {'scope': 'tenant_sku_global_not_allocated_to_demand_scope', 'state': 'not_supplied'}
    if not isinstance(value, GlobalInventory) or type(value.consistent) is not bool: raise ValueError('Expected declared global inventory')
    if value.as_of is not None: _date(value.as_of)
    for number in (value.registered, value.available, value.in_transit):
        if number is not None and (not isinstance(number, Decimal) or not number.is_finite() or not 0 <= number <= 10_000_000): raise ValueError('Expected exact bounded inventory')
    consistent = value.consistent and not (value.registered is not None and value.available is not None and value.available > value.registered)
    return {'scope': 'tenant_sku_global_not_allocated_to_demand_scope', 'state': 'current_declared' if value.as_of == as_of and consistent and all(number is not None for number in (value.registered, value.available, value.in_transit)) else 'unknown_or_inconsistent',
        'as_of': value.as_of.isoformat() if value.as_of else None, 'consistent': consistent, 'declared_consistent': value.consistent,
        'registered': str(value.registered) if value.registered is not None else None,
        'available': str(value.available) if value.available is not None else None,
        'in_transit': str(value.in_transit) if value.in_transit is not None else None,
        'physical_or_platform_verified': False}


def forecast(source: CapturedSource, mode: Literal['baseline', 'seasonal'], *, season=Decimal(1), manual_daily=None,
             correction_reason='', manual_profile=None, inventory=None, training_days=seasonal.TRAINING_DAYS):
    if not isinstance(source, CapturedSource) or type(source.raw) is not tuple: raise ValueError('Expected immutable captured source')
    if mode not in ALGORITHMS: raise ValueError('Unknown scoped forecast mode')
    if not isinstance(correction_reason, str) or len(correction_reason) > 1000: raise ValueError('Invalid bounded correction reason')
    if not isinstance(season, Decimal) or not season.is_finite() or not Decimal('0.1') <= season <= 5: raise ValueError('Invalid exact season multiplier')
    if mode == 'seasonal' and season != 1: raise ValueError('Seasonal mode requires scalar multiplier1')
    if manual_profile is not None:
        if mode != 'seasonal': raise ValueError('Monthly profile requires seasonal mode')
        seasonal.validate_manual(manual_profile)
    if manual_daily is not None and (not isinstance(manual_daily, Decimal) or not manual_daily.is_finite() or not 0 <= manual_daily <= 1_000_000 or not 3 <= len(correction_reason.strip()) <= 1000):
        raise ValueError('Manual daily requires an exact bounded value and reason')
    # Validate even directly constructed sources rather than trusting callers.
    checked = capture(source.raw, source.scope, source.as_of, source.timezone, source.starts_on)
    if source.blocker is not None:
        if source.blocker not in ('source_row_limit_exceeded', 'source_bytes_limit_exceeded', 'invalid_source_values', 'duplicate_daily_account_source', 'aggregated_daily_units_limit_exceeded'): raise ValueError('Unknown source blocker')
        checked = CapturedSource(source.scope, source.as_of, source.timezone, source.starts_on, (), source.blocker)
    try: observations, coverage = _aggregate(checked.raw, checked.as_of, training_days)
    except ValueError:
        checked = CapturedSource(source.scope, source.as_of, source.timezone, source.starts_on, (), 'aggregated_daily_units_limit_exceeded')
        observations, coverage = _aggregate((), checked.as_of, training_days)
    predicted = _predict(observations, checked.as_of, mode, season, manual_profile, training_days)
    reliable = bool(predicted['reliable']) and checked.blocker is None
    daily = manual_daily if manual_daily is not None and reliable else Decimal(predicted['daily'])
    daily_forecast = [{'day': (checked.as_of+timedelta(days=index)).isoformat(), 'units': format(daily, '.6f')} for index in range(84)] if reliable and (mode == 'baseline' or manual_daily is not None) else (predicted.get('daily_forecast', []) if reliable else [])
    return {'algorithm_version': ALGORITHMS[mode], 'state': 'available' if reliable else 'insufficient_data',
        'source': {**source_dict(checked), 'source_hash': source_hash(checked), 'complete_within_declared_bounds': checked.blocker is None},
        'coverage': coverage, 'forecast': {**predicted, 'daily': format(daily, '.6f') if reliable else None,
            'weeks': ([format(daily*7, '.6f')]*12 if mode == 'baseline' or manual_daily is not None else predicted['weeks']) if reliable else [],
            'daily_forecast': daily_forecast,
            'reliable': reliable, 'manual_daily_applied': manual_daily is not None and reliable,
            'correction_reason': correction_reason.strip() if manual_daily is not None else ''},
        'backtest': _backtest(checked, mode, training_days), 'inventory': _inventory(inventory, checked.as_of),
        'recommendation_integrated': False, 'external_writes': False}


def freeze(source, mode, **scenario):
    result = forecast(source, mode, **scenario)
    profile = scenario.get('manual_profile'); inv = scenario.get('inventory')
    inputs = {'mode': mode, 'season': str(scenario.get('season', Decimal(1))),
        'manual_daily': str(scenario['manual_daily']) if scenario.get('manual_daily') is not None else None,
        'correction_reason': scenario.get('correction_reason', ''),
        'manual_profile': {'factors': [str(value) for value in profile.factors], 'source': profile.source, 'version': profile.version,
            'effective_from': profile.effective_from.isoformat(), 'effective_until': profile.effective_until.isoformat()} if profile else None,
        'inventory': {'registered': str(inv.registered) if inv.registered is not None else None,
            'available': str(inv.available) if inv.available is not None else None, 'in_transit': str(inv.in_transit) if inv.in_transit is not None else None,
            'as_of': inv.as_of.isoformat() if inv.as_of else None, 'consistent': inv.consistent} if inv else None}
    if 'training_days' in scenario:
        inputs['training_days'] = scenario['training_days']
    snapshot = {'algorithm_version': ALGORITHMS[mode], 'inputs': inputs, 'result': result}
    if len(_json(snapshot).encode('utf-8')) > MAX_BYTES: raise ValueError('Frozen scoped source/report exceeds2MiB')
    return snapshot


def replay(snapshot):
    inputs = snapshot['inputs']; mode = inputs['mode']
    if snapshot['algorithm_version'] != ALGORITHMS.get(mode): raise ValueError('Unsupported scoped replay algorithm')
    saved = snapshot['result']['source']; scope = Scope(**saved['scope'])
    source = CapturedSource(scope, date.fromisoformat(saved['as_of']), saved['timezone'], date.fromisoformat(saved['from']),
        tuple(RawObservation(date.fromisoformat(row[0]), *row[1:]) for row in saved['raw']), saved['blocker'])
    profile = inputs['manual_profile']; inv = inputs['inventory']
    if profile: profile = seasonal.ManualProfile(tuple(Decimal(value) for value in profile['factors']), profile['source'], profile['version'], date.fromisoformat(profile['effective_from']), date.fromisoformat(profile['effective_until']))
    if inv: inv = GlobalInventory(*(Decimal(inv[key]) if inv[key] is not None else None for key in ('registered', 'available', 'in_transit')), date.fromisoformat(inv['as_of']) if inv['as_of'] else None, inv['consistent'])
    result = forecast(source, mode, season=Decimal(inputs['season']), manual_daily=Decimal(inputs['manual_daily']) if inputs['manual_daily'] is not None else None,
        correction_reason=inputs['correction_reason'], manual_profile=profile, inventory=inv,
        training_days=inputs.get('training_days', seasonal.TRAINING_DAYS))
    return {'matches': result == snapshot['result'], 'result': result, 'scope': 'frozen_scoped_source_no_current_database_reads'}
