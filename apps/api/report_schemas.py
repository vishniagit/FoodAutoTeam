"""Strict public contracts for the report builder; money uses decimal strings."""
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator
from .security import ROLES
from .services.attention_rules import AttentionSignal


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid',str_strip_whitespace=True)


RelativePeriod = Literal['yesterday','last_7_days','last_30_days','last_90_days','current_month','previous_month',
                         'current_quarter','previous_quarter','year_to_date','previous_year','dashboard']


RELATIVE_RULES = RelativePeriod.__args__


def moscow_today():
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo('Europe/Moscow')).date()


def resolve_relative(rule, today=None):
    """Dates of a stored period rule on the Moscow calendar; closed days end yesterday."""
    from datetime import timedelta
    today = today or moscow_today()
    yesterday = today-timedelta(days=1)
    if rule == 'yesterday': return yesterday, yesterday
    if rule in ('last_7_days','last_30_days','last_90_days'):
        return yesterday-timedelta(days=int(rule.split('_')[1])-1), yesterday
    if rule == 'current_month': return today.replace(day=1), today
    if rule == 'previous_month':
        until = today.replace(day=1)-timedelta(days=1); return until.replace(day=1), until
    quarter = date(today.year, (today.month-1)//3*3+1, 1)
    if rule == 'current_quarter': return quarter, today
    if rule == 'previous_quarter':
        until = quarter-timedelta(days=1); return date(until.year, (until.month-1)//3*3+1, 1), until
    if rule == 'year_to_date': return date(today.year,1,1), today
    if rule == 'previous_year': return date(today.year-1,1,1), date(today.year-1,12,31)
    raise ValueError('Неизвестный относительный период')


class ReportPeriod(Strict):
    since: date
    until: date
    relative: RelativePeriod | None = None

    @model_validator(mode='before')
    @classmethod
    def resolve(cls, value):
        # A relative rule is stored as the rule; dates are recomputed on every read/run.
        if isinstance(value, dict) and value.get('relative') not in (None, 'dashboard'):
            since, until = resolve_relative(value['relative'])
            value = {**value, 'since': since, 'until': until}
        return value

    @model_serializer(mode='wrap')
    def without_empty_rule(self, handler):
        # Fixed periods keep their historical {since, until} shape in stored documents and responses.
        data = handler(self)
        if isinstance(data, dict) and data.get('relative') is None: data.pop('relative', None)
        return data

    @model_validator(mode='after')
    def valid(self):
        if self.until < self.since or (self.until-self.since).days > 732: raise ValueError('Период от 1 до 733 дней')
        return self


class ReportSort(Strict):
    key: str = Field(min_length=1,max_length=64)
    direction: Literal['asc','desc'] = 'desc'


class Query(Strict):
    source: str = Field('system',max_length=100)
    metrics: list[str] = Field(min_length=1,max_length=20)
    dimensions: list[str] = Field(default_factory=list,max_length=8)
    filters: dict[str,list[Any]] = Field(default_factory=dict,max_length=12)
    period: ReportPeriod
    compare: Literal['previous_period','previous_year'] | None = None
    limit: int = Field(100,ge=1,le=1000)
    sort: list[ReportSort] = Field(default_factory=list,max_length=3)
    date_column: str | None = Field(None,max_length=64)

    @model_validator(mode='after')
    def unique(self):
        if len(set(self.metrics)) != len(self.metrics) or len(set(self.dimensions)) != len(self.dimensions): raise ValueError('Повтор полей')
        if any(len(v)>100 for v in self.filters.values()): raise ValueError('До 100 значений фильтра')
        if self.compare=='previous_year' and self.period.since.year==1: raise ValueError('Нет предыдущего года')
        if self.compare=='previous_period' and self.period.since.toordinal()-(self.period.until-self.period.since).days-1<1:
            raise ValueError('Нет предыдущего периода')
        return self


class ACL(Strict):
    read: list[str] = Field(default_factory=list,max_length=12)
    write: list[str] = Field(default_factory=list,max_length=12)

    @model_validator(mode='after')
    def known(self):
        if (set(self.read)|set(self.write))-ROLES.keys(): raise ValueError('Неизвестная роль')
        return self


class ReportCreate(Strict):
    name: str = Field(min_length=1,max_length=200)
    query: Query
    kind: Literal['table','pivot','line','bar','kpi','waterfall'] = 'table'
    acl: ACL = Field(default_factory=ACL)


class ReportUpdate(ReportCreate):
    version: int = Field(ge=1)


class ReportVersion(Strict):
    version: int = Field(ge=1)


class Widget(Strict):
    report_id: str = Field(min_length=1,max_length=64)
    title: str | None = Field(None,max_length=200)
    kind: Literal['table','pivot','line','bar','kpi','waterfall'] | None = None
    period: ReportPeriod | None = None
    x: int = Field(0,ge=0,le=11)
    y: int = Field(0,ge=0,le=1000)
    width: int = Field(6,ge=1,le=12)
    height: int = Field(4,ge=1,le=30)

    @model_validator(mode='after')
    def fits(self):
        if self.x+self.width>12: raise ValueError('Виджет выходит за сетку')
        return self


class DashboardCreate(Strict):
    name: str = Field(min_length=1,max_length=200)
    widgets: list[Widget] = Field(default_factory=list,max_length=50)
    acl: ACL = Field(default_factory=ACL)
    period: ReportPeriod | None = None


class DashboardUpdate(DashboardCreate):
    version: int = Field(ge=1)


class Schedule(ReportVersion):
    enabled: bool = False
    frequency: Literal['daily','weekly'] = 'daily'
    weekday: int = Field(0,ge=0,le=6)
    run_time: str = Field('09:00',pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    targets: list[str] = Field(default_factory=list,max_length=10)
    period: Literal['fixed','previous_day','last_7_days','previous_month'] = 'last_7_days'


class SummaryRequest(Strict):
    request_key: UUID


class MetricValue(Strict):
    attention: AttentionSignal | None = None
    value: str | None
    known_value: str | None
    complete: bool
    reason: str | None


class Row(Strict):
    dimensions: dict[str,Any]
    metrics: dict[str,MetricValue]
    previous: dict[str,MetricValue] | None = None
    delta: dict[str,str | None] | None = None
    delta_percent: dict[str,str | None] | None = None


class QueryResult(Strict):
    marginals: dict[str,list[Row]] = Field(default_factory=dict)
    sku_names: dict[str, str] = Field(default_factory=dict)
    source: str
    period: ReportPeriod
    previous_period: ReportPeriod | None
    rows: list[Row]
    totals: Row
    row_count: int
    truncated: bool
    notes: list[str]


class CatalogEntry(Strict):
    key: str
    name: str
    formula: str
    unit: str
    higher_is_better: bool | None
    description: str
    source: str


class DimensionEntry(Strict):
    key: str
    name: str
    available: bool = True
    description: str = ''


class Catalog(Strict):
    source: str
    metrics: list[CatalogEntry]
    dimensions: list[DimensionEntry]


class Document(Strict):
    updated_at: datetime | None = None
    id: str
    name: str
    owner: str
    acl: ACL
    version: int
    query: Query | None = None
    kind: str | None = None
    widgets: list[Widget] | None = None
    period: ReportPeriod | None = None


class Documents(Strict):
    items: list[Document]


class ScheduleResult(Strict):
    version: int
    settings: dict[str,Any]
    next_run_at: datetime | None


class SummaryResult(Strict):
    id: str
    task_code: str
    subject_id: str
    status: str
    result: dict[str,Any] | None
    error: str | None
    decision: str | None
    rating: int | None
    created_at: datetime
    finished_at: datetime | None


class ScheduleDestination(Strict):
    key: str
    label: str


class ScheduleOptions(Strict):
    ready: bool
    destinations: list[ScheduleDestination]

# Short internal aliases; OpenAPI names remain specific to this domain.
Period = ReportPeriod
Sort = ReportSort
Version = ReportVersion


class FilterChoice(Strict):
    value: Any
    label: str


class FilterChoices(Strict):
    items: list[FilterChoice]
    truncated: bool = False


class SummaryHistoryItem(Strict):
    job: SummaryResult
    report_version: int
    period: ReportPeriod | None
    cost: str | None = None


class SummaryHistory(Strict):
    items: list[SummaryHistoryItem]


class AIEstimate(Strict):
    rows: int
    batches: int
    estimated_cost: str
    budget_remaining: str
    ready: bool
    reason: str | None = None


class TestDeliveryRequest(Strict):
    request_key: UUID
    version: int = Field(ge=1)


class DeliveryItem(Strict):
    id: str
    created_at: datetime
    status: str
    error: str | None
    target: str


class Deliveries(Strict):
    items: list[DeliveryItem]


class DeliveryPreview(Strict):
    text: str
    period: ReportPeriod
    targets: list[ScheduleDestination]
    version: int


class ChartGuidanceRequest(Strict):
    period: ReportPeriod
    metric: Literal['revenue','before_tax'] = 'revenue'
    provider: Literal['all','wb','ozon','ym'] = 'all'


class ChartPlan(Strict):
    month: str
    plan: str | None
    forecast: str | None
    reason: str | None


class ChartAnnotation(Strict):
    day: date
    label: str


class ChartGuidance(Strict):
    metric: str
    plans: list[ChartPlan]
    annotations: list[ChartAnnotation]


class BatchItem(Strict):
    key: str = Field(min_length=1,max_length=64,pattern=r'^[A-Za-z0-9_.:-]+$')
    query: Query


class BatchRequest(Strict):
    items: list[BatchItem] = Field(min_length=1,max_length=24)

    @model_validator(mode='after')
    def unique_keys(self):
        if len({i.key for i in self.items}) != len(self.items): raise ValueError('Повтор ключей')
        return self


class BatchError(Strict):
    status: int
    detail: str


class BatchResult(Strict):
    results: dict[str,QueryResult]
    errors: dict[str,BatchError]


class DashboardDataRequest(Strict):
    period: ReportPeriod | None = None


class DashboardWidgetData(Strict):
    index: int
    report_id: str
    name: str | None
    kind: str
    period: ReportPeriod | None
    result: QueryResult | None
    error: BatchError | None


class DashboardData(Strict):
    id: str
    version: int
    period: ReportPeriod | None
    widgets: list[DashboardWidgetData]


class Starter(Strict):
    key: str
    name: str
    description: str
    widgets: int


class Starters(Strict):
    items: list[Starter]


class AskRequest(Strict):
    question: str = Field(min_length=3,max_length=500)
    request_key: UUID


class AskResult(Strict):
    job: SummaryResult
    question: str
    query: Query | None = None
    kind: str | None = None
    title: str | None = None
    explanation: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    problem: str | None = None
