"""Contracts for the handover of a confirmed offer to purchasing."""
from datetime import date
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from ..committee_schemas import Money, Reason, Text
from .supplier_offer_contracts import SupplierQuoteTarget
from .supplier_research_contracts import Identity, Key, Strict
from .supplier_selection_projection import Assignment, SampleStatus, SelectionComparison, SelectionSummary

Version = Annotated[int, Field(ge=1)]
Fingerprint = Annotated[str, Field(pattern='^[a-f0-9]{64}$')]
Criterion = Literal['characteristics', 'labeling', 'documents', 'tasting']


class SupplierCardInput(Strict):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    country: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    legal_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ''


class SelectionInput(Strict):
    idea_id: Identity
    offer_id: Identity
    sample_id: Identity | None = None
    expected_version: Version
    assignment: Assignment = 'primary'
    action: Literal['select', 'transfer', 'order'] = 'select'
    supplier_id: Identity | None = None
    card: SupplierCardInput | None = None
    reason: Text = ''
    target: SupplierQuoteTarget | None = None
    unit_cost: Money | None = None


class SelectionCommit(SelectionInput):
    action: Literal['select', 'transfer', 'order'] = 'select'
    request_key: Key
    fingerprint: Fingerprint


class DirectoryMatch(Strict):
    id: str
    name: str
    country: str
    reason: Literal['registration', 'name', 'domain']
    blocked: bool


class SelectionOrder(Strict):
    sku_id: str
    supplier_id: str
    quantity: int
    unit_cost: str
    expected_on: date


class SelectionPreview(Strict):
    fingerprint: str
    idea_version: int
    offer_version: int
    candidate_version: int
    rfq_version: int
    sku_version: int | None
    supplier_version: int | None
    binding_version: int | None
    contract_version: int | None = None
    selection_version: int | None
    estimate_version: int | None
    estimate_confirmed: bool | None
    missing: list[str]
    changes: list[str]
    violations: list[str]
    matches: list[DirectoryMatch]
    card: SupplierCardInput | None
    current: SelectionSummary | None
    order: SelectionOrder | None
    can_apply: bool


class SampleRequest(Strict):
    offer_id: Identity
    expected_version: Version
    request_key: Key
    kind: Literal['sample', 'trial'] = 'sample'
    quantity: Annotated[int, Field(ge=1, le=10000)]
    amount: Money
    due_on: date
    note: Text = ''


class SampleScore(Strict):
    criterion: Criterion
    score: Annotated[int, Field(ge=1, le=5)]
    comment: Reason


class SampleCommand(Strict):
    expected_version: Version
    request_key: Key
    action: Literal['prepare_trial', 'fund', 'assign', 'shipped', 'received', 'evaluate', 'accepted', 'rejected']
    supplier_id: Identity | None = None
    card: SupplierCardInput | None = None
    quality_id: Identity | None = None
    tasters: list[Identity] = Field(default_factory=list, max_length=20)
    tracking: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ''
    lot: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ''
    scores: list[SampleScore] = Field(default_factory=list, max_length=4)
    reason: Text = ''


class SampleReviewer(Strict):
    id: str
    name: str
    quality: bool


class SampleView(Strict):
    id: str
    name: str
    offer_id: str
    status: SampleStatus
    kind: Literal['sample', 'trial']
    version: int
    quantity: int
    due_on: date
    amount: str | None
    funded: bool
    order_id: str | None
    trial_order: SelectionOrder | None = None
    lot: str | None
    tracking: str
    quality_id: str | None
    quality_name: str | None
    taster_names: list[str]
    suggested_card: SupplierCardInput | None = None
    matches: list[DirectoryMatch] = Field(default_factory=list)
    tasters: list[str]
    scores: list[SampleScore]
    reason: str
    actions: list[str]
    review_criteria: list[Criterion] = Field(default_factory=list)
    reviewers: list[SampleReviewer] = Field(default_factory=list)

