"""Strict public contracts for the report builder; money uses decimal strings."""
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .security import ROLES


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid',str_strip_whitespace=True)


class ReportPeriod(Strict):
    since: date
    until: date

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
    id: str
    name: str
    owner: str
    acl: ACL
    version: int
    query: Query | None = None
    kind: str | None = None
    widgets: list[Widget] | None = None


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
