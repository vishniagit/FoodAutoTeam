"""Public AK12 contracts. Financial data has a separate, permissioned projection."""
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .services.idea_market_research import MarketCostLine

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Reason = Annotated[Text, StringConstraints(min_length=1)]
Identity = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Criterion = Literal['demand', 'margin', 'fit', 'supply', 'risks', 'packaging']
Outcome = Literal['introduce', 'rework', 'reject']
Choice = Literal['introduce', 'rework', 'reject', 'abstain', 'recuse']
Channel = Literal['wb', 'ozon', 'ym', 'other']
Money = Annotated[Decimal, Field(ge=0, le=100_000_000, decimal_places=2)]
DEFAULT_WEIGHTS = dict(demand=25, margin=25, fit=15, supply=15, risks=10, packaging=10)


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', from_attributes=True)


class Command(Contract):
    expected_version: int = Field(ge=0)
    request_key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=120)]


class Seat(Contract):
    employee_id: Identity
    voting: bool = True
    chair: bool = False
    deputy_id: Identity | None = None


class Policy(Contract):
    members: list[Seat] = Field(default_factory=list, max_length=50)
    quorum: int = Field(default=3, ge=1, le=50)
    require_head: bool = True
    require_finance: bool = True
    introduce_at: int = Field(default=75, ge=1, le=100)
    rework_at: int = Field(default=55, ge=0, le=99)
    weights: dict[Criterion, Annotated[int, Field(ge=0, le=100)]] = Field(default_factory=lambda: DEFAULT_WEIGHTS.copy())
    weekday: int = Field(default=1, ge=0, le=6)
    local_time: time = time(11)
    secretary_id: Identity | None = None

    @model_validator(mode='after')
    def validate_policy(self):
        if self.introduce_at <= self.rework_at:
            raise ValueError('Порог «Вводим» должен быть выше порога «Доработать»')
        if self.weights.keys() != DEFAULT_WEIGHTS.keys() or sum(self.weights.values()) != 100:
            raise ValueError('Укажите все критерии. Сумма весов должна быть 100 %')
        if self.local_time.tzinfo is not None or self.local_time.second or self.local_time.microsecond:
            raise ValueError('Укажите местное время с точностью до минуты')
        if self.members:
            chairs = [m for m in self.members if m.chair]
            if len(chairs) != 1 or not chairs[0].voting:
                raise ValueError('Назначьте одного голосующего председателя')
            if self.quorum > sum(m.voting for m in self.members):
                raise ValueError('Кворум не может превышать число голосующих мест')
            identities = [i for m in self.members for i in (m.employee_id, m.deputy_id) if i]
            if len(identities) != len(set(identities)):
                raise ValueError('Сотрудник может занимать только одно место или быть одной заменой')
        return self


class Staff(Contract):
    id: str
    name: str
    roles: list[str]


class SettingsView(Contract):
    version: int
    recommended: bool
    default_voting_seats: int = 4
    timezone: str
    policy: Policy
    employees: list[Staff]


class SettingsCommand(Command):
    policy: Policy


class Triage(Command):
    action: Literal['enroll', 'submit', 'approve', 'return']
    reason: Text = ''
    due_at: AwareDatetime | None = None


class Analog(Contract):
    sku_id: Identity
    channel: Channel
    selection_basis: Reason


class MarketReview(Command):
    research_ref: Identity
    conclusion: Reason
    price_verified: bool
    category_exception: Text = ''
    critical_blocker: bool
    conflict_disclosure: Text = ''
    risks: Text = ''
    cannibalization: Text = ''
    packaging: Text = ''
    analogs: list[Analog] = Field(default_factory=list, max_length=12)
    manual_forecast: Text = ''
    planned_units: dict[Annotated[str, StringConstraints(pattern=r'^(wb|ozon|ym|other):(30|60|90)$')],
                        Annotated[int, Field(ge=0, le=10_000_000)]] = Field(default_factory=dict, max_length=12)
    season_start_factor: Annotated[Decimal, Field(gt=0, le=10)] | None = None
    forecast_basis: Text = ''


class CommitteeScenario(Contract):
    channel: Channel
    scenario: Literal['base', 'conservative', 'optimistic']
    seller_revenue: Annotated[Money, Field(gt=0)]
    purchase: Money
    packaging: Money
    delivery: Money
    marketplace_fees: Money
    ads: Money
    returns: Money
    tax: Money
    fixed_cost: Money | None = None
    basis: Reason


class FinanceReview(Command):
    research_ref: Identity
    conclusion: Reason
    confirmed: bool
    scenarios: list[CommitteeScenario] = Field(default_factory=list, max_length=12)


class AdmissionFilter(Command):
    outcome: Literal['pass', 'rework', 'fail']
    reason: Reason
    due_at: AwareDatetime | None = None


class ReviewView(Contract):
    author: str
    recorded_at: datetime
    conclusion: str | None = None
    confirmed: bool | None = None
    critical_blocker: bool | None = None


class CaseView(Contract):
    case_id: str | None = None
    idea_id: str
    title: str
    idea_version: int
    managed: bool
    concept: str | None = None
    category: str | None = None
    audience: str | None = None
    can_edit: bool = False
    version: int
    state: str
    owner_id: str | None
    triage_by: str | None
    due_at: datetime | None
    filter_result: str | None
    reason: str
    changed: bool
    research_ref: str | None
    research_at: datetime | None
    research_reason: str | None
    research_preview: "ResearchPreview | None" = None
    market_review: ReviewView | None
    finance_review: ReviewView | None
    can_manage: bool
    can_submit: bool
    can_triage: bool
    can_market_review: bool
    can_finance_review: bool
    can_filter: bool


class QueueView(Contract):
    items: list[CaseView]


class MeetingCreate(Command):
    starts_at: AwareDatetime


class MeetingAction(Command):
    action: Literal['publish', 'open', 'close', 'reschedule', 'cancel', 'replace', 'amend_protocol']
    starts_at: AwareDatetime | None = None
    replacements: list[Identity] = Field(default_factory=list, max_length=50)
    reason: Text = ''


class AgendaCommand(Command):
    case_ids: list[Identity] = Field(default_factory=list, max_length=100)


class ItemAction(Command):
    action: Literal['postpone', 'withdraw']
    reason: Reason


class ScoreEvidence(Contract):
    score: Annotated[int, Field(ge=0, le=5)] | None
    benchmark: Text = ''
    basis: Text = ''
    comment: Reason

    @model_validator(mode='after')
    def evidence_needed(self):
        if self.score is not None and (not self.benchmark or not self.basis):
            raise ValueError('Для оценки укажите ориентир и основание')
        return self


class Scores(Command):
    scores: dict[Criterion, ScoreEvidence] = Field(min_length=1)


class Vote(Command):
    choice: Choice
    comment: Reason
    special_opinion: Text = ''
    include_opinion: bool = False


class SupplierRule(Contract):
    kind: Literal['sample_accepted', 'fixed_supplier', 'max_unit_tco', 'valid_document']
    supplier_id: Identity | None = None
    max_unit_tco: Money | None = None

    @model_validator(mode='after')
    def parameters(self):
        if (self.kind == 'fixed_supplier') != bool(self.supplier_id):
            raise ValueError('Для закрепления выберите поставщика из справочника')
        if (self.kind == 'max_unit_tco') != (self.max_unit_tco is not None):
            raise ValueError('Для ограничения TCO укажите максимальную стоимость единицы')
        return self


class LaunchCondition(Contract):
    description: Reason
    stage: Literal['before_sku', 'before_purchase', 'before_sales']
    due_on: date
    assignee_id: Identity
    verifier_id: Identity
    supplier_rule: SupplierRule | None = None

    @model_validator(mode='after')
    def supplier_stage(self):
        if self.supplier_rule and self.stage == 'before_sku':
            raise ValueError('Условия поставщика применяются к закупке или старту продаж')
        return self


class CommitteeFinalize(Command):
    outcome: Outcome | None = None
    reason: Text = ''
    conditions: list[LaunchCondition] = Field(default_factory=list, max_length=20)


class ConditionVerification(Command):
    evidence: Reason
    valid_until: date | None = None


class MemberView(Contract):
    id: str
    name: str
    roles: list[str]
    voting: bool
    chair: bool
    substitute: bool
    responded: bool = False


class AgendaEntry(Contract):
    id: str
    title: str
    idea_id: str
    idea_version: int
    state: str
    position: int
    round_no: int
    reason: str
    changed: bool


class MeetingView(Contract):
    id: str
    version: int
    state: str
    starts_at: datetime
    ends_at: datetime
    timezone: str
    extraordinary: bool
    policy_version: int | None
    policy: Policy | None
    members: list[MemberView]
    agenda: list[AgendaEntry]
    can_manage: bool
    can_finalize: bool
    protocol_revision: int | None
    replacements: list[str] = Field(default_factory=list)


class MeetingsView(Contract):
    items: list[MeetingView]
    can_create: bool
    timezone: str
    policy_saved: bool
    can_review_intake: bool


class PriceObservation(Contract):
    name: str
    marketplace: str
    price_rub: float | None
    weight: str | None
    source_url: str | None


class ShelfPrice(Contract):
    low_rub: float | None
    high_rub: float | None
    typical_rub: float | None
    note: str | None
    source_urls: list[str]


class CommitteeIRTotals(Contract):
    price: float | None
    line_rub: list[float | None]
    full_cost: float | None
    margin_rub: float | None
    margin_pct: float | None
    break_even_price: float | None


class CommitteeIREconomics(Contract):
    lines: list[MarketCostLine]
    totals: CommitteeIRTotals


class ResearchPreview(Contract):
    market: str
    shelf_price: ShelfPrice | None
    observations: list[PriceObservation]
    sources: list[str]
    economics: CommitteeIREconomics | None


class ScenarioView(CommitteeScenario):
    margin_rub: str
    margin_pct: str
    break_even_units: int | None
    break_even_reason: str | None


class AnalogView(Analog):
    name: str
    covered_days: int
    median_daily: float | None
    days_of_stock: float | None


class ForecastView(Contract):
    start: date
    end: date
    analogs: list[AnalogView]
    projections: dict[str, list[int]]
    reason: str | None
    manual: str
    basis: str


class ShortlistEntry(Contract):
    candidate_id: str
    name: str
    rationale: str
    candidate_version: int


class CommitteeShortlist(Contract):
    id: str
    revision: int
    entries: list[ShortlistEntry]


class MaterialView(Contract):
    shortlist: CommitteeShortlist | None = None
    id: str
    schema_version: int
    content_hash: str
    research_ref: str
    research_at: datetime
    sources: list[str]
    concept: str
    category: str
    audience: str
    market: str
    observations: list[PriceObservation]
    shelf_price: ShelfPrice | None
    risks: list[str]
    cannibalization: str
    packaging: str
    conflict_disclosure: str
    market_review: ReviewView
    finance_review: ReviewView | None
    finance_hidden: bool
    idea_economics: dict[str, str] | None
    ir23_economics: CommitteeIREconomics | None
    scenarios: list[ScenarioView]
    forecast: ForecastView


class VoteView(Contract):
    member: str
    choice: Choice
    revision: int
    comment: str | None
    special_opinion: str | None
    created_at: datetime


class QuorumView(Contract):
    counted: int
    minimum: int
    head_present: bool
    finance_present: bool
    met: bool
    counts: dict[Outcome, int]


class ConditionView(LaunchCondition):
    valid_until: date | None = None
    id: str
    status: str
    version: int
    can_verify: bool


class DecisionView(Contract):
    launch_id: str | None = None
    id: str
    outcome: Outcome | Literal['postponed']
    reason: str | None
    system_reason: str | None
    author: str
    quorum: QuorumView
    score: float | None
    recommendation: Outcome | None
    conditions: list[ConditionView]


class ItemView(AgendaEntry):
    meeting_id: str
    version: int
    members: list[MemberView]
    employee_options: list[Staff]
    policy: Policy | None
    material: MaterialView
    scores: dict[Criterion, ScoreEvidence]
    score: float | None
    recommendation: Outcome | None
    my_vote: VoteView | None
    can_vote: bool
    can_score: bool
    can_finalize: bool
    can_manage: bool
    votes: list[VoteView]
    decision: DecisionView | None


class ProtocolView(Contract):
    id: str
    revision: int
    author: str
    approved_at: datetime
    content_hash: str
    amendment: str | None
    previous_revision: int | None
    meeting: MeetingView
    items: list[ItemView]


class DayNotice(Contract):
    id: str
    title: str
    href: str
    date: datetime


class ConceptEdit(Command):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    concept: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=4000)]
    category: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ''
    audience: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ''
