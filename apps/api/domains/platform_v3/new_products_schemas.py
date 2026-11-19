"""P13a projections; opaque core records remain owned by their original domain."""
from datetime import datetime
from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, Field

Kind = Literal['idea', 'dossier']
Data = dict[str, Any]

class NewProductStage(BaseModel):
    key: str
    label: str
    count: int = 0

class NewProductItem(BaseModel):
    id: str
    kind: Kind
    title: str
    stage: str
    version: int
    owner: str | None = None
    due_on: str | None = None
    sku_id: str | None = None
    updated_at: datetime
    committee_managed: bool | None = None

class NewProductPage(BaseModel):
    items: list[NewProductItem]
    stages: list[NewProductStage]
    total: int
    has_more: bool
    reason: str | None = None

class NewProductCheck(BaseModel):
    key: str
    label: str
    ok: bool | None
    reason: str
    href: str | None = None

class NewProductDetail(BaseModel):
    item: NewProductItem
    data: Data
    source: str
    history: list[Data]
    actions: list[str]
    samples: list[Data]
    suppliers: list[Data]
    rfqs: list[Data]
    quotes: list[Data]
    launches: list[Data]
    checks: list[NewProductCheck]
    related_reason: str | None = None

class NewProductResearch(BaseModel):
    assortments: list[Data] = Field(default_factory=list)
    candidates: list[Data]
    searches: list[Data]
    radar: list[Data]
    competitors: list[Data]
    source: str
    reason: str | None
    has_more: bool

class NewProductRecord(BaseModel):
    data: Data

class NewProductResearchRequest(BaseModel):
    request_key: UUID

class NewProductResearchJob(BaseModel):
    id: str
    task_code: str
    subject_id: str
    status: str
    result: Data | None
    error: str | None
    decision: str | None
    rating: int | None
    created_at: str
    finished_at: str | None


# ---- IR23: market research of an idea ----
from pydantic import ConfigDict
from ...services.idea_market_research import MarketReport


class MarketTotals(BaseModel):
    price: float | None
    price_basis: Literal['recommended', 'shelf_typical', 'shelf_middle'] | None
    line_rub: list[float | None]
    production_cost: float | None
    fixed_per_unit: float
    percent_of_price: float
    full_cost: float | None
    margin_rub: float | None
    margin_pct: float | None
    break_even_price: float | None
    complete: dict[str, bool]


class MarketReportView(MarketReport):
    model_config = ConfigDict(extra='ignore')
    totals: MarketTotals | None = None
    economics_hidden: bool = False


class MarketQuota(BaseModel):
    enabled: bool
    can_request: bool
    available: bool
    reason: str | None
    daily_limit: int
    used_today: int
    remaining: int
    expected: str


class MarketRun(BaseModel):
    id: str
    idea_id: str
    idea_title: str
    status: Literal['queued', 'running', 'done', 'failed']
    created_at: str
    finished_at: str | None
    started_at: str | None
    model: str | None
    sources_count: int
    decision: Literal['go', 'check', 'no'] | None
    error: str | None
    mine: bool
    report: MarketReportView | None


class MarketIdeaResearch(BaseModel):
    idea_id: str
    runs: list[MarketRun]
    active: MarketRun | None
    current: MarketRun | None
    quota: MarketQuota


class MarketIdeaOption(BaseModel):
    id: str
    title: str
    status: str


class MarketOverview(BaseModel):
    quota: MarketQuota
    recent: list[MarketRun]
    ideas: list[MarketIdeaOption]


class MarketResearchRequest(BaseModel):
    request_key: UUID
