from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from .report_schemas import ReportPeriod
from .services.attention_rules import AttentionSignal


class AdMetrics(BaseModel):
    spend: Decimal | None = None
    views: int | None = None
    clicks: int | None = None
    orders: int | None = None
    drr: Decimal | None = None


class Zone(AdMetrics):
    placement: Literal['search', 'recommendation']
    spend_share: Decimal | None
    orders_share: Decimal | None
    views_share: Decimal | None


class Reconciliation(BaseModel):
    campaign: Decimal | None
    clusters: Decimal | None
    zones: Decimal | None
    outside_clusters: Decimal | None
    cluster_delta: Decimal | None
    zone_delta: Decimal | None


class Campaign(AdMetrics):
    account_id: str
    campaign_id: str
    provider: Literal['wb', 'ozon']
    title: str
    zones: list[Zone]
    reconciliation: Reconciliation | None
    strategy: str | None = None
    placement: str | None = None
    budget: Decimal | None = None
    daily_budget: Decimal | None = None
    weekly_budget: Decimal | None = None


class AdProduct(AdMetrics):
    external_sku: str
    title: str
    clusters: int = 0
    zones: list[Zone]
    minus: list[str] | None = None


class BidProposal(BaseModel):
    action_id: str
    bid: Decimal
    explanation: str


class AdCluster(AdMetrics):
    phrase: str
    ctr: Decimal | None
    cpc: Decimal | None
    cpm: Decimal | None
    carts: int | None
    order_cost: Decimal | None
    avg_position: Decimal | None
    attention: AttentionSignal | None = None
    status: Literal['active', 'excluded', 'archived'] | None = None
    bid: Decimal | None = None
    bid_proposal: BidProposal | None = None


class AdsDetail(BaseModel):
    period: ReportPeriod
    campaigns: list[Campaign]
    products: list[AdProduct]
    clusters: list[AdCluster]
    ozon_connected: bool
    financial: bool
    summary: AdMetrics | None = None
    previous_summary: AdMetrics | None = None


class SearchSku(BaseModel):
    account_id: str
    external_sku: str
    code: str | None
    title: str
    subject: str | None


class SearchMetric(BaseModel):
    current: Decimal | None = None
    dynamics: Decimal | None = None
    percentile: Decimal | None = None


class SearchRow(BaseModel):
    account_id: str
    external_sku: str
    phrase: str
    since: date
    until: date
    frequency: SearchMetric | None = None
    week_frequency: int | None = None
    median_position: SearchMetric | None = None
    avg_position: SearchMetric | None = None
    visibility: SearchMetric | None = None
    transitions: SearchMetric | None = None
    carts: SearchMetric | None = None
    orders: SearchMetric | None = None
    open_to_cart: SearchMetric | None = None
    cart_to_order: SearchMetric | None = None
    missing_words: list[str] | None = None


class SearchDay(BaseModel):
    day: date
    avg_position: int | None = None
    orders: int | None = None


class SearchReport(BaseModel):
    enabled: bool
    reason: str | None
    last_success: datetime | None
    products: list[SearchSku]
    rows: list[SearchRow]
    total: int
    days: list[SearchDay]
    card_available: bool
    factory_href: str | None


class SearchCluster(AdCluster):
    account_id: str
    campaign_id: str
    campaign_title: str
    external_sku: str


class ClusterDay(BaseModel):
    day: date
    avg_position: Decimal | None
    orders: int | None


class CardCheck(BaseModel):
    phrase: str
    missing_words: list[str]


class ClusterSearchReport(BaseModel):
    period: ReportPeriod
    reason: str | None
    last_success: datetime | None
    products: list[SearchSku]
    rows: list[SearchCluster]
    total: int
    days: list[ClusterDay]
    zones: list[Zone]
    card_available: bool
    card_checks: list[CardCheck]
    factory_href: str | None
    financial: bool
