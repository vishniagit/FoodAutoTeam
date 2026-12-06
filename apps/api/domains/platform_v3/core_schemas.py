"""PA1 screen contracts. Decimal strings and explicit missing-data reasons."""
from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ...services.attention_rules import AttentionSignal
from .snapshot_schemas import SnapshotState
from .tasks_approval_schemas import TaskApprovalStepView, TaskApprovalTemplateView
from ..workspace_v2 import ScheduleInput
from .task_tools_schemas import RecurringTaskSchedule

ApprovalState = Literal['none', 'in_review', 'approved', 'rejected']

Provider = Literal['all', 'wb', 'ozon', 'ym']
TaskStatus = Literal['open', 'in_progress', 'waiting', 'done', 'cancelled']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Measure(BaseModel):
    attention: AttentionSignal | None = None
    value: str | None = None
    known_value: str | None = None
    complete: bool = False
    reason: str | None = None


class Period(BaseModel):
    since: date
    until: date


class SeriesPoint(BaseModel):
    previous_metrics: dict[str, Measure] | None = None
    day: date
    provider: str
    provisional: bool = False
    metrics: dict[str, Measure]


class Comparison(BaseModel):
    current: dict[str, Measure]
    previous: dict[str, Measure] | None = None
    delta: dict[str, Measure]
    delta_pct: dict[str, Measure]


class ProviderSummary(Comparison):
    provider: str


class SalesOverview(Comparison):
    period: Period
    previous_period: Period | None
    daily: list[SeriesPoint]
    providers: list[ProviderSummary]
    source: str = 'fact_sku_day / reports_v3 / money_v2'


class ProductRef(BaseModel):
    id: str
    code: str
    name: str


class ChecklistItem(Input):
    key: str = Field('', max_length=80)
    label: str = Field(min_length=1, max_length=300)
    done: bool = False


class HistoryItem(BaseModel):
    at: datetime
    text: str
    actor: str | None = None
    lines: list[str] = Field(default_factory=list)


class Comment(BaseModel):
    id: str
    at: datetime
    author: str
    text: str
    mention_ids: list[str] = Field(default_factory=list)
    can_edit: bool = False


class TaskItem(BaseModel):
    attention: AttentionSignal | None = None
    id: str
    title: str
    status: TaskStatus
    priority: str
    role: str
    source: str
    due_at: datetime | None
    created_at: datetime
    assignee_id: str | None
    assignee_name: str | None
    version: int
    can_update: bool
    product: ProductRef | None
    href: str | None
    bucket: str | None
    source_name: str
    role_name: str
    allowed_transitions: list[TaskStatus] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    comment_count: int = 0
    can_complete: bool = False
    approval_state: ApprovalState = 'none'
    approval_current: int = 0
    approval_total: int = 0
    photo_url: str | None = None
    type_code: str | None = None
    stage: str | None = None
    parent_id: str | None = None
    subtask_total: int = 0
    subtask_done: int = 0
    blocked_by: list['TaskLink'] = Field(default_factory=list)


class TaskDetail(TaskItem):
    subtasks: list['TaskLink'] = Field(default_factory=list)
    blocks: list['TaskLink'] = Field(default_factory=list)
    series: RecurringTaskSchedule | None = None
    approvals: list['TaskApprovalStepView'] = Field(default_factory=list)
    approval_templates: list['TaskApprovalTemplateView'] = Field(default_factory=list)
    can_start_approval: bool = False
    checklist: list[ChecklistItem]
    history: list[HistoryItem]
    comments: list[Comment]
    object_ref: str | None
    checklist_fixed: bool
    description: str | None
    description_reason: str | None


class TaskPage(BaseModel):
    items: list[TaskItem]
    total: int
    next_cursor: str | None


class TaskRegistryPage(TaskPage):
    attention_total: int


class TaskColumn(TaskRegistryPage):
    status: TaskStatus


class TaskBoard(BaseModel):
    columns: list[TaskColumn]


class CommitteeCalendarEvent(BaseModel):
    id: str
    title: str
    starts_at: datetime
    ends_at: datetime
    timezone: str
    status: str
    href: str


class TaskCalendar(TaskRegistryPage):
    events: list[CommitteeCalendarEvent] = Field(default_factory=list)
    month: str
    timezone: str = 'Europe/Moscow'


class TaskOption(BaseModel):
    value: str
    label: str


class TaskFilters(BaseModel):
    assignees: list[TaskOption]
    sources: list[TaskOption]
    people: list['TaskPerson'] = Field(default_factory=list)


class TaskPerson(BaseModel):
    id: str
    name: str
    roles: list[str]
    is_self: bool
    subject: str | None = None


class TaskTransition(Input):
    version: int = Field(ge=1, le=2147483646)
    status: TaskStatus
    start_blocked: bool | None = None


class TaskCreate(Input):
    title: str = Field(min_length=3, max_length=200)
    role: str = Field(min_length=1, max_length=40)
    priority: Literal['normal', 'high'] = 'normal'
    due_on: date | None = None
    assignee_id: str | None = Field(None, max_length=100)
    sku_id: str | None = Field(None, max_length=100)
    labels: list[str] = Field(default_factory=list, max_length=20)
    description: str | None = Field(None, max_length=10000)
    type_code: str | None = Field(None, max_length=40)
    parent_id: str | None = Field(None, max_length=100)
    repeat: ScheduleInput | None = None


class TaskPatch(Input):
    version: int = Field(ge=1, le=2147483646)
    status: TaskStatus | None = None
    assignee_id: str | None = Field(None, max_length=100)
    due_on: date | None = None
    checklist: list[ChecklistItem] | None = Field(None, max_length=100)
    title: str | None = Field(None, min_length=3, max_length=200)
    description: str | None = Field(None, max_length=10000)
    priority: Literal['normal', 'high'] | None = None
    labels: list[str] | None = Field(None, max_length=20)
    sku_id: str | None = Field(None, max_length=100)
    complete: bool | None = None
    start_blocked: bool | None = None

    @model_validator(mode='after')
    def changes(self):
        if not self.model_fields_set - {'version', 'start_blocked'}:
            raise ValueError('Укажите изменяемые поля')
        if 'complete' in self.model_fields_set and (self.complete is not True or self.model_fields_set != {'version', 'complete'}):
            raise ValueError('Завершение — отдельное действие')
        if any(getattr(self, k) is None for k in self.model_fields_set & {'status', 'checklist', 'title', 'description', 'priority', 'labels'}):
            raise ValueError('Поле не может быть null')
        keys = [i.key for i in self.checklist or [] if i.key]
        if len(keys) != len(set(keys)):
            raise ValueError('Ключи чек-листа должны быть разными')
        return self


class CommentCreate(Input):
    version: int = Field(ge=1, le=2147483646)
    text: str = Field(min_length=1, max_length=4000)
    mention_ids: list[str] = Field(default_factory=list, max_length=30)


class TaskLink(BaseModel):
    id: str
    title: str
    status: TaskStatus
    version: int
    can_update: bool = False


class TaskVersion(Input):
    version: int = Field(ge=1, le=2147483646)


class SubtaskConvert(TaskVersion):
    index: int = Field(ge=0, le=99)


class DependencyInput(TaskVersion):
    blocked_by_id: str = Field(min_length=1, max_length=100)


class MentionPerson(BaseModel):
    id: str
    name: str
    can_mention: bool


class MentionPeople(BaseModel):
    items: list[MentionPerson]


class CommentResult(Comment):
    version: int


class ProductChannel(BaseModel):
    provider: str
    revenue: Measure
    units: Measure
    share: Measure


class LostRevenue(BaseModel):
    amount: Measure
    units: Measure
    excluded_offers: int
    attention: AttentionSignal | None = None


class LostRevenueProduct(LostRevenue, ProductRef):
    pass


class LostRevenueSummary(BaseModel):
    period: Period
    total: LostRevenue
    items: list[LostRevenueProduct] = Field(default_factory=list)


class ProductItem(ProductRef):
    lost_revenue: LostRevenue | None = None
    attention: AttentionSignal | None = None
    is_component: bool = False
    category: str
    brand: str
    status: str
    status_reason: str | None = None
    status_reason_label: str | None = None
    marketplace_names: dict[str, list[str]] = Field(default_factory=dict)
    status_note: str | None = None
    resume_on: date | None = None
    photo_url: str | None
    marketplaces: list[str]
    revenue: Measure
    units: Measure
    change: Measure
    change_pct: Measure
    sparkline: list[SeriesPoint]
    channels: list[ProductChannel]
    stock: Measure
    stock_as_of: datetime | None = None
    stock_stale: bool = False
    price: Measure
    price_max: Measure
    price_basis: str
    cost: Measure
    has_cost: bool | None
    content_rating: Measure
    content_errors: int | None
    abc: Literal['A', 'B', 'C'] | None
    no_sales_30d: bool | None


class ProductPage(BaseModel):
    lost_revenue_period: Period | None = None
    items: list[ProductItem]
    total: int
    next_cursor: str | None
    period: Period


class ContentIssue(BaseModel):
    code: str
    level: str
    title: str
    detail: str | None = None


class ContentField(BaseModel):
    label: str
    value: str | None


class ProductContent(BaseModel):
    sku_id: str | None = None
    provider: str
    external_id: str
    name: str
    photo_url: str | None
    photos: int
    description_length: int
    rating: Measure
    issues: list[ContentIssue]
    fields: list[ContentField]


class Difference(BaseModel):
    field: str
    values: dict[str, str | None]


class Timeline(BaseModel):
    items: list[HistoryItem]
    more: bool


class OfferEconomics(BaseModel):
    offer_id: str
    provider: str
    price: Measure
    unit_cost: Measure
    expenses: Measure
    profit: Measure
    margin: Measure


class ProductDetail(SnapshotState):
    lost_revenue_period: Period | None = None
    product: ProductItem
    content: list[ProductContent]
    content_reason: str | None
    differences: list[Difference]
    daily: list[SeriesPoint]
    economics: dict[str, Measure]
    offer_economics: list[OfferEconomics]
    tasks: list[TaskItem]
    timeline: Timeline


class Mover(ProductRef):
    photo_url: str | None
    current: Measure
    previous: Measure
    delta: Measure
    delta_pct: Measure
    small_base: bool
    sparkline: list[SeriesPoint] = Field(default_factory=list)


class Trends(BaseModel):
    period: Period
    provisional: bool = False
    movers_period: Period | None = None
    growing: list[Mover]
    falling: list[Mover]
    reason: str | None = None
    small_base_threshold: str = '1000'


class ABCItem(ProductRef):
    revenue: Measure
    units: Measure
    share: Measure
    abc: Literal['A', 'B', 'C'] | None


class ABC(BaseModel):
    period: Period
    items: list[ABCItem]
    reason: str | None


class GeoItem(BaseModel):
    name: str
    units: Measure
    returns: Measure
    revenue: Measure
    share: Measure


class Geo(BaseModel):
    period: Period
    provider: str = 'wb'
    complete: bool
    reason: str | None
    countries: list[GeoItem]
    regions: list[GeoItem]


class FunnelItem(ProductRef):
    current: dict[str, Measure]
    previous: dict[str, Measure]
    flags: list[str]


class Funnel(BaseModel):
    provider: str
    reason: str | None
    current: dict[str, Measure]
    previous: dict[str, Measure]
    items: list[FunnelItem]


class PriceItem(ProductRef):
    provider: str
    offer_id: str
    price: Measure
    buyer_price: Measure
    index: Measure
    discount: Measure
    promotion: str | None


class Prices(BaseModel):
    items: list[PriceItem]
    reason: str | None
    action_endpoint: str = '/v3/actions'
    promotion_reason: str = 'нет данных: календарь акций не загружен; участие оформляется через mp_actions'


class AdItem(BaseModel):
    attention: AttentionSignal | None = None
    id: str | None
    name: str
    spend: Measure
    revenue: Measure
    orders: Measure
    views: Measure
    clicks: Measure
    drr: Measure
    romi: Measure | None = None


class Ads(BaseModel):
    period: Period
    items: list[AdItem]
    campaigns: list[AdItem]
    summary: dict[str, Measure]
    reason: str | None
    read_only: Literal[True] = True
    previous_summary: dict[str, Measure] | None = None


class Decision(BaseModel):
    id: str
    kind: str
    title: str
    status: str
    version: int


class MiniPnlTotal(BaseModel):
    attention: AttentionSignal | None = None
    key: str
    label: str
    amount: str | None
    draft_amount: str | None
    complete: bool
    preliminary: bool


class MiniPnl(BaseModel):
    month: str
    totals: list[MiniPnlTotal]
    reason: str | None
    groups: list[Measure] = Field(default_factory=list)
    # V25: one line why the month's figures are preliminary (first blocker of the month close).
    preliminary_reason: str | None = None


class Attention(BaseModel):
    key: str
    label: str
    count: int


class Photo(ProductRef):
    photo_url: str


class NewProductDecisions(BaseModel):
    count: int
    href: str
    reason: str | None


from ...committee_schemas import DayNotice


class MyDay(SnapshotState):
    lost_revenue: LostRevenueSummary | None = None
    committee: list[DayNotice] = Field(default_factory=list)
    new_products: NewProductDecisions | None = None
    fulfillment_pending: int = 0
    fulfillment_stock_stale: bool = False
    role: str
    generated_at: datetime
    sales: SalesOverview
    revenue_60d: list[SeriesPoint]
    revenue_60d_total: list[SeriesPoint] = Field(default_factory=list)
    movers: Trends
    pnl: MiniPnl
    tasks: TaskPage
    decisions: list[Decision]
    attention: list[Attention]
    content_queue: list[ProductContent]
    photos: list[Photo]
    unanswered_reviews: int | None
    reviews_reason: str | None
    role_data_reason: str | None
    visible_blocks: list[Literal['sales', 'finance', 'content', 'tasks', 'decisions', 'attention', 'reviews']]
    task_counts: dict[str, int]


class MyDayInput(BaseModel):
    key: Literal[
        'overdue_tasks', 'task_approvals', 'expense_review', 'source_review', 'missing_costs',
        'month_close', 'expense_approvals', 'order_approvals', 'procurement_parameters', 'bank_statement_stale',
        'fulfillment_articles', 'unanswered_feedback', 'autopilot_queue', 'unlinked_cards',
    ]
    count: int = Field(gt=0)
    href: str
    detail: str | None = None


class MyDayInputs(BaseModel):
    items: list[MyDayInput]
