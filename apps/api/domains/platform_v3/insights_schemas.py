"""H13 wire contracts. Monetary/decimal values are strings throughout."""
from ...services.attention_rules import AttentionSignal
from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import Field
from ...services.attention_rules import AttentionSignal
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
    attention: AttentionSignal | None = None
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
    attention: AttentionSignal | None = None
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


class AnalysisNumber(Strict):
    label: str
    value: str | None
    unit: str = ''


class AnalysisItem(Strict):
    id: str
    title: str
    question: str
    answer: str
    numbers: list[AnalysisNumber]
    spark: list[str | None] | None = None
    href: str
    status: Literal['ok', 'partial', 'unavailable']
    basis: str
    reason: str | None = None


class Analyses(Strict):
    period: ReportPeriod
    items: list[AnalysisItem]
    computed_at: datetime | None = None
    refreshing: bool = False


class ElasticityPoint(Strict):
    attention: AttentionSignal | None = None
    day: str
    price: str | None
    units: str | None
    market_change: str | None


class ElasticityItem(Strict):
    attention: AttentionSignal | None = None
    id: str
    name: str
    code: str
    provider: str
    steps: int
    elasticity: str | None
    confidence: str
    points: list[ElasticityPoint]


class Elasticity(Strict):
    period: ReportPeriod
    items: list[ElasticityItem]
    reason: str


class SeasonalityItem(Strict):
    month: str
    value: str | None
    index: str | None


class Seasonality(Strict):
    period: ReportPeriod
    items: list[SeasonalityItem]
    monetary: bool
    complete: bool
    reason: str


class ChannelMargin(Strict):
    id: str
    revenue: str | None
    profit: str | None
    margin: str | None


class ChannelMargins(Strict):
    items: list[ChannelMargin]
    period: ReportPeriod


class BuyoutItem(Strict):
    attention: AttentionSignal | None = None
    id: str
    name: str
    buyout: str | None
    returns_rate: str | None


class BuyoutProvider(Strict):
    attention: AttentionSignal | None = None
    provider: str
    buyout: str | None
    returns_rate: str | None


class Buyouts(Strict):
    period: ReportPeriod
    items: list[BuyoutItem]
    providers: list[BuyoutProvider]
    reason: str


class Forecast(Strict):
    attention: AttentionSignal | None = None
    period: ReportPeriod | None = None
    revenue: str | None
    ending: int | None
    ending_days: int
    at: str
    tempo_days: int
    formula: str
    reason: str


class Anomaly(Strict):
    kind: str
    object: str
    metric: str
    value: str
    expected: str
    z: float | None
    day: str
    href: str


class Anomalies(Strict):
    items: list[Anomaly]
    reason: str | None
