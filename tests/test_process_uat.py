from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
import json

import pytest

from apps.api.services.process_uat import (
    Evidence, FrozenMap, Lane, Mapping, Node, Plan, PromptSource, Scenario, attest, coverage,
)

AT = datetime(2026, 10, 6, 12, tzinfo=timezone.utc)


def source():
    return FrozenMap('map', 'version1', 1, 'a' * 64,
        tuple(Node(f'n{i}', 'userTask', 'process') for i in range(5)),
        (Lane('lane', 'process', 'buyer', tuple(f'n{i}' for i in range(5))),),
        tuple(Mapping(f'n{i}', 'supplier_rfq', 'b' * 64, PromptSource('source14.2', 'family', 1, 'c' * 64)) for i in range(5)))


def plan():
    return Plan('buyer', source(), tuple(Scenario(f'case{i}', f'n{i}', 'Ручная проверка запроса',
        'Предпросмотр не отправляет письмо', 'Сценарий задан тестировщиком') for i in range(5)))


def record(value=None, **changes):
    value = value or plan()
    args = {'case_id': 'case0', 'verdict': 'pass', 'observation': 'Проверено в локальном интерфейсе',
            'source_note': 'Ручной тест', 'observed_at': AT, 'now': AT,
            'actor_subject': 'oidc-subject', 'actor_roles': ('buyer',), 'demo': True,
            'expected_sequence': 0, 'expected_plan_hash': value.fingerprint, 'source_current': True}
    args.update(changes)
    return attest(value, **args)


def test_actual_case_role_and_source_references_and_no_acceptance_claim():
    value = plan()
    output = value.primitive()
    assert len(output['scenarios']) == 5 and output['source']['source_sha256'] == 'a' * 64
    assert output['company_accepted'] is False
    assert output['role_basis'] == 'declared_lane_role_not_full_RACI'
    json.dumps(output, allow_nan=False)


def test_plan_hash_order_canonical_and_source_mapping_changes_invalidate():
    value = plan()
    reordered = replace(value, scenarios=tuple(reversed(value.scenarios)), source=replace(value.source,
        nodes=tuple(reversed(value.source.nodes)), mappings=tuple(reversed(value.source.mappings)),
        lanes=(replace(value.source.lanes[0], node_ids=tuple(reversed(value.source.lanes[0].node_ids))),)))
    assert reordered.fingerprint == value.fingerprint
    mapping = replace(value.source.mappings[0], prompt=replace(value.source.mappings[0].prompt, family_version=2))
    changed = replace(value, source=replace(value.source, mappings=(mapping, *value.source.mappings[1:])))
    assert changed.fingerprint != value.fingerprint
    assert replace(value, source=replace(value.source, source_sha256='d' * 64)).fingerprint != value.fingerprint


def test_immutable_correction_sequence_preserves_prior_fail_and_own_actor():
    value = plan()
    first = record(value, verdict='fail')
    second = record(value, expected_sequence=1, previous=first, actor_subject='another-buyer')
    assert first.verdict == 'fail' and second.verdict == 'pass'
    assert second.previous_fingerprint == first.fingerprint and second.sequence == 2
    assert second.actor_subject == 'another-buyer'
    with pytest.raises(FrozenInstanceError):
        first.verdict = 'pass'
    with pytest.raises(FrozenInstanceError):
        value.role = 'head'


def test_attestation_retry_hash_stable_excludes_recording_clock():
    first = record()
    second = record(now=AT + timedelta(hours=1))
    assert first.fingerprint == second.fingerprint
    assert first.primitive()['effect_hours'] is None and first.primitive()['company_accepted'] is False
    assert first.primitive()['demo'] is True


@pytest.mark.parametrize('changes', [
    {'source_current': False}, {'source_current': 1}, {'expected_plan_hash': 'e' * 64},
    {'expected_sequence': True}, {'expected_sequence': 1}, {'case_id': 'missing'},
    {'actor_roles': ('admin',)}, {'actor_roles': ['buyer']}, {'verdict': 'approved'},
    {'observed_at': AT + timedelta(seconds=1)}, {'observed_at': AT.replace(tzinfo=None)},
    {'observed_at': AT.replace(year=1999)}, {'observation': 'x' * 4001}, {'source_note': 'x' * 501},
])
def test_invalid_or_stale_attestation_is_rejected(changes):
    with pytest.raises(ValueError):
        record(**changes)


def test_wrong_previous_case_or_plan_and_sequence_fail_closed():
    value = plan()
    first = record(value)
    with pytest.raises(ValueError):
        record(value, case_id='case1', previous=first, expected_sequence=1)
    changed = replace(value, scenarios=(replace(value.scenarios[0], expected_outcome='Другой ожидаемый результат'), *value.scenarios[1:]))
    with pytest.raises(ValueError):
        record(changed, previous=first, expected_sequence=1)
    with pytest.raises(ValueError):
        record(value, previous=first, expected_sequence=0)


def test_coverage_distinguishes_missing_not_checked_and_stale_without_actual_notes():
    value = plan()
    passed = record(value)
    unchecked = record(value, case_id='case1', verdict='not_checked', observation='Проверка ещё не выполнена')
    result = coverage(value, (passed, unchecked), source_current=True)
    assert result['counts'] == {'pass': 1, 'fail': 0, 'not_checked': 1, 'missing': 3, 'stale': 0}
    assert result['latest_demo_count'] == 2 and result['cases'][0]['demo'] is True
    assert 'oidc-subject' not in json.dumps(result) and 'observations' not in result
    result = coverage(value, (passed, unchecked), source_current=False)
    assert result['counts'] == {'pass': 0, 'fail': 0, 'not_checked': 0, 'missing': 3, 'stale': 2}
    assert result['company_accepted'] is False and result['effect_hours'] is None


def test_corrective_summary_latest_sequence_not_observation_date():
    value = plan()
    first = record(value, verdict='fail')
    second = record(value, previous=first, expected_sequence=1, observed_at=AT - timedelta(days=1))
    result = coverage(value, (second, first), source_current=True)
    assert result['counts']['pass'] == 1 and result['counts']['fail'] == 0
    with pytest.raises(ValueError):
        coverage(value, (second,), source_current=True)
    with pytest.raises(ValueError):
        coverage(value, (first, first), source_current=True)


@pytest.mark.parametrize('mutation', ['wrong_lane', 'ambiguous_lane', 'unmapped', 'unsupported', 'missing_node'])
def test_scenario_unmapped_or_ambiguous_sources_never_accepted(mutation):
    value = source()
    if mutation == 'wrong_lane': value = replace(value, lanes=(replace(value.lanes[0], role='finance'),))
    elif mutation == 'ambiguous_lane': value = replace(value, lanes=(*value.lanes, Lane('duplicate', 'process', 'buyer', ('n0',))))
    elif mutation == 'unmapped': value = replace(value, mappings=value.mappings[1:])
    elif mutation == 'unsupported': value = replace(value, nodes=(replace(value.nodes[0], kind='scriptTask'), *value.nodes[1:]))
    scenarios = plan().scenarios
    if mutation == 'missing_node': scenarios = (replace(scenarios[0], node_id='absent'), *scenarios[1:])
    with pytest.raises(ValueError):
        Plan('buyer', value, scenarios)


@pytest.mark.parametrize('count', [0, 4, 11])
def test_role_plan_scenario_bounds(count):
    cases = tuple(Scenario(f'case{i}', 'n0', 'Ручная проверка', 'Ожидается результат', 'Ручной источник') for i in range(count))
    with pytest.raises(ValueError):
        Plan('buyer', source(), cases)


def test_map_size_duplicate_crossprocess_and_prompt_fallback_rejected():
    with pytest.raises(ValueError):
        replace(source(), nodes=tuple(Node(f'node{i}', 'userTask', 'process') for i in range(501)))
    with pytest.raises(ValueError):
        replace(source(), nodes=(*source().nodes, source().nodes[0]))
    with pytest.raises(ValueError):
        replace(source(), lanes=(replace(source().lanes[0], process_id='other'),))
    with pytest.raises(ValueError):
        PromptSource('manual source', family_id='family', family_version=1)
    with pytest.raises(ValueError):
        replace(source(), number=True)


def test_explicit_manual_prompt_source_is_not_silent_missing_family_fallback():
    value = source()
    mapping = replace(value.mappings[0], prompt=PromptSource('source14.2 manual checked reference'))
    result = replace(plan(), source=replace(value, mappings=(mapping, *value.mappings[1:])))
    assert result.source.mappings[0].prompt.family_id is None
    assert result.fingerprint != plan().fingerprint


def test_coverage_rejects_incompatible_role_history_and_bounded_input():
    value = plan()
    evidence = record(value)
    with pytest.raises(ValueError):
        coverage(value, (replace(evidence, actor_role='finance'),), source_current=True)
    with pytest.raises(ValueError):
        coverage(value, (evidence,) * 1001, source_current=True)
    with pytest.raises(ValueError):
        coverage(value, (evidence,), source_current=1)
    with pytest.raises(ValueError):
        Evidence(value.fingerprint, 'case0', 2, None, 'pass', 'Observation', 'Source', AT, 'subject', 'buyer', False)
