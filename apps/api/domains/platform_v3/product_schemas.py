"""P4 product sections and persisted registry views; no new database tables."""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from . import core_schemas as c
from ...services.attention_rules import AttentionSignal


class ProductFilters(BaseModel):
    tag: str = Field('', max_length=160)
    model_config = ConfigDict(extra='forbid')
    q: str = Field('', max_length=120)
    provider: c.Provider = 'all'
    status: Literal['active', 'draft', 'paused', 'archived', 'off', 'component', ''] = 'active'
    category: str = Field('', max_length=100)
    abc: Literal['', 'A', 'B', 'C'] = ''
    stock_level: Literal['all', 'none', 'low', 'available'] = 'all'
    has_cost: bool | None = None
    attention: bool = False
    lost_filter: Literal['all', 'positive', 'missing', 'attention'] = 'all'
    sort: Literal['name', 'revenue', 'stock', 'price', 'lost_revenue'] = 'name'
    direction: Literal['asc', 'desc'] = 'asc'


Column = Literal['revenue', 'change', 'trend', 'channels', 'stock', 'status', 'lost_revenue']


class RegistryView(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=80)
    filters: ProductFilters = Field(default_factory=ProductFilters)
    columns: list[Column] = Field(default_factory=lambda: ['revenue', 'change', 'trend', 'channels', 'stock', 'status', 'lost_revenue'], max_length=7)


class ProductPrefs(BaseModel):
    model_config = ConfigDict(extra='forbid')
    layout: Literal['table', 'tiles'] = 'table'
    current: RegistryView = Field(default_factory=lambda: RegistryView(name='Все товары'))
    views: list[RegistryView] = Field(default_factory=list, max_length=20)


class ProductPage(c.ProductPage):
    attention_total: int
    categories: list[str]


class Offer(BaseModel):
    id: str
    provider: str
    external_id: str
    article: str
    name: str
    sku_id: str | None
    unit_factor: int | None
    confirmed: bool


class MissingOffer(c.ProductRef):
    providers: list[str]


class Alias(c.ProductRef):
    article: str
    provider: str
    external_id: str


class Matching(BaseModel):
    missing: list[MissingOffer]
    unlinked: list[Offer]
    aliases: list[Alias]
    reason: str | None = None


class Stock(BaseModel):
    provider: str
    warehouse: str
    quantity: c.Measure


class Cost(BaseModel):
    effective_on: date
    version: int
    unit_cost: c.Measure
    unit: str
    source_ref: str


class Document(BaseModel):
    id: str
    kind_name: str
    number: str
    valid_from: date
    valid_until: date
    current: bool


class Check(BaseModel):
    key: str
    label: str
    ok: bool
    note: str


class Quality(BaseModel):
    documents: list[Document]
    checks: list[Check]
    reason: str | None


class Content(c.ProductContent):
    description_text: str | None = None
    description_reason: str | None = None


class ProductDetail(c.ProductDetail):
    content: list[Content]
    offers: list[Offer]
    stocks: list[Stock]
    stock_reason: str | None
    cost_history: list[Cost]
    cost_reason: str | None
    quality: Quality
    product_period: c.Period | None = None
    sales_period: c.Period
    weekly: list[c.SeriesPoint]


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ids: list[str] = Field(min_length=1, max_length=1000)


class Export(BaseModel):
    filename: str
    content_base64: str
    media_type: Literal['application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


class PulseDay(BaseModel):
    day: date
    provider: Literal['wb', 'ozon', 'ym']
    metrics: dict[str, Decimal | None]
    provisional: bool = False
    attention: dict[str, AttentionSignal]
    events: list[Literal['price', 'promo_join', 'promo_leave', 'stockout']]


class PulseWeek(c.Period):
    views: Decimal | None
    opens: Decimal | None
    cart: Decimal | None
    orders: Decimal | None
    to_cart: Decimal | None
    to_order: Decimal | None


class PulseKpi(BaseModel):
    value: Decimal | None
    previous: Decimal | None
    trend: list[Decimal | None]
    attention: AttentionSignal | None = None
    reason: str | None = None


class ProductPulse(BaseModel):
    period: c.Period
    daily: list[PulseDay]
    weeks: list[PulseWeek]
    finance_visible: bool
    reason: str | None
    kpis: dict[Literal['wb', 'ozon', 'ym'], dict[str, PulseKpi]] = Field(default_factory=dict)
