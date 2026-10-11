"""Pure manual role UAT evidence, never execution or company acceptance.

The caller must establish tenant ownership, actor permissions, authoritative
source currency and append-sequence CAS in its transaction. This module neither
infers real company scenarios nor treats lane-role declarations as full RACI.
"""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import re

ALGORITHM = 'manual-role-uat-v1'
ROLES = frozenset({'head', 'product_manager', 'analyst', 'buyer', 'logistician', 'designer', 'marketplace_manager', 'finance'})
TASK_KINDS = frozenset({'task', 'userTask', 'manualTask'})


def _text(value: str, maximum: int, minimum: int = 1) -> None:
    if not isinstance(value, str) or not minimum <= len(value) <= maximum or value != value.strip() or any(ord(c) < 32 and c not in '\n\t' for c in value):
        raise ValueError('Expected bounded explicit text')


def _identity(value: str) -> None:
    _text(value, 120)
    if any(c.isspace() for c in value):
        raise ValueError('Identifier cannot contain whitespace')


def _sha(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
        raise ValueError('Expected exact source SHA256')


def _version(value: int) -> None:
    if type(value) is not int or value < 1 or value > 1000000000:
        raise ValueError('Expected positive bounded strict version')


def _at(value: datetime) -> datetime:
    if type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None or not 2000 <= value.year <= 2100:
        raise ValueError('Expected aware timestamp in 2000..2100')
    result = value.astimezone(timezone.utc)
    if not 2000 <= result.year <= 2100:
        raise ValueError('UTC timestamp outside supported dates')
    return result


def _hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    process_id: str

    def __post_init__(self) -> None:
        _identity(self.id)
        _identity(self.kind)
        _identity(self.process_id)


@dataclass(frozen=True)
class Lane:
    id: str
    process_id: str
    role: str
    node_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _identity(self.id)
        _identity(self.process_id)
        if self.role not in ROLES or not isinstance(self.node_ids, tuple) or len(self.node_ids) > 500 or len(set(self.node_ids)) != len(self.node_ids):
            raise ValueError('Expected explicitly mapped business lane role and unique node references')
        for value in self.node_ids:
            _identity(value)


@dataclass(frozen=True)
class PromptSource:
    source_ref: str
    family_id: str | None = None
    family_version: int | None = None
    family_hash: str | None = None

    def __post_init__(self) -> None:
        _text(self.source_ref, 500, 3)
        supplied = (self.family_id is not None, self.family_version is not None, self.family_hash is not None)
        if any(supplied) and not all(supplied):
            raise ValueError('Prompt family binding must be complete; no fallback')
        if self.family_id is not None:
            _identity(self.family_id)
            _version(self.family_version)
            _sha(self.family_hash)


@dataclass(frozen=True)
class Mapping:
    node_id: str
    task_type_code: str
    catalog_hash: str
    prompt: PromptSource

    def __post_init__(self) -> None:
        _identity(self.node_id)
        _identity(self.task_type_code)
        _sha(self.catalog_hash)
        if not isinstance(self.prompt, PromptSource):
            raise ValueError('Explicit implementing prompt source required')


@dataclass(frozen=True)
class FrozenMap:
    map_id: str
    version_id: str
    number: int
    source_sha256: str
    nodes: tuple[Node, ...]
    lanes: tuple[Lane, ...]
    mappings: tuple[Mapping, ...]

    def __post_init__(self) -> None:
        _identity(self.map_id)
        _identity(self.version_id)
        _version(self.number)
        _sha(self.source_sha256)
        for rows, kind, bound in ((self.nodes, Node, 500), (self.lanes, Lane, 200), (self.mappings, Mapping, 500)):
            if not isinstance(rows, tuple) or len(rows) > bound or any(not isinstance(row, kind) for row in rows):
                raise ValueError('Expected bounded frozen map projections')
        if len({row.id for row in self.nodes}) != len(self.nodes) or len({row.id for row in self.lanes}) != len(self.lanes) or len({row.node_id for row in self.mappings}) != len(self.mappings):
            raise ValueError('Duplicate node, lane or mapping')
        nodes = {row.id: row for row in self.nodes}
        if sum(len(row.node_ids) for row in self.lanes) > 1000:
            raise ValueError('Too many lane references')
        for lane in self.lanes:
            if any(identity not in nodes or nodes[identity].process_id != lane.process_id for identity in lane.node_ids):
                raise ValueError('Lane references missing node or another process')
        if any(row.node_id not in nodes for row in self.mappings):
            raise ValueError('Mapping references missing node')

    def primitive(self) -> dict:
        value = asdict(self)
        value['nodes'] = sorted(value['nodes'], key=lambda row: row['id'])
        value['lanes'] = sorted(({**row, 'node_ids': sorted(row['node_ids'])} for row in value['lanes']), key=lambda row: row['id'])
        value['mappings'] = sorted(value['mappings'], key=lambda row: row['node_id'])
        return json.loads(json.dumps(value))


@dataclass(frozen=True)
class Scenario:
    case_id: str
    node_id: str
    action: str
    expected_outcome: str
    source_note: str

    def __post_init__(self) -> None:
        _identity(self.case_id)
        _identity(self.node_id)
        _text(self.action, 4000, 3)
        _text(self.expected_outcome, 4000, 3)
        _text(self.source_note, 500, 3)


@dataclass(frozen=True)
class Plan:
    role: str
    source: FrozenMap
    scenarios: tuple[Scenario, ...]

    def __post_init__(self) -> None:
        if self.role not in ROLES or not isinstance(self.source, FrozenMap) or not isinstance(self.scenarios, tuple) or not 5 <= len(self.scenarios) <= 10 or any(not isinstance(row, Scenario) for row in self.scenarios):
            raise ValueError('Provide 5..10 actual manually authored scenarios for a business role')
        if len({row.case_id for row in self.scenarios}) != len(self.scenarios):
            raise ValueError('Duplicate scenario identity')
        nodes = {row.id: row for row in self.source.nodes}
        mappings = {row.node_id: row for row in self.source.mappings}
        for case in self.scenarios:
            if case.node_id not in nodes or nodes[case.node_id].kind not in TASK_KINDS or case.node_id not in mappings:
                raise ValueError('Scenario requires existing supported mapped task step')
            lanes = [row for row in self.source.lanes if case.node_id in row.node_ids]
            if len(lanes) != 1 or lanes[0].role != self.role:
                raise ValueError('Scenario requires one unambiguous matching lane role')

    @property
    def fingerprint(self) -> str:
        return _hash({'algorithm': ALGORITHM, 'role': self.role, 'source': self.source.primitive(),
                      'scenarios': [asdict(row) for row in sorted(self.scenarios, key=lambda row: row.case_id)]})

    def primitive(self) -> dict:
        return {'algorithm': ALGORITHM, 'role': self.role, 'source': self.source.primitive(),
                'scenarios': [asdict(row) for row in self.scenarios], 'fingerprint': self.fingerprint,
                'role_basis': 'declared_lane_role_not_full_RACI', 'company_accepted': False,
                'scenario_basis': 'manual_authored_not_inferred_company_process'}


@dataclass(frozen=True)
class Evidence:
    plan_fingerprint: str
    case_id: str
    sequence: int
    previous_fingerprint: str | None
    verdict: str
    observation: str
    source_note: str
    observed_at: datetime
    actor_subject: str
    actor_role: str
    demo: bool

    def __post_init__(self) -> None:
        _sha(self.plan_fingerprint)
        _identity(self.case_id)
        _version(self.sequence)
        if self.previous_fingerprint is not None:
            _sha(self.previous_fingerprint)
        if (self.sequence == 1) != (self.previous_fingerprint is None):
            raise ValueError('First evidence has no predecessor; corrections must link one')
        if self.verdict not in ('pass', 'fail', 'not_checked'):
            raise ValueError('Unknown manual verdict')
        _text(self.observation, 4000, 3)
        _text(self.source_note, 500, 3)
        _at(self.observed_at)
        _identity(self.actor_subject)
        if self.actor_role not in ROLES or type(self.demo) is not bool:
            raise ValueError('Expected own business role and explicit demo marker')

    def primitive(self) -> dict:
        return asdict(self) | {'observed_at': _at(self.observed_at).isoformat(),
            'company_accepted': False, 'basis': 'user_attested_not_independently_verified',
            'effect_hours': None}

    @property
    def fingerprint(self) -> str:
        return _hash(self.primitive())


def attest(plan: Plan, *, case_id: str, verdict: str, observation: str, source_note: str,
           observed_at: datetime, now: datetime, actor_subject: str, actor_roles: tuple[str, ...], demo: bool,
           expected_sequence: int, expected_plan_hash: str, source_current: bool,
           previous: Evidence | None = None) -> Evidence:
    if not isinstance(plan, Plan) or not isinstance(actor_roles, tuple) or plan.role not in actor_roles:
        raise ValueError('Attestation requires actor own role')
    plan_hash = plan.fingerprint
    if type(source_current) is not bool or not source_current or expected_plan_hash != plan_hash:
        raise ValueError('Stale plan/source; refresh before attesting')
    if not any(row.case_id == case_id for row in plan.scenarios):
        raise ValueError('Unknown scenario')
    if type(expected_sequence) is not int or expected_sequence < 0:
        raise ValueError('Expected strict previous sequence')
    if previous is not None and (not isinstance(previous, Evidence) or previous.plan_fingerprint != plan_hash or previous.case_id != case_id):
        raise ValueError('Previous evidence belongs to another plan/case')
    if expected_sequence != (previous.sequence if previous else 0):
        raise ValueError('Stale corrective sequence')
    observed_at, now = _at(observed_at), _at(now)
    if observed_at > now:
        raise ValueError('Future observations are not evidence')
    return Evidence(plan_hash, case_id, expected_sequence + 1, previous.fingerprint if previous else None,
                    verdict, observation, source_note, observed_at, actor_subject, plan.role, demo)


def coverage(plan: Plan, evidence: tuple[Evidence, ...], *, source_current: bool) -> dict:
    if not isinstance(plan, Plan) or not isinstance(evidence, tuple) or len(evidence) > 1000 or type(source_current) is not bool:
        raise ValueError('Expected bounded evidence and explicit source currency')
    latest: dict[str, Evidence] = {}
    chains: dict[str, list[Evidence]] = {}
    plan_hash = plan.fingerprint
    seen = set()
    cases = {row.case_id for row in plan.scenarios}
    for row in evidence:
        if not isinstance(row, Evidence) or row.plan_fingerprint != plan_hash or row.case_id not in cases or row.actor_role != plan.role:
            raise ValueError('Foreign or incompatible evidence')
        key = (row.case_id, row.sequence)
        if key in seen:
            raise ValueError('Conflicting duplicate evidence sequence')
        seen.add(key)
        chains.setdefault(row.case_id, []).append(row)
        if row.case_id not in latest or row.sequence > latest[row.case_id].sequence:
            latest[row.case_id] = row
    for chain in chains.values():
        previous = None
        for index, row in enumerate(sorted(chain, key=lambda item: item.sequence), 1):
            if row.sequence != index or row.previous_fingerprint != (previous.fingerprint if previous else None):
                raise ValueError('Incomplete or incompatible corrective evidence chain')
            previous = row
    counts = {state: 0 for state in ('pass', 'fail', 'not_checked', 'missing', 'stale')}
    rows = []
    for case in plan.scenarios:
        row = latest.get(case.case_id)
        state = 'missing' if row is None else row.verdict if source_current else 'stale'
        counts[state] += 1
        rows.append({'case_id': case.case_id, 'node_id': case.node_id, 'state': state,
                     'recorded_verdict': row.verdict if row else None, 'sequence': row.sequence if row else None,
                     'demo': row.demo if row else None})
    return {'algorithm': ALGORITHM, 'plan_fingerprint': plan_hash, 'role': plan.role,
            'source_current': source_current, 'counts': counts, 'cases': rows,
            'latest_demo_count': sum(row.demo for row in latest.values()),
            'company_accepted': False, 'effect_hours': None, 'basis': 'manual_attestations_not_company_acceptance'}
