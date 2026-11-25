from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ...report_schemas import ReportPeriod
from ..attention_rules import AttentionSignal

Source = Literal['pnl', 'cashflow', 'unit', 'marketplace_finance', 'sales_summary', 'report', 'myday_kpi', 'budget',
                 'supply', 'marketing', 'products', 'new_products', 'cash_forecast', 'unit_scenarios',
                 'sales_analysis', 'work_queue', 'ai_table', 'tasks', 'content_queue', 'feedback', 'synchronizations', 'role_people',
                 'ads_clusters', 'search_queries', 'lost_revenue', 'promo_margin', 'card_audit']


class PathItem(BaseModel):
    model_config = ConfigDict(extra='forbid')
    dimension: str = Field(min_length=1, max_length=64)
    key: str | None = Field(max_length=256)


class DrillExplainRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source: Source
    metric: str = Field(min_length=1, max_length=64)
    period: ReportPeriod
    compare: Literal['previous_period', 'previous_year'] | None = None
    filters: dict[str, Any] = Field(default_factory=dict, max_length=16)
    path: list[PathItem] = Field(default_factory=list, max_length=8)

    @model_validator(mode='after')
    def supported_dates(self):
        if self.period.since.year < 2000 or self.period.until.year > 2100:
            raise ValueError('Поддерживается период между 2000 и 2100 годами')
        return self


class FormulaTerm(BaseModel):
    label: str
    value: Decimal | None
    operator: Literal['+', '−', '×', '÷'] = '+'
    unit: str | None = None


class LinkNote(BaseModel):
    text: str
    href: str | None = None
    updated_at: datetime | None = None


class ExplainContributor(BaseModel):
    key: str | None
    label: str
    value: Decimal | None
    share: Decimal | None = None
    delta: Decimal | None = None
    attention: AttentionSignal | None = None
    numerator: Decimal | None = None
    denominator: Decimal | None = None
    contribution: Decimal | None = None
    next: bool = True


class ExplainBreakdown(BaseModel):
    dimension: str
    label: str
    items: list[ExplainContributor]
    reconciled: bool | None = None


class ExplainRow(BaseModel):
    key: str
    label: str
    value: Decimal | None
    day: date | None = None
    source: str
    href: str | None = None
    unit: str | None = None


class ExplainRows(BaseModel):
    items: list[ExplainRow]
    total: int
    href: str | None = None


class ExplainResponse(BaseModel):
    label: str
    unit: str
    value: Decimal | None
    period: ReportPeriod
    previous_period: ReportPeriod | None = None
    previous: Decimal | None = None
    delta: Decimal | None = None
    delta_percent: Decimal | None = None
    filters: list[str] = Field(default_factory=list)
    breadcrumbs: list[str] = Field(default_factory=list)
    formula: list[FormulaTerm] = Field(default_factory=list)
    breakdown: ExplainBreakdown | None = None
    rows: ExplainRows | None = None
    freshness: list[LinkNote] = Field(default_factory=list)
    gaps: list[LinkNote] = Field(default_factory=list)
    attention: list[AttentionSignal] = Field(default_factory=list)
    hidden: bool = False
    facts: list[FormulaTerm] = Field(default_factory=list)
