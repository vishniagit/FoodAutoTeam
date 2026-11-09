"""Explicit candidate assumptions; a missing amount is never an implicit zero."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import Field, model_validator
from .services.discovery_contracts import Strict

Amount = Annotated[Decimal, Field(ge=0, le=1000000000, max_digits=18, decimal_places=6)]
Percent = Annotated[Decimal, Field(ge=0, le=100, max_digits=9, decimal_places=6)]


class AssessmentInputs(Strict):
    name: str = Field(default='Основной вариант', min_length=3, max_length=100)
    channel: Literal['wb', 'ozon', 'ym', 'b2b']
    unit: str = Field(min_length=3, max_length=100)
    price: Annotated[Decimal, Field(gt=0, le=1000000000, max_digits=18, decimal_places=6)] | None = None
    cost: Amount | None = None
    fees_pct: Percent | None = None
    ads_pct: Percent | None = None
    logistics: Amount | None = None
    fulfillment: Amount | None = None
    returns_unit: Amount | None = None
    tax_unit: Amount | None = None
    other_per_unit: Amount | None = None
    batch_units: int | None = Field(None, ge=1, le=10000000, strict=True)
    moq: int | None = Field(None, ge=1, le=10000000, strict=True)
    pack_units: int | None = Field(None, ge=1, le=10000000, strict=True)
    monthly_units: int | None = Field(None, ge=0, le=10000000, strict=True)
    setup_cost: Amount | None = None
    freight: Amount | None = None
    working_capital: Amount | None = None
    shelf_life_days: int | None = Field(None, ge=1, le=10000, strict=True)
    source_ref: str = Field(min_length=3, max_length=1000)
    demand_evidence: str = Field(default='', max_length=2000)
    source_checked: bool = False
    manufacturer_ids: list[str] = Field(default_factory=list, max_length=5)
    analog_basis_id: str | None = Field(None, max_length=64)

    @model_validator(mode='after')
    def unique_manufacturers(self):
        if len(set(self.manufacturer_ids)) != len(self.manufacturer_ids):
            raise ValueError('Производитель повторяется')
        return self


class AssessmentPreview(Strict):
    inputs: AssessmentInputs


class AssessmentSave(AssessmentPreview):
    version: int = Field(ge=1)
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_key: str = Field(min_length=8, max_length=100)


class CandidateIdea(Strict):
    version: int = Field(ge=1)
    assessment_id: str = Field(max_length=64)
    title: str = Field(min_length=3, max_length=200)
    concept: str = Field(min_length=3, max_length=4000)


class BriefFromAnalogs(Strict):
    category: str = Field(min_length=2, max_length=100)
    sku_ids: list[str] = Field(default_factory=list, max_length=10)
    since: date
    until: date
    request_key: str = Field(min_length=8, max_length=64)

    @model_validator(mode='after')
    def period(self):
        if self.until < self.since or (self.until - self.since).days > 92:
            raise ValueError('Выберите период до 93 дней')
        if len(set(self.sku_ids)) != len(self.sku_ids):
            raise ValueError('Товар повторяется')
        return self
