"""P5 additions to the existing PA sales contracts."""
from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ...services.attention_rules import AttentionSignal
from . import core_schemas as c


class SalesPrefs(BaseModel):
    model_config = ConfigDict(extra='forbid')
    period: str = Field('30d', max_length=32)
    provider: c.Provider = 'all'
    compare: Literal['previous_period', 'previous_year', 'none'] = 'previous_period'

    @model_validator(mode='after')
    def valid_period(self):
        from ...services.platform_core import period
        from fastapi import HTTPException
        try:
            period(self.period)
        except HTTPException:
            raise ValueError('Некорректный период продаж') from None
        return self


class Channel(c.ProviderSummary):
    share: c.Measure


class Overview(c.SalesOverview):
    providers: list[Channel]
    small_base: bool = False


class Breakdown(BaseModel):
    previous_metrics: dict[str, c.Measure] | None = None
    dimensions: dict[str, str | None]
    metrics: dict[str, c.Measure]
    provisional: bool = False


class Trends(c.Trends):
    previous_period: c.Period | None = None
    weekly: list[Breakdown] = Field(default_factory=list)
    monthly: list[Breakdown] = Field(default_factory=list)
    categories: list[Breakdown] = Field(default_factory=list)
    seasonality_reason: str


class ABCItem(c.ABCItem):
    attention: AttentionSignal | None = None
    profit: c.Measure
    profit_abc: Literal['A', 'B', 'C'] | None
    xyz: Literal['X', 'Y', 'Z'] | None = None
    variation: str | None = None


class XYZCell(BaseModel):
    abc: Literal['A', 'B', 'C']
    xyz: Literal['X', 'Y', 'Z']
    count: int
    share: str | None


class Matrix(BaseModel):
    provider: str
    abc: Literal['A', 'B', 'C']
    count: c.Measure


class ABC(c.ABC):
    items: list[ABCItem]
    matrix: list[Matrix]
    profit_reason: str | None
    xyz_matrix: list[XYZCell] = Field(default_factory=list)


class Geo(c.Geo):
    warehouses: list[c.GeoItem] = Field(default_factory=list)
    warehouse_reason: str


class FunnelDay(BaseModel):
    day: date
    provisional: bool
    metrics: dict[str, c.Measure]


class Funnel(c.Funnel):
    daily: list[FunnelDay] = Field(default_factory=list)
    period: c.Period | None = None
    previous_period: c.Period | None = None
    period_reason: str | None = None


class Effect(c.ProductRef):
    attention: AttentionSignal | None = None
    provider: str
    day: str
    before: c.Measure
    after: c.Measure
    units_change: c.Measure
    revenue_change: c.Measure
    conclusion: str


class PriceItem(c.PriceItem):
    attention: AttentionSignal | None = None
    action_context: dict | None = None


class Prices(c.Prices, c.SnapshotState):
    period: c.Period | None = None
    items: list[PriceItem]
    effects: list[Effect]
    effect_reason: str | None
    snapshot_reason: str
