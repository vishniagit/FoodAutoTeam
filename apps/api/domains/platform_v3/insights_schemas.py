"""H13 wire contracts. Monetary/decimal values are strings throughout."""
from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import Field
from ...report_schemas import Strict, ReportPeriod, AIEstimate, SummaryResult


class InsightMetric(Strict):
    current: str | None
    previous: str | None
    delta: str | None
    delta_pct: str | None
    unit: str
    reason: str | None = None


class InsightFactor(Strict):
    key: Literal['price', 'availability', 'demand']
    label: str
    value: str | None
    formula: str
    reason: str | None = None


class InsightSignal(Strict):
    key: str
    label: str
    values: dict[str, str | None] = Field(default_factory=dict)
    reason: str | None = None
    strength: str = '0'


class InsightAction(Strict):
    kind: str
    text: str
    href: str


class InsightItem(Strict):
    id: str
    name: str
    code: str = ''
    photo_url: str | None = None
    metrics: dict[str, InsightMetric]
    delta: str | None
    delta_pct: str | None
    factors: list[InsightFactor]
    main_factor: str | None
    strongest_signal: str | None
    signals: list[InsightSignal]
    complete: bool
    notes: list[str]
    status: str | None = None
    actions: list[InsightAction]


class InsightPoint(Strict):
    day: str
    units: str | None
    revenue: str | None = None
    price: str | None = None
    stock: str | None


class Insights(Strict):
    period: ReportPeriod
    previous_period: ReportPeriod
    monetary: bool
    unit: Literal['₽', 'шт']
    totals: InsightItem
    by_provider: list[InsightItem]
    by_category: list[InsightItem]
    top_growth: list[InsightItem]
    top_decline: list[InsightItem]
    notes: list[str]
    sku: InsightItem | None = None
    daily: list[InsightPoint] = Field(default_factory=list)
    previous_daily: list[InsightPoint] = Field(default_factory=list)
    computed_at: datetime | None = None
    refreshing: bool = False


class ExplainRequest(Strict):
    sku_id: str = Field(min_length=1, max_length=100)
    since: str
    until: str
    compare: Literal['previous_period', 'previous_year'] = 'previous_period'
    provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all'
    category: str | None = Field(None, max_length=200)
    request_key: UUID


class ExplainResult(SummaryResult):
    pass


class ExplainHistory(Strict):
    items: list[SummaryResult]


class ExplainEstimate(AIEstimate):
    pass
