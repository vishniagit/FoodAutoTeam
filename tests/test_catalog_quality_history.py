from dataclasses import FrozenInstanceError, replace
from datetime import date, datetime, timezone
import json
from zoneinfo import ZoneInfo

import pytest

from apps.api.services.catalog_quality_history import (
    Basis, ImportDefect, StructuralSKU, capture, compare_weeks,
)

BASIS = Basis('nonarchived_catalog', 'calendar-v1', 'Europe/Moscow',
              (('onec', 'finance'), ('WB', 'marketplace_manager')), 'product_manager')
AT = datetime(2026, 10, 5, 22, tzinfo=timezone.utc)


def sku(identity='a', confirmed=(), **changes):
    return replace(StructuralSKU(identity, 'active', ('WB',), ('onec', 'WB'), confirmed, False, False), **changes)


def point(skus=(), defects=(), at=AT, **changes):
    return capture(tuple(skus), tuple(defects), changes.pop('basis', BASIS), captured_at=at,
                   business_date=at.astimezone(ZoneInfo('Europe/Moscow')).date(),
                   source_complete=changes.pop('source_complete', True), **changes)


def test_actual_required_rules_and_separate_denominators():
    result = point([sku('a'), sku('b', ('onec', 'WB')), sku('archived', status='archived')],
                   [ImportDefect('d1', 'open', 'link_conflict', 'buyer'),
                    ImportDefect('d2', 'resolved', 'link_conflict', 'buyer')])
    assert (result.sku_total, result.sku_complete, result.complete_pct) == (2, 1, '50.0')
    assert result.import_total == 2
    assert result.sku_defects == (('sku_link_missing', 'WB', 'marketplace_manager', 1),
                                  ('sku_link_missing', 'onec', 'finance', 1))
    assert result.import_defects == (('open', 'link_conflict', 'buyer', 1),
                                     ('resolved', 'link_conflict', 'buyer', 1))


def test_compliance_false_is_classified_unknown_is_defect_not_link_percentage():
    result = point([sku(confirmed=('onec', 'WB'), is_marked=None)])
    assert result.complete_pct == '100.0'
    assert result.sku_defects == (('compliance_unclassified', '', 'product_manager', 1),)


def test_empty_completeness_undefined_not_zero():
    result = point()
    assert result.sku_total == 0 and result.complete_pct is None
    assert result.import_total == 0 and result.state == 'measured'


def test_decimal_percentage_and_primitive_json_have_no_private_fields():
    result = point([sku('a', ('onec', 'WB')), sku('b'), sku('c')])
    assert result.complete_pct == '33.3'
    payload = result.primitive()
    json.dumps(payload, allow_nan=False)
    assert payload['business_date'] == '2026-10-06'
    assert payload['week_start'] == '2026-10-05'
    assert payload['measurement'] == 'point_in_time_not_weekly_average'
    text = json.dumps(payload)
    for forbidden in ('cost', 'price', 'actor', 'assignee', 'secret_ref', 'external_id'):
        assert forbidden not in text


def test_frozen_inputs_and_points():
    with pytest.raises(FrozenInstanceError):
        sku().status = 'archived'
    with pytest.raises(FrozenInstanceError):
        point().sku_total = 1


def test_hash_order_independent_and_structural_change_sensitive():
    first = point([sku('a'), sku('b')])
    second = point([sku('b', required_systems=('WB', 'onec')), sku('a')],
                   basis=replace(BASIS, link_owner_roles=tuple(reversed(BASIS.link_owner_roles))))
    assert first.source_hash == second.source_hash and first.cohort_hash == second.cohort_hash
    assert point([sku('a', ('onec',)), sku('b')]).source_hash != first.source_hash
    assert point([sku('a', channels=()), sku('b')]).cohort_hash != first.cohort_hash
    assert point([sku('a'), sku('b')], at=datetime(2026, 10, 6, 22, tzinfo=timezone.utc)).source_hash == first.source_hash


@pytest.mark.parametrize('args', [
    {'source_complete': False}, {'skus': tuple(sku(str(i)) for i in range(5001))},
    {'defects': tuple(ImportDefect(str(i), 'open', 'link_conflict', 'buyer') for i in range(10001))},
])
def test_caps_never_compute_partial_counts(args):
    result = point(**args)
    assert result.state == 'insufficient_data'
    assert result.sku_total is result.sku_complete is result.complete_pct is result.import_total is None
    assert result.sku_defects == result.import_defects == () and result.cohort_hash == ''


@pytest.mark.parametrize('rows', [[sku(), sku()], [sku(required_systems=('Ozon',))]])
def test_duplicate_and_missing_owner_rules_rejected(rows):
    with pytest.raises(ValueError):
        point(rows)


@pytest.mark.parametrize('factory', [
    lambda: sku(is_marked=1), lambda: sku(channels=('WB', 'WB')),
    lambda: ImportDefect('d', 'pending', 'link_conflict', 'buyer'),
    lambda: ImportDefect('d', 'open', 'bad text', 'buyer'),
    lambda: replace(BASIS, link_owner_roles=(('onec', 'finance'), ('onec', 'buyer'))),
])
def test_invalid_structural_inputs_rejected(factory):
    with pytest.raises(ValueError):
        factory()


def test_local_calendar_mismatch_and_naive_time_rejected():
    with pytest.raises(ValueError):
        capture((), (), BASIS, captured_at=AT, business_date=date(2026, 10, 5), source_complete=True)
    with pytest.raises(ValueError):
        point(at=AT.replace(tzinfo=None))


def test_weeks_missing_are_null_latest_point_and_real_adjacent_delta():
    previous = point([sku()], at=datetime(2026, 9, 30, 10, tzinfo=timezone.utc))
    early = point([sku()], at=datetime(2026, 10, 5, 10, tzinfo=timezone.utc))
    current = point([sku(confirmed=('onec', 'WB'))])
    history = compare_weeks((previous, current, early), as_of=AT, timezone_name='Europe/Moscow', weeks=3)
    oldest, middle, newest = history['weeks']
    assert oldest['point'] is None and oldest['comparison_missing_reason'] == 'missing_week'
    assert newest['point']['source_hash'] == current.source_hash
    assert newest['completeness_delta_percentage_points'] == '100.0'
    assert newest['current_week_partial'] is True and middle['current_week_partial'] is False
    assert history['causal_claim'] is False


def test_gap_and_changed_cohort_not_compared():
    prior = point([sku()], at=datetime(2026, 9, 30, 10, tzinfo=timezone.utc))
    changed = point([sku('different', ('onec', 'WB'))])
    result = compare_weeks((prior, changed), as_of=AT, timezone_name='Europe/Moscow', weeks=1)['weeks'][0]
    assert result['completeness_delta_percentage_points'] is None
    assert result['comparison_missing_reason'] == 'incompatible_basis_or_cohort'
    ancient = point([sku()], at=datetime(2026, 9, 20, 10, tzinfo=timezone.utc))
    result = compare_weeks((ancient, changed), as_of=AT, timezone_name='Europe/Moscow', weeks=1)['weeks'][0]
    assert result['comparison_missing_reason'] == 'no_previous_week'


def test_future_and_different_calendar_points_not_mixed():
    with pytest.raises(ValueError):
        compare_weeks((point(),), as_of=AT.replace(hour=21), timezone_name='Europe/Moscow')
    with pytest.raises(ValueError):
        compare_weeks((point(),), as_of=AT, timezone_name='UTC')
    with pytest.raises(ValueError):
        compare_weeks((), as_of=AT, timezone_name='Europe/Moscow', weeks=13)


def test_iso_week_at_year_boundary_uses_actual_monday():
    at = datetime(2026, 12, 31, 22, tzinfo=timezone.utc)
    value = point([sku()], at=at)
    assert value.business_date == date(2027, 1, 1)
    assert value.week_start == date(2026, 12, 28)
    weeks = compare_weeks((value,), as_of=at, timezone_name='Europe/Moscow', weeks=2)['weeks']
    assert [row['week_start'] for row in weeks] == ['2026-12-21', '2026-12-28']


def test_incomplete_and_empty_have_different_comparison_reasons():
    prior = point(at=datetime(2026, 9, 30, 10, tzinfo=timezone.utc))
    result = compare_weeks((prior, point()), as_of=AT, timezone_name='Europe/Moscow', weeks=1)['weeks'][0]
    assert result['comparison_missing_reason'] == 'undefined_completeness'
    result = compare_weeks((prior, point(source_complete=False)), as_of=AT, timezone_name='Europe/Moscow', weeks=1)['weeks'][0]
    assert result['comparison_missing_reason'] == 'insufficient_sources'


def test_changed_calendar_basis_blocks_comparison_even_same_timezone():
    prior = point([sku()], at=datetime(2026, 9, 30, 10, tzinfo=timezone.utc))
    current = point([sku()], basis=replace(BASIS, calendar_basis='calendar-v2'))
    result = compare_weeks((prior, current), as_of=AT, timezone_name='Europe/Moscow', weeks=1)['weeks'][0]
    assert result['comparison_missing_reason'] == 'incompatible_basis_or_cohort'
