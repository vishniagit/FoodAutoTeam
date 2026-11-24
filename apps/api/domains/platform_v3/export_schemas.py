"""P17 report, export and commercial observation contracts."""
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field
from ...services.attention_rules import AttentionSignal
from .core_schemas import Input, Provider, Period
from .snapshot_schemas import SnapshotState

MarketplaceSort = Literal['source', 'net_amount', 'sales_quantity', 'returns_quantity', 'returns_share', 'name']


class SalesExport(Input):
    tab: Literal['overview', 'trends', 'abc', 'geo', 'funnel', 'prices', 'ads', 'signals', 'marketplaces', 'competition']
    period: str = Field('30d', max_length=32)
    provider: Provider = 'all'
    compare: Literal['previous_period', 'previous_year', 'none'] = 'previous_period'
    breakdown: Literal['sku', 'category', 'day'] = 'sku'
    q: str = Field('', max_length=120)
    sort: MarketplaceSort = 'source'


class Workbook(BaseModel):
    filename: str
    content_base64: str


class MarketplaceRow(BaseModel):
    attention: AttentionSignal | None = None
    key: str
    name: str
    article: str = ''
    product_id: str | None = None
    sales_quantity: int
    returns_quantity: int
    sales_amount: str
    returns_amount: str
    net_amount: str
    returns_share: str | None = None


class MarketplaceDay(BaseModel):
    """H18: one day of a marketplace's operational sales (always present, whatever the breakdown)."""
    day: str
    sales_quantity: int
    returns_quantity: int
    sales_amount: str
    returns_amount: str
    net_amount: str


class MarketplaceSource(BaseModel):
    provider: str
    complete: bool
    updated_at: str | None = None
    reason: str | None = None
    notes: str = ''
    next_retry_at: str | None = None
    totals: dict[str, str | int] | None = None
    returns_share: str | None = None
    rows: list[MarketplaceRow]
    daily: list[MarketplaceDay] = []


class MarketplacePreviousSource(BaseModel):
    provider: str
    complete: bool
    reason: str | None = None
    totals: dict[str, str | int] | None = None
    returns_share: str | None = None
    daily: list[MarketplaceDay] = []


class MarketplacePrevious(BaseModel):
    """H18: the comparison period of the report: totals and days only, no product rows."""
    period: Period
    sources: list[MarketplacePreviousSource]


class MarketplaceReport(BaseModel):
    period: Period
    calculated_at: datetime
    sources: list[MarketplaceSource]
    previous: MarketplacePrevious | None = None


class Suggestion(BaseModel):
    kind: Literal['price', 'ads', 'supply']
    label: str
    reason: str
    priority: int


class Observation(BaseModel):
    model_config = ConfigDict(extra='allow')
    offer_id: str
    sku_id: str | None
    name: str
    code: str
    provider: str
    external_sku: str
    observation: dict[str, Any]
    source_hash: str
    suggestions: list[Suggestion]
    gaps: list[str]
    can_create: bool


class SalesDecision(BaseModel):
    model_config = ConfigDict(extra='allow')
    id: str
    name: str
    provider: str
    status: str
    revision: int
    task_id: str
    can_write: bool
    note: str
    history: list[dict[str, Any]]


class SalesDecisions(BaseModel):
    items: list[SalesDecision]
    has_more: bool
    offset: int = 0


class Signals(SnapshotState):
    since: str
    until: str
    as_of: str
    items: list[Observation]
    weekly: dict[str, Any]


class CompetitionItem(BaseModel):
    model_config = ConfigDict(extra='allow')
    offer_id: str
    provider: str
    name: str
    external_sku: str
    current_price: str | None
    fresh: bool
    benchmark: dict[str, Any]
    watches: list[dict[str, Any]]
    comparisons: list[dict[str, Any]]
    signals: list[dict[str, Any]]


class Competition(BaseModel):
    items: list[CompetitionItem]
    max_age_hours: int


class SyncJob(BaseModel):
    model_config = ConfigDict(extra='allow')
    id: str
    status: str
    progress: str = ''


class FocusMetric(BaseModel):
    label: str
    value: str | None
    unit: str
    reason: str | None


class FocusProduct(BaseModel):
    id: str | None
    name: str


class FocusCard(BaseModel):
    key: str
    title: str
    href: str
    period: str
    metrics: list[FocusMetric]
    products: list[FocusProduct]


class SalesFocus(SnapshotState):
    items: list[FocusCard]
