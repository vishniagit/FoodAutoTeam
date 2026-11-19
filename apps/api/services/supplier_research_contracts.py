from contextvars import ContextVar
from datetime import datetime
from typing import Annotated, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

TASK = 'supplier_deep_research'
LABEL = 'Поиск поставщиков по идее'
TIMEOUT = 300
Geography = Literal['russia', 'eaeu']
RunPhase = Literal['search', 'read', 'extract']
REPORT_PHASE: ContextVar[Callable[[RunPhase], bool]] = ContextVar('supplier_research_phase', default=lambda _phase: True)
RunStatus = Literal['queued', 'running', 'partial', 'done', 'failed', 'cancelled']
ReviewStatus = Literal['new', 'verified', 'rejected', 'clarify']
Confidence = Literal['high', 'medium', 'low']
SourceKind = Literal['manufacturer', 'registry', 'directory', 'other']
SourceStatus = Literal['opened', 'unavailable', 'blocked', 'unsupported', 'timeout']
EvidenceStatus = Literal['verified', 'missing', 'conflict']
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=350)]
Claim = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Key = Annotated[str, StringConstraints(min_length=8, max_length=80)]
Identity = Annotated[str, StringConstraints(min_length=1, max_length=64)]
FieldKey = Literal['name', 'plant', 'country', 'city', 'kind', 'product', 'composition', 'packaging',
                   'capacity', 'documents', 'legal_id', 'registry_status', 'price', 'moq', 'lead_time', 'contact']
FIELDS: dict[FieldKey, str] = {
    'name': 'Компания', 'plant': 'Площадка', 'country': 'Страна', 'city': 'Город',
    'kind': 'Тип производства', 'product': 'Продукт', 'composition': 'Состав', 'packaging': 'Фасовка',
    'capacity': 'Мощность', 'documents': 'Документы', 'legal_id': 'ИНН / регистрационный номер',
    'registry_status': 'Статус в реестре', 'price': 'Публичная цена', 'moq': 'Минимальная партия',
    'lead_time': 'Срок производства', 'contact': 'Корпоративный контакт',
}


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class SupplierPublicBrief(Strict):
    product: Annotated[ShortText, Field(min_length=2)]
    composition: ShortText = ''
    format: ShortText = ''
    volume: ShortText = ''
    requirements: ShortText = ''
    shelf_life: ShortText = ''
    storage: ShortText = ''
    geography: Geography = 'russia'


class SupplierInternalBrief(Strict):
    documents: ShortText = ''
    delivery: ShortText = ''
    target_date: ShortText = ''
    notes: ShortText = ''


class SupplierBriefInput(Strict):
    request_key: Key
    idea_version: int = Field(ge=1)
    expected_revision: int = Field(ge=0)
    market_research_ref: Identity | None = None
    public_search_brief: SupplierPublicBrief
    internal_rfq_brief: SupplierInternalBrief | None = None


class SupplierBrief(Strict):
    id: str
    idea_version: int
    revision: int
    market_research_ref: str | None
    created_at: datetime
    status: Literal['draft', 'confirmed', 'superseded']
    public_search_brief: SupplierPublicBrief
    internal_rfq_brief: SupplierInternalBrief | None


class SupplierConfirm(Strict):
    expected_revision: int = Field(ge=1)


class SupplierStart(SupplierConfirm):
    request_key: Key
    refresh_reason: Annotated[ShortText, Field(min_length=3)] | None = None


class SupplierRunAction(Strict):
    action: Literal['cancel', 'retry', 'refresh']
    expected_version: int = Field(ge=1)
    request_key: Key
    reason: Annotated[ShortText, Field(min_length=3)] | None = None


class SupplierRun(Strict):
    id: str
    brief_id: str
    brief_version: int
    idea_version: int
    job_id: str
    status: RunStatus
    phase: RunPhase | None
    version: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    notes: list[str]
    metrics: dict[str, int]
    refresh_reason: str | None


class SupplierQuota(Strict):
    daily_limit: int
    remaining: int
    active_limit: int
    active_count: int
    can_start: bool
    reason: str | None
    expected: str


class SupplierLead(Strict):
    name: Annotated[Claim, Field(max_length=200)]
    url: Annotated[str, StringConstraints(min_length=1, max_length=1000)]


class SupplierProposedField(Strict):
    key: FieldKey
    value: Claim
    excerpt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=600)]
    # Numeric and commercial facts remain as exact source text, including the qualifiers.
    confidence: Confidence
    what_to_check: ShortText = ''


class SupplierDiscoveryLead(SupplierLead):
    fields: list[SupplierProposedField] = Field(default_factory=list, max_length=12)


class SupplierDiscovery(Strict):
    leads: list[SupplierDiscoveryLead] = Field(max_length=24)


class SupplierRawField(SupplierProposedField):
    source_id: Annotated[str, StringConstraints(min_length=1, max_length=10)]


class SupplierRawCandidate(Strict):
    name: Annotated[Claim, Field(max_length=200)]
    fields: list[SupplierRawField] = Field(max_length=48)


class SupplierExtraction(Strict):
    candidates: list[SupplierRawCandidate] = Field(max_length=12)


class SupplierPage(Strict):
    key: str
    requested_url: str
    url: str | None
    title: str
    status: SourceStatus
    kind: SourceKind = 'other'
    retrieved_at: str
    text: str = ''
    content_hash: str | None = None


class SupplierGroundedField(Strict):
    key: FieldKey
    value: str | None = None
    source_key: str | None = None
    excerpt: str | None = None
    confidence: Confidence | None = None
    status: EvidenceStatus
    what_to_check: str


class SupplierGroundedCandidate(Strict):
    name: str
    fields: list[SupplierGroundedField]


class SupplierResearchResult(Strict):
    candidates: list[SupplierGroundedCandidate]
    pages: list[SupplierPage]
    notes: list[str]
    leads: list[SupplierLead]
    status: Literal['done', 'partial']
    calls: int
    openings: int
    duration_ms: int


class SupplierSource(Strict):
    id: str
    requested_url: str
    url: str | None
    title: str
    status: SourceStatus
    kind: SourceKind
    retrieved_at: datetime


class SupplierEvidence(Strict):
    id: str
    field: FieldKey
    value: str | None
    excerpt: str | None
    status: EvidenceStatus
    confidence: Confidence | None
    what_to_check: str
    source: SupplierSource | None


class SupplierCandidate(Strict):
    id: str
    name: str
    version: int
    status: ReviewStatus
    comment: str
    checked_by: str | None
    checked_at: datetime | None
    evidence: list[SupplierEvidence]


class SupplierCandidates(Strict):
    items: list[SupplierCandidate]
    sources: list[SupplierSource]
    leads: list[SupplierLead]


class SupplierReview(Strict):
    expected_version: int = Field(ge=1)
    request_key: Key
    status: Literal['verified', 'rejected', 'clarify']
    comment: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1500)]


class SupplierSelection(Strict):
    candidate_id: Identity
    candidate_version: int = Field(ge=1)


class SupplierPublish(Strict):
    run_id: Identity
    expected_version: int = Field(ge=1)
    request_key: Key
    entries: list[SupplierSelection] = Field(min_length=1, max_length=12)


class SupplierShortlistRef(Strict):
    id: str
    idea_id: str
    idea_version: int
    brief_version: int
    created_at: datetime


class SupplierShortlistEntry(Strict):
    candidate_id: str
    candidate_version: int
    name: str
    rationale: str
    evidence: list[SupplierEvidence]


class SupplierShortlist(Strict):
    shortlist_ref: SupplierShortlistRef
    revision: int
    run_id: str
    entries: list[SupplierShortlistEntry]


class SupplierHint(Strict):
    name: str
    source: str
    kind: Literal['import', 'directory']


class SupplierIdeaOption(Strict):
    id: str
    title: str


class SupplierWorkspace(Strict):
    idea_version: int
    idea_stage: str
    idea_title: str
    suggestion: SupplierPublicBrief
    market_research_ref: str | None
    briefs: list[SupplierBrief]
    runs: list[SupplierRun]
    shortlist_ref: SupplierShortlistRef | None
    hints: list[SupplierHint]
    quota: SupplierQuota
