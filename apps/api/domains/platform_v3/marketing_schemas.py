from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

Provider = Literal['wb', 'ozon']
Channel = Literal['instagram', 'telegram', 'youtube', 'vk', 'dzen', 'tiktok', 'seeding', 'other']
PlacementFormat = Literal['story', 'post', 'video', 'integration', 'reels', 'seeding', 'other']
Status = Literal['planned', 'agreed', 'published', 'cancelled']
Match = Literal['manual', 'auto_confirmed']
Identity = Annotated[str, StringConstraints(min_length=1, max_length=120)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Cost = Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=2)]
Count = Annotated[int, Field(ge=0, le=2147483647, strict=True)]


class MarketingInput(BaseModel):
    model_config = ConfigDict(extra='forbid')


class MarketingVersion(MarketingInput):
    version: int = Field(strict=True, ge=1)


class MarketingCreatorInput(MarketingInput):
    name: Label
    platform: Channel
    url: str = Field(default='', max_length=1000, pattern=r'^(https?://[^\s]+)?$')
    audience: Count | None = None
    contact: str = Field(default='', max_length=500)
    note: str = Field(default='', max_length=4000)
    aliases: list[Label] = Field(default_factory=list, max_length=50)
    archived: bool = False


class MarketingCreatorUpdate(MarketingCreatorInput, MarketingVersion):
    pass


class MarketingCreatorView(MarketingCreatorUpdate):
    id: str
    placements: int
    clicks: int
    planned_cost: Decimal | None
    last_day: date | None


class MarketingItemInput(MarketingInput):
    sku_id: Identity
    providers: list[Provider] = Field(min_length=1, max_length=2)

    @model_validator(mode='after')
    def distinct_providers(self):
        if len(set(self.providers)) != len(self.providers):
            raise ValueError('Площадка повторяется')
        return self


class MarketingItems(MarketingInput):
    items: list[MarketingItemInput] = Field(default_factory=list, max_length=100)

    @model_validator(mode='after')
    def distinct_items(self):
        if len({item.sku_id for item in self.items}) != len(self.items):
            raise ValueError('Товар повторяется')
        return self


class MarketingItemsUpdate(MarketingItems, MarketingVersion):
    pass


class MarketingMissing(BaseModel):
    provider: Provider
    reason: str


class MarketingItemView(MarketingItemInput):
    sku_name: str | None
    missing: list[MarketingMissing]


class MarketingPlacementInput(MarketingItems):
    creator_id: Identity
    title: Label
    format: PlacementFormat
    planned_on: date
    published_at: AwareDatetime | None = None
    status: Status
    planned_cost: Cost | None = None
    erid: str | None = Field(default=None, max_length=200)
    reach: Count | None = None
    views: Count | None = None
    note: str = Field(default='', max_length=4000)


class MarketingPlacementUpdate(MarketingPlacementInput, MarketingVersion):
    pass


class MarketingPlacementChange(MarketingVersion):
    planned_on: date | None = None
    status: Status | None = None

    @model_validator(mode='after')
    def has_change(self):
        if self.planned_on is None and self.status is None:
            raise ValueError('Укажите новую дату или статус')
        return self


class MarketingBulkRow(MarketingVersion):
    id: Identity


class MarketingBulkStatus(MarketingInput):
    items: list[MarketingBulkRow] = Field(min_length=1, max_length=100)
    status: Status

    @model_validator(mode='after')
    def distinct_ids(self):
        if len({row.id for row in self.items}) != len(self.items):
            raise ValueError('Размещение повторяется')
        return self


class MarketingLinkInput(MarketingInput):
    sku_id: Identity
    provider: Provider
    placement_id: Identity | None = None
    label: str = Field(default='', max_length=300)


class MarketingLinkView(MarketingLinkInput, MarketingVersion):
    id: str
    code: str
    url: str
    sku_name: str | None
    auto: bool
    active: bool
    created_at: datetime
    clicks: int
    clicks_7: int
    clicks_30: int
    unique_visitors: int
    unique_30: int
    last_click_at: datetime | None


class MarketingMissingCatalog(MarketingMissing):
    sku_id: str


class MarketingCatalogResult(BaseModel):
    created: int
    missing: list[MarketingMissingCatalog]


class MarketingSku(BaseModel):
    id: str
    name: str
    code: str
    providers: list[Provider]


class MarketingExpenseBase(BaseModel):
    id: str
    day: date
    counterparty: str
    note: str
    amount: Decimal | None
    planned: bool
    journal_href: str | None


class MarketingAttachedExpense(MarketingExpenseBase):
    amount_share: Decimal
    matched_by: Match


class MarketingExpensePair(MarketingInput):
    opex_entry_id: Identity
    placement_id: Identity


class MarketingAttachExpense(MarketingExpensePair):
    amount_share: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    matched_by: Match = 'manual'


class MarketingAssociation(BaseModel):
    id: str
    title: str
    amount_share: Decimal | None


class MarketingSuggestion(MarketingAssociation):
    days: int


class MarketingExpenseView(MarketingExpenseBase):
    remaining: Decimal | None
    placements: list[MarketingAssociation]
    suggestions: list[MarketingSuggestion]


class MarketingExpensePage(BaseModel):
    items: list[MarketingExpenseView]
    has_more: bool


class MarketingPlacementView(MarketingPlacementUpdate):
    items: list[MarketingItemView]
    id: str
    day: date
    creator_name: str
    channel: Channel
    paid: Decimal | None
    clicks: int
    links: list[MarketingLinkView]
    expenses: list[MarketingAttachedExpense]
    needs_review: bool


class MarketingBudget(BaseModel):
    plan: Decimal | None
    actual: Decimal | None
    linked: Decimal | None
    unlinked: Decimal | None


class MarketingCalendarView(BaseModel):
    items: list[MarketingPlacementView]
    budget: MarketingBudget


class MarketingWeekSource(BaseModel):
    key: Literal['wb', 'ozon', 'ym', 'journal']
    label: str
    amount: Decimal | None
    previous: Decimal | None
    note: str
    reason: str | None


from ...services.attention_rules import AttentionSignal


class MarketingWeekSpend(BaseModel):
    """V25: ad spend of the last 7 loaded days; amounts are None without finance access."""
    since: date
    until: date
    attention: AttentionSignal | None = None
    previous_since: date
    previous_until: date
    total: Decimal | None
    previous_total: Decimal | None
    change_pct: Decimal | None
    revenue: Decimal | None
    drr: Decimal | None
    placements: int
    sources: list[MarketingWeekSource]
    reason: str | None


class MarketingWeekView(BaseModel):
    upcoming: list[MarketingPlacementView]
    yesterday: list[MarketingPlacementView]
    spend: MarketingWeekSpend | None = None


class MarketingClickDay(BaseModel):
    day: date
    clicks: int
    unique_visitors: int
    bot_clicks: int


class MarketingMarker(BaseModel):
    day: date
    placement_id: str
    title: str
    channel: Channel


class MarketingMarkers(BaseModel):
    items: list[MarketingMarker]
    days: list[MarketingClickDay]


class MarketingImportRequest(MarketingInput):
    preview_hash: str = Field(pattern=r'^[0-9a-f]{64}$')


class MarketingImportRow(BaseModel):
    expense_id: str
    creator_name: str
    day: date
    amount: Decimal
    amount_share: Decimal


class MarketingImportPreview(MarketingImportRequest):
    creators: list[str]
    items: list[MarketingImportRow]
    skipped: int


class MarketingImportResult(BaseModel):
    created: int
    creators: int


class MarketingConfirmed(BaseModel):
    ok: Literal[True]
