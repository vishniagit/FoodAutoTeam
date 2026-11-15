"""Explicit, exact settings; a missing expense never becomes a zero."""
from datetime import date
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .services.marketplace_data_policy import STOCK_FRESH_MINUTES

Kind = Literal['price', 'ads', 'reply', 'content', 'purchase', 'shipment', 'development', 'finance']
Provider = Literal['wb', 'ozon']


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class Settings(Strict):
    sku_ids: list[str] = Field(default_factory=list, max_length=1000)
    account_ids: list[str] = Field(default_factory=list, max_length=100)
    fresh_minutes: int = Field(STOCK_FRESH_MINUTES, ge=15, le=1440, strict=True)
    history_days: int = Field(28, ge=7, le=90, strict=True)
    daily_budget: Decimal = Field(Decimal('0'), ge=0, max_digits=18, decimal_places=2)
    max_step_pct: Decimal = Field(Decimal('5'), gt=0, le=25, max_digits=6, decimal_places=2)
    min_margin_pct: Decimal = Field(Decimal('15'), ge=0, lt=100, max_digits=6, decimal_places=2)
    target_stock_days: int = Field(28, ge=7, le=180, strict=True)
    safety_days: int = Field(7, ge=0, le=90, strict=True)
    min_shelf_days: int = Field(30, ge=1, le=730, strict=True)
    origin_label: str = Field('', max_length=200)
    destination_label: str = Field('', max_length=200)
    max_drr_pct: Decimal = Field(Decimal('15'), gt=0, le=100, max_digits=6, decimal_places=2)
    min_ad_spend: Decimal = Field(Decimal('1000'), ge=0, max_digits=18, decimal_places=2)
    # Explicitly approved source category -> management article; no guessed mapping.
    finance_map: dict[str, Literal['revenue', 'returns', 'commission', 'logistics', 'storage', 'ads', 'other', 'tax', 'compensation']] = Field(default_factory=dict, max_length=200)

    @field_validator('daily_budget', 'max_step_pct', 'min_margin_pct', 'max_drr_pct', 'min_ad_spend', mode='before')
    @classmethod
    def exact(cls, value):
        if isinstance(value, (float, bool)):
            raise ValueError('Передайте точную десятичную строку')
        return value

    @field_validator('sku_ids', 'account_ids')
    @classmethod
    def identifiers(cls, values):
        if len(set(values)) != len(values) or any(not v.strip() or len(v) > 100 for v in values):
            raise ValueError('Нужны разные непустые идентификаторы до 100 символов')
        return values


class PolicyInput(Strict):
    version: int = Field(ge=0, strict=True)
    mode: Literal['disabled', 'observe', 'approval', 'auto', 'drafts'] = 'observe'
    settings: Settings


class EconomicsInput(Strict):
    version: int = Field(ge=0, strict=True)
    unit_cost: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    logistics: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    storage: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    fees_pct: Decimal = Field(ge=0, le=100, max_digits=8, decimal_places=4)
    ads_pct: Decimal = Field(ge=0, le=100, max_digits=8, decimal_places=4)
    returns_pct: Decimal = Field(ge=0, le=100, max_digits=8, decimal_places=4)
    tax_pct: Decimal = Field(ge=0, le=100, max_digits=8, decimal_places=4)
    valid_from: date
    valid_until: date
    source_ref: str = Field(min_length=3, max_length=1000)

    @field_validator('unit_cost', 'logistics', 'storage', 'fees_pct', 'ads_pct', 'returns_pct', 'tax_pct', mode='before')
    @classmethod
    def exact(cls, value):
        return Settings.exact(value)

    @model_validator(mode='after')
    def period(self):
        if self.valid_until < self.valid_from or not self.source_ref.strip():
            raise ValueError('Проверьте срок и основание экономики')
        if self.fees_pct + self.ads_pct + self.returns_pct + self.tax_pct >= 100:
            raise ValueError('Сумма переменных расходов должна быть меньше 100%')
        return self


class DecisionInput(Strict):
    version: int = Field(ge=1, strict=True)
    note: str = Field(min_length=3, max_length=1000)


class PauseInput(Strict):
    version: int = Field(ge=0, strict=True)
    paused: bool = Field(strict=True)
    daily_budget: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=2)

    @field_validator('daily_budget', mode='before')
    @classmethod
    def exact(cls, value):
        return None if value is None else Settings.exact(value)
