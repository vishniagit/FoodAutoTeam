"""Screen contracts for P6/P11/P12. Money is an exact decimal string."""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from ...pnl_schemas import PnlCustomInput, PnlLineInput
from ...services.attention_rules import AttentionSignal
from .snapshot_schemas import SnapshotState
from .feedback_schemas import FeedbackProvider

Provider = Literal['wb', 'ozon', 'ym']
Data = dict[str, JsonValue]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Issue(BaseModel):
    code: str
    title: str
    href: str | None = None


class PnlRow(BaseModel):
    attention: AttentionSignal | None = None
    code: str
    label: str
    group: str
    sign: int
    amount: str | None
    draft_amount: str | None
    status: str
    complete: bool
    issues: list[Issue]
    manual: Data
    auto: Data
    plan: str | None = None
    forecast: str | None = None
    contributing: bool = True
    parent_code: str | None = None
    source_proof: str | None = None
    allocation: dict[str, str] | None = None
    manual_stale: bool = False
    # Own P&L article (sub-line): name, effect, basis, verification; parent breakdown.
    custom: Data | None = None
    breakdown: Data | None = None


class PnlTotal(BaseModel):
    attention: AttentionSignal | None = None
    key: str
    label: str
    amount: str | None
    draft_amount: str | None
    complete: bool
    formula: str
    row_codes: list[str]
    known_count: int
    plan: str | None = None
    forecast: str | None = None


class Waterfall(BaseModel):
    code: str
    label: str
    amount: str | None
    complete: bool


class PnlMonth(SnapshotState):
    excluded: list[Data] = Field(default_factory=list)
    hidden_unresolved_count: int = 0
    month: str
    version: int
    source_hash: str
    status: str
    rows: list[PnlRow]
    totals: list[PnlTotal]
    waterfall: list[Waterfall]
    waterfall_groups: list[Waterfall] = Field(default_factory=list)
    payroll_access: bool
    can_close: bool
    can_write: bool
    can_transition: bool
    settings: Data
    budget: Data
    forecast: Data
    readiness: Data
    blockers: list[Data]
    history: list[Data]


class Deviation(BaseModel):
    month: str
    previous_month: str
    code: str
    amount: str | None
    percent: str | None
    complete: bool
    reason: str | None


class PnlScreen(SnapshotState):
    months: list[PnlMonth]
    deviations: list[Deviation]
    row_deviations: list[Deviation] = Field(default_factory=list)


class FinanceCategory(BaseModel):
    code: str
    name: str
    kind: Literal['opex', 'salary', 'tax', 'cogs_payment', 'transfer', 'financing', 'financial_expense', 'marketplace_income', 'other_income', 'unclassified']
    direction: str
    pnl_code: str | None = None


class FinanceAccount(BaseModel):
    code: str
    name: str
    version: int


class FinanceDictionary(BaseModel):
    accounts: list[FinanceAccount] = Field(default_factory=list)
    categories: list[FinanceCategory]
    payroll_access: bool


class ManualInput(PnlLineInput):
    # The route supplies code, so clients need not repeat it in the body.
    code: str = ''
    version: int = Field(ge=0, strict=True)
    source_hash: str = Field(pattern=r'^[a-f0-9]{64}$')


class CustomArticlesInput(BaseModel):
    """A month's own P&L articles (sub-lines of a main line), saved as one list."""
    version: int = Field(ge=0, strict=True)
    source_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    items: list[PnlCustomInput] = Field(default_factory=list, max_length=100)


class CloseSource(BaseModel):
    provider: str | None = None
    key: str
    title: str
    article: str | None = None


class CloseStep(BaseModel):
    code: str
    label: str
    state: Literal['complete', 'blocked', 'pending']
    issues: list[str]
    sources: list[CloseSource] = Field(default_factory=list)


class CloseScreen(BaseModel):
    month: str
    status: str
    version: int
    source_hash: str
    can_close: bool
    steps: list[CloseStep]


class Expense(BaseModel):
    id: str
    version: int
    paid_on: date
    period: date
    amount: str
    vat: str | None
    account: str
    direction: str
    kind: str
    category: str
    category_code: str
    counterparty: str
    note: str
    planned: bool
    review: bool
    source: Data
    links: dict[str, str]


class Expenses(BaseModel):
    hidden_count: int = 0
    items: list[Expense]
    count: int
    offset: int
    has_more: bool
    payroll_access: bool
    since: date
    until: date


class ExpensePatch(Input):
    version: int = Field(ge=1, strict=True)
    paid_on: date | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    account: str | None = Field(default=None, min_length=1, max_length=100)
    counterparty: str | None = Field(default=None, max_length=300)
    category_code: str | None = Field(default=None, min_length=1, max_length=60)
    kind: Literal['opex', 'salary', 'tax', 'cogs_payment', 'transfer', 'financing', 'financial_expense', 'marketplace_income', 'other_income', 'unclassified'] | None = None
    period: date | None = None
    note: str | None = Field(default=None, max_length=500)
    links: dict[str, str] | None = Field(default=None, max_length=3)


class Items(BaseModel):
    items: list[Data]


class SourceHistory(Items):
    job: Data | None = None
    changes: list[Data]


class Structure(SnapshotState):
    since: date
    until: date
    rows: list[Data]
    total: Data
    quality: list[Data]
    group_totals: list[Data]
    groups: list[Data]
    payroll_access: bool
    partial: bool
    previous: Data
    pnl_bridge: Data | None = None
    frozen: bool = False
    closed_months: list[str] = Field(default_factory=list)


class UnitScreen(SnapshotState):
    month: str
    sources: Data
    scenarios: Data


class MarketOperation(BaseModel):
    id: str
    day: date
    sku: str
    amount: Decimal | None
    type: str | None
    source: str | None
    status: str | None


class Payouts(Items):
    summary: Data
    banks: list[str]
    bank_data_missing: bool
    today: date
    can: dict[str, bool]
    reason: str | None
    market_operations: list[MarketOperation] = Field(default_factory=list)


class Cost(BaseModel):
    id: str
    code: str
    name: str
    version: int
    cost: str | None
    cost_since: date | None
    state: Literal['confirmed', 'missing', 'undated']
    reason: str | None


class Costs(BaseModel):
    items: list[Cost]
    tables: list[Data]
    missing: int
    today: date


class FeedbackItem(BaseModel):
    attention: AttentionSignal | None = None
    id: str
    source_id: str
    account_id: str | None
    provider: Provider
    kind: Literal['review', 'question']
    sku_id: str | None
    external_sku: str | None
    name: str
    photo_url: str | None = None
    text: str
    rating: int | None
    answer: str | None
    answered: bool
    status: str
    created_at: datetime
    deadline: datetime | None
    overdue: bool
    version: int


class FeedbackPage(BaseModel):
    items: list[FeedbackItem]
    attention_total: int
    next_cursor: str | None
    reason: str | None


class DraftRequest(Input):
    request_key: UUID


class DraftJob(BaseModel):
    id: str
    task_code: str
    subject_id: str
    status: str
    result: Data | None
    error: str | None
    decision: str | None
    rating: int | None
    created_at: datetime
    finished_at: datetime | None


class LatestDraft(BaseModel):
    job: DraftJob | None


class TemplateInput(Input):
    code: str = Field(pattern=r'^[a-z][a-z0-9_]{0,39}$')
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=10, max_length=4000)
    active: bool = True


class TemplateUpdate(TemplateInput):
    version: int = Field(ge=1, strict=True)


class Template(TemplateInput):
    version: int


class Templates(BaseModel):
    items: list[Template]


class Version(Input):
    version: int = Field(ge=1, strict=True)


class Deleted(BaseModel):
    deleted: bool


class Reply(Input):
    id: str = Field(min_length=1, max_length=128)
    version: int = Field(ge=1, strict=True)
    text: str = Field(min_length=2, max_length=5000)
    confirmed: Literal[True]


class Send(Input):
    items: list[Reply] = Field(min_length=1, max_length=100)


class FeedbackInsights(BaseModel):
    days: int
    products: list[Data]
    themes: list[Data]
    rating_trend: list[Data]
    providers: list[FeedbackProvider]
    reason: str | None
    top_themes: list[Data] = Field(default_factory=list)


class SupplyScreen(BaseModel):
    """Existing calculation details retained under named, stable sections."""
    data: Data
    reason: str | None


class SupplyStockData(BaseModel):
    as_of: date | None
    units: int | None
    sources: list[Data]
    missing: list[str]
    clusters: list[Data]
    products: list[Data]
    unknown_products: int
    attention: AttentionSignal | None = None


class SupplyStockScreen(BaseModel):
    data: SupplyStockData
    reason: str | None


class SupplyTask(Input):
    sku_ids: list[str] = Field(min_length=1, max_length=50)
    due_on: date
    role: str = Field(min_length=1, max_length=40)


class ConnectionEmployee(BaseModel):
    id: str
    name: str


class ConnectionOwner(BaseModel):
    version: int
    selected_id: str | None
    employee: ConnectionEmployee | None
    options: list[ConnectionEmployee]


class ConnectionOwnerInput(Input):
    version: int = Field(ge=0, strict=True)
    employee_id: str | None = Field(max_length=128)


class ConnectionRequest(BaseModel):
    task_id: str
    requested_at: datetime


class ConnectionResponse(ConnectionRequest):
    created: bool


class Stream(BaseModel):
    id: str | None = None
    attention: AttentionSignal | None = None
    provider: str
    kind: str
    name: str
    state: str
    last_success_at: datetime | None
    interval_minutes: int
    error: str | None = None
    next_attempt_at: datetime | None = None
    reason: str | None = None
    stale: bool = False
    data_through: date | None = None
    connection_need: Literal['key', 'subscription', 'access'] | None = None
    connection_hint: str | None = None
    connection_request: ConnectionRequest | None = None


class Integrations(BaseModel):
    streams: list[Stream]
    tokens: dict[str, Literal['задан', 'не задан']]
    sources: list[Data] = Field(default_factory=list)
    limits_reason: str = 'Остаток квоты не передаётся источниками; показан интервал синхронизации'
    write_access: dict[str, str] = Field(default_factory=dict)
    connection_owner: ConnectionOwner | None = None


class RevokedSessions(BaseModel):
    revoked_count: int
    current_revoked: bool
    provider_session_revoked: bool


class Notifications(BaseModel):
    preferences: Data
    telegram: Data


class AuditScreen(BaseModel):
    items: list[Data]
    more: bool
    next: str | None
    areas: dict[str, str]
    days: int


class Sessions(BaseModel):
    scope: str
    can_manage_tenant: bool
    sessions: list[Data]
    limitations: dict[str, bool]


class AISettings(BaseModel):
    gateway: Data
    queue: list[Data]
    daily_limit: int
    slots: int


class Automation(BaseModel):
    read_only: Literal[True] = True
    flags: dict[str, bool]
    live_kinds: list[str]
    rules: list[Data] = Field(default_factory=list)
