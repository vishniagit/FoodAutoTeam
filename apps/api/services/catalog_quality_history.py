"""Pure point-in-time catalog quality, not weekly averages or company acceptance.

Callers provide tenant-scoped complete structural projections and actual owner
rules. No prices, personal names, external identifiers or private-source hashes
are accepted by these typed inputs. Persistence and authorization are separate.
"""
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
import hashlib
import json
import re
from zoneinfo import ZoneInfo

ALGORITHM = 'catalog-quality-point-v1'
MAX_SKUS = 5000
MAX_DEFECTS = 10000


def _code(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}', value):
        raise ValueError('Expected bounded structural code')


def _codes(values: tuple[str, ...]) -> None:
    if not isinstance(values, tuple) or len(values) > 64 or len(set(values)) != len(values):
        raise ValueError('Expected unique bounded code tuple')
    for value in values:
        _code(value)


@dataclass(frozen=True)
class StructuralSKU:
    id: str
    status: str
    channels: tuple[str, ...]
    required_systems: tuple[str, ...]
    confirmed_systems: tuple[str, ...]
    is_marked: bool | None
    is_vet_controlled: bool | None

    def __post_init__(self) -> None:
        _code(self.id)
        _code(self.status)
        for values in (self.channels, self.required_systems, self.confirmed_systems):
            _codes(values)
        if any(value is not None and type(value) is not bool for value in (self.is_marked, self.is_vet_controlled)):
            raise ValueError('Compliance must be explicit boolean or unknown')


@dataclass(frozen=True)
class ImportDefect:
    id: str
    status: str
    kind: str
    effective_owner_role: str

    def __post_init__(self) -> None:
        for value in (self.id, self.kind, self.effective_owner_role):
            _code(value)
        if self.status not in ('open', 'resolved', 'dismissed'):
            raise ValueError('Unknown import defect state')


@dataclass(frozen=True)
class Basis:
    scope: str
    calendar_basis: str
    timezone: str
    link_owner_roles: tuple[tuple[str, str], ...]
    compliance_owner_role: str

    def __post_init__(self) -> None:
        for value in (self.scope, self.calendar_basis, self.compliance_owner_role):
            _code(value)
        ZoneInfo(self.timezone)
        if not isinstance(self.link_owner_roles, tuple) or len(self.link_owner_roles) > 64:
            raise ValueError('Expected bounded explicit owner rules')
        seen = set()
        for pair in self.link_owner_roles:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise ValueError('Expected system/role pair')
            system, role = pair
            _code(system)
            _code(role)
            if system in seen:
                raise ValueError('Duplicate owner rule')
            seen.add(system)


@dataclass(frozen=True)
class QualityPoint:
    captured_at: datetime
    business_date: date
    week_start: date
    basis: Basis
    source_hash: str
    cohort_hash: str
    state: str
    reasons: tuple[str, ...]
    sku_total: int | None
    sku_complete: int | None
    complete_pct: str | None
    sku_defects: tuple[tuple[str, str, str, int], ...]
    import_total: int | None
    import_defects: tuple[tuple[str, str, str, int], ...]
    algorithm: str = ALGORITHM

    def primitive(self) -> dict:
        result = asdict(self)
        result.update(captured_at=self.captured_at.isoformat(), business_date=self.business_date.isoformat(),
                      week_start=self.week_start.isoformat(), freshness='captured_registered_facts_not_external_verification',
                      measurement='point_in_time_not_weekly_average',
                      completeness_display='percentage_rounded_to_0.1_half_even',
                      sku_defects=[{'kind': kind, 'system': system, 'owner_role': role, 'count': count}
                                   for kind, system, role, count in self.sku_defects],
                      import_defects=[{'state': state, 'kind': kind, 'owner_role': role, 'count': count}
                                      for state, kind, role, count in self.import_defects])
        # Convert immutable tuples to ordinary JSON containers without exposing
        # any new fields; Decimal percentages are already exact strings.
        return json.loads(json.dumps(result))


def _hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def capture(skus: tuple[StructuralSKU, ...], defects: tuple[ImportDefect, ...], basis: Basis, *,
            captured_at: datetime, business_date: date, source_complete: bool) -> QualityPoint:
    if not isinstance(basis, Basis) or not isinstance(skus, tuple) or not isinstance(defects, tuple):
        raise ValueError('Expected frozen structural inputs')
    if type(captured_at) is not datetime or captured_at.tzinfo is None or captured_at.utcoffset() is None:
        raise ValueError('Capture timestamp must be timezone aware')
    if type(business_date) is not date or captured_at.astimezone(ZoneInfo(basis.timezone)).date() != business_date:
        raise ValueError('Business date must match supplied calendar timezone')
    if type(source_complete) is not bool:
        raise ValueError('Source completeness must be explicit')
    captured_at = captured_at.astimezone(timezone.utc)
    week = business_date - timedelta(days=business_date.weekday())
    reasons = tuple(reason for condition, reason in ((not source_complete, 'incomplete_sources'),
        (len(skus) > MAX_SKUS, 'sku_source_limit_exceeded'), (len(defects) > MAX_DEFECTS, 'import_source_limit_exceeded')) if condition)
    if reasons:
        # Do not hash a partial cohort or traverse arbitrarily oversized inputs.
        return QualityPoint(captured_at, business_date, week, basis,
            _hash({'basis': asdict(basis), 'reasons': reasons, 'sku_rows': len(skus), 'import_rows': len(defects)}),
            '', 'insufficient_data', reasons, None, None, None, (), None, ())
    if any(not isinstance(row, StructuralSKU) for row in skus) or any(not isinstance(row, ImportDefect) for row in defects):
        raise ValueError('Expected typed rows')
    if len({row.id for row in skus}) != len(skus) or len({row.id for row in defects}) != len(defects):
        raise ValueError('Duplicate structural identity')
    if len({row.kind for row in defects}) > 64 or len({row.effective_owner_role for row in defects}) > 64:
        raise ValueError('Too many grouping codes')
    owners = dict(basis.link_owner_roles)
    active = sorted((row for row in skus if row.status != 'archived'), key=lambda row: row.id)
    if any(system not in owners for row in active for system in row.required_systems):
        raise ValueError('Every required system needs an explicit owner rule')
    complete = 0
    sku_groups: dict[tuple[str, str, str], int] = {}
    for row in active:
        missing = set(row.required_systems) - set(row.confirmed_systems)
        complete += not missing
        for system in missing:
            key = ('sku_link_missing', system, owners[system])
            sku_groups[key] = sku_groups.get(key, 0) + 1
        if row.is_marked is None or row.is_vet_controlled is None:
            key = ('compliance_unclassified', '', basis.compliance_owner_role)
            sku_groups[key] = sku_groups.get(key, 0) + 1
    import_groups: dict[tuple[str, str, str], int] = {}
    for row in defects:
        key = (row.status, row.kind, row.effective_owner_role)
        import_groups[key] = import_groups.get(key, 0) + 1
    with localcontext() as context:
        context.prec = 40
        percentage = format((Decimal(complete) * 100 / len(active)).quantize(Decimal('0.1')), 'f') if active else None
    canonical_skus = [asdict(row) | {field: sorted(getattr(row, field)) for field in
                      ('channels', 'required_systems', 'confirmed_systems')} for row in active]
    canonical_defects = [asdict(row) for row in sorted(defects, key=lambda row: row.id)]
    canonical_basis = asdict(basis) | {'link_owner_roles': sorted(basis.link_owner_roles)}
    return QualityPoint(captured_at, business_date, week, basis,
        _hash({'basis': canonical_basis, 'skus': canonical_skus, 'import_defects': canonical_defects}),
        _hash([{key: row[key] for key in ('id', 'status', 'channels', 'required_systems')} for row in canonical_skus]),
        'measured', (), len(active), complete, percentage,
        tuple((*key, value) for key, value in sorted(sku_groups.items())), len(defects),
        tuple((*key, value) for key, value in sorted(import_groups.items())))


def compare_weeks(points: tuple[QualityPoint, ...], *, as_of: datetime, timezone_name: str, weeks: int = 12) -> dict:
    if type(weeks) is not int or not 1 <= weeks <= 12 or not isinstance(points, tuple) or len(points) > 500:
        raise ValueError('Expected up to 500 points and 1..12 weeks')
    if type(as_of) is not datetime or as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError('Comparison timestamp must be aware')
    today = as_of.astimezone(ZoneInfo(timezone_name)).date()
    current_week = today - timedelta(days=today.weekday())
    by_week: dict[date, QualityPoint] = {}
    for point in points:
        if not isinstance(point, QualityPoint) or point.captured_at > as_of:
            raise ValueError('Future or untyped point')
        if point.basis.timezone != timezone_name:
            raise ValueError('History requires one explicit calendar timezone')
        old = by_week.get(point.week_start)
        if old is None or (point.captured_at, point.source_hash) > (old.captured_at, old.source_hash):
            by_week[point.week_start] = point
    rows = []
    for offset in reversed(range(weeks)):
        week = current_week - timedelta(weeks=offset)
        point, previous = by_week.get(week), by_week.get(week - timedelta(weeks=1))
        delta = None
        reason = 'missing_week' if point is None else 'no_previous_week'
        if point is not None and previous is not None:
            current_basis = asdict(point.basis) | {'link_owner_roles': sorted(point.basis.link_owner_roles)}
            previous_basis = asdict(previous.basis) | {'link_owner_roles': sorted(previous.basis.link_owner_roles)}
            compatible = (point.algorithm, current_basis, point.cohort_hash) == (previous.algorithm, previous_basis, previous.cohort_hash)
            if point.state != 'measured' or previous.state != 'measured':
                reason = 'insufficient_sources'
            elif not compatible:
                reason = 'incompatible_basis_or_cohort'
            elif point.complete_pct is None or previous.complete_pct is None:
                reason = 'undefined_completeness'
            else:
                delta = format(Decimal(point.complete_pct) - Decimal(previous.complete_pct), 'f')
                reason = None
        rows.append({'week_start': week.isoformat(), 'current_week_partial': week == current_week,
                     'point': point.primitive() if point else None, 'completeness_delta_percentage_points': delta,
                     'comparison_missing_reason': reason})
    return {'as_of': as_of.isoformat(), 'timezone': timezone_name, 'weeks': rows,
            'basis': 'latest_captured_point_per_week_not_weekly_average',
            'delta_basis': 'difference_of_displayed_completeness_percentages', 'causal_claim': False}
