"""Exact decimal inputs; no prices, dates or units inferred from a title."""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ExactInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    @field_validator('*', mode='before')
    @classmethod
    def no_float(cls, value):
        if isinstance(value, (float, bool)):
            raise ValueError('Передайте точную десятичную строку')
        return value


Amount = Field(ge=0, le=1000000000, max_digits=18, decimal_places=6)
Rate = Field(ge=0, le=100, max_digits=9, decimal_places=6)


class CalculationCostLine(ExactInput):
    label: str = Field(min_length=1, max_length=200)
    kind: Literal['product', 'component', 'packaging', 'assembly', 'freight', 'other']
    quantity: Decimal = Field(gt=0, le=1000000, max_digits=18, decimal_places=6)
    unit_price: Decimal = Amount
    unit: str = Field(min_length=1, max_length=60)
    source_ref: str = Field(min_length=3, max_length=1000)
    component_sku_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode='after')
    def component_identity(self):
        if self.kind == 'component' and not self.component_sku_id:
            raise ValueError('Выберите SKU компонента набора')
        if self.component_sku_id and self.kind != 'component':
            raise ValueError('SKU компонента относится к статье «Компонент набора»')
        return self


class CalculationOrderInput(ExactInput):
    supplier_id: str = Field(min_length=1, max_length=64)
    unit_purchase_price: Decimal = Field(gt=0, le=1000000000, max_digits=18, decimal_places=2)
    expected_on: date
    source_ref: str = Field(min_length=3, max_length=1000)


class CalculationCostInput(ExactInput):
    expected_version: int = Field(ge=0, strict=True)
    effective_on: date
    state: Literal['planned', 'confirmed'] = 'planned'
    unit: str = Field(min_length=1, max_length=100)
    source_ref: str = Field(min_length=3, max_length=1000)
    source_row_id: str | None = Field(default=None, max_length=64)
    lines: list[CalculationCostLine] = Field(min_length=1, max_length=100)
    request_key: UUID
    impact_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')

    @model_validator(mode='after')
    def duplicate_lines(self):
        keys = [(line.kind, line.label.casefold(), line.unit.casefold(), line.quantity, line.unit_price, line.source_ref.casefold(), line.component_sku_id) for line in self.lines]
        if len(set(keys)) != len(keys): raise ValueError('Повтор статьи стоимости: объедините норму в одной строке')
        return self


class BulkCostSelection(ExactInput):
    sku_id: str = Field(min_length=1, max_length=64)
    source_row_id: str = Field(min_length=1, max_length=64)
    source_version: int = Field(ge=1, strict=True)
    expected_version: int = Field(ge=0, strict=True)
    unit: str = Field(min_length=1, max_length=60)


class BulkCostInput(ExactInput):
    effective_on: date
    note: str = Field(min_length=3, max_length=1000)
    request_key: UUID
    items: list[BulkCostSelection] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def unique_products(self):
        if len({item.sku_id for item in self.items}) != len(self.items):
            raise ValueError('Выберите один источник стоимости для каждого товара')
        if len({item.source_row_id for item in self.items}) != len(self.items):
            raise ValueError('Одна строка источника не может подтверждать несколько товаров')
        return self


class EconomicsInput(ExactInput):
    channel: Literal['wb', 'ozon']
    as_of: date
    price: Decimal = Field(gt=0, le=1000000000, max_digits=18, decimal_places=6)
    fees_pct: Decimal = Rate
    ads_pct: Decimal = Rate
    target_margin_pct: Decimal = Rate
    logistics: Decimal = Amount
    fulfillment: Decimal = Amount
    other_per_unit: Decimal = Amount
    units: int = Field(ge=0, le=10000000, strict=True)
    overhead: Decimal = Amount
    source_ref: str = Field(min_length=3, max_length=1000)


class Inbound(ExactInput):
    day: date
    quantity: int = Field(gt=0, le=10000000, strict=True)
    source_ref: str = Field(min_length=3, max_length=500)


class ProcurementInput(ExactInput):
    as_of: date
    channel: Literal['all', 'wb', 'ozon'] = 'all'
    daily_demand: Decimal = Amount
    available: int = Field(ge=0, le=10000000, strict=True)
    reserved: int = Field(default=0, ge=0, le=10000000, strict=True)
    lead_days: int = Field(ge=0, le=365, strict=True)
    safety_days: int = Field(ge=0, le=180, strict=True)
    shelf_life_days: int = Field(ge=1, le=3650, strict=True)
    moq: int = Field(ge=1, le=10000000, strict=True)
    pack_units: int = Field(ge=1, le=1000000, strict=True)
    budget: Decimal = Amount
    inbound: list[Inbound] = Field(default_factory=list, max_length=100)
    source_ref: str = Field(min_length=3, max_length=1000)
    stock_basis: Literal['manual_channel_allocation', 'global_shared_stock']

    @model_validator(mode='after')
    def scope(self):
        if self.reserved > self.available:
            raise ValueError('Резерв превышает физический запас')
        if self.channel != 'all' and self.stock_basis == 'global_shared_stock':
            raise ValueError('Для площадки подтвердите выделенный ей запас')
        if any(row.day < self.as_of for row in self.inbound):
            raise ValueError('Просроченную поставку сначала сверяйте по факту')
        return self


class TastingScore(ExactInput):
    criterion: str = Field(min_length=1, max_length=120)
    evaluator: str = Field(min_length=1, max_length=120)
    score: Decimal = Field(ge=0, le=10, decimal_places=2)
    scale: Literal[5, 10]
    category: Literal['sensory', 'repurchase'] = 'sensory'

    @model_validator(mode='after')
    def maximum(self):
        if self.score > self.scale:
            raise ValueError('Оценка превышает указанную шкалу')
        return self


class LaunchInput(ExactInput):
    as_of: date
    batch_units: int = Field(gt=0, le=10000000, strict=True)
    moq: int = Field(gt=0, le=10000000, strict=True)
    monthly_units: int = Field(ge=0, le=10000000, strict=True)
    contribution_per_unit: Decimal = Field(ge=-1000000000, le=1000000000, max_digits=18, decimal_places=6)
    setup_cost: Decimal = Amount
    freight: Decimal = Amount
    working_capital: Decimal = Amount
    source_ref: str = Field(min_length=3, max_length=1000)
    scores: list[TastingScore] = Field(default_factory=list, max_length=200)


class CalculationRecordInput(ExactInput):
    kind: Literal['economics', 'procurement', 'launch']
    inputs: dict
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_key: UUID


class CashflowLine(ExactInput):
    day: date
    direction: Literal['in', 'out']
    category: Literal['sales', 'procurement', 'opex', 'financing', 'tax', 'other']
    amount: Decimal = Field(gt=0, le=1000000000, max_digits=18, decimal_places=2)
    source_ref: str = Field(min_length=3, max_length=1000)
    external_ref: str = Field(min_length=1, max_length=100)


class BudgetInput(ExactInput):
    since: date
    until: date
    opening_cash: Decimal = Field(ge=0, le=1000000000, max_digits=18, decimal_places=2)
    lines: list[CashflowLine] = Field(min_length=1, max_length=500)
    source_ref: str = Field(min_length=3, max_length=1000)

    @model_validator(mode='after')
    def period(self):
        if self.until < self.since or (self.until-self.since).days > 366:
            raise ValueError('Период бюджета должен составлять не более года')
        if any(not self.since <= row.day <= self.until for row in self.lines):
            raise ValueError('Дата платежа вне периода бюджета')
        if len({row.external_ref for row in self.lines}) != len(self.lines):
            raise ValueError('Повтор основания платежа: проверьте двойной учёт')
        return self


class BudgetRecordInput(ExactInput):
    inputs: BudgetInput
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_key: UUID


class DemandObservation(ExactInput):
    day: date
    units: int = Field(ge=0, le=10000000, strict=True)
    stock: int = Field(ge=0, le=10000000, strict=True)


class ForecastInput(ExactInput):
    as_of: date
    channel: Literal['all', 'wb', 'ozon']
    mode: Literal['baseline', 'seasonal']
    source_ref: str = Field(min_length=3, max_length=1000)
    observations: list[DemandObservation] = Field(min_length=1, max_length=1100)

    @model_validator(mode='after')
    def observed(self):
        if any(row.day >= self.as_of or (self.as_of-row.day).days > 1100 for row in self.observations):
            raise ValueError('История должна предшествовать дате прогноза и быть не старше 1100 дней')
        if len({row.day for row in self.observations}) != len(self.observations):
            raise ValueError('Повтор даты в истории спроса')
        return self


class ForecastRecordInput(ExactInput):
    inputs: ForecastInput
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_key: UUID


class UnitCostRow(ExactInput):
    line: int = Field(ge=1, le=1000000, strict=True)
    code: str = Field(min_length=3, max_length=64, pattern=r'^[0-9A-Za-zА-Яа-я._-]+$')
    name: str = Field(default='', max_length=500)
    status: str = Field(default='', max_length=100)
    cost: str | None = Field(default=None, max_length=40)
    source_cost: str | None = Field(default=None, max_length=40)
    source_code: str | None = Field(default=None, max_length=64)
    cost_basis:Literal['total_cost','purchase_component']='total_cost'
    purchase_price:str|None=Field(default=None,max_length=40)
    correction_note: str = Field(default='', max_length=1000)
    cost_cell: str | None = Field(default=None, max_length=20, pattern=r'^[A-Z]{1,3}[0-9]{1,7}$')
    formula: str | None = Field(default=None, max_length=2000)
    issues: list[str] = Field(default_factory=list, max_length=30)


class UnitCostPreviewInput(ExactInput):
    sheet: str = Field(min_length=1, max_length=200)
    rows: list[UnitCostRow] = Field(min_length=1, max_length=5000)
    # Preview defaults to today; backdating the whole history is explicit.
    effective_on: date | None = None
    whole_history: bool = False

    @field_validator('*', mode='before')
    @classmethod
    def no_float(cls, value, info):
        if info.field_name == 'whole_history':
            if type(value) is not bool: raise ValueError('Выбор всей истории передавайте логическим значением')
            return value
        return super().no_float(value)

    @model_validator(mode='after')
    def unique_lines(self):
        if len({row.line for row in self.rows}) != len(self.rows): raise ValueError('Повтор номера строки файла')
        return self


class UnitCostApplyInput(UnitCostPreviewInput):
    name: str = Field(min_length=1, max_length=200)
    source_ref: str = Field(min_length=3, max_length=1000)
    note: str = Field(default='', max_length=1000)
    fingerprint: str = Field(min_length=64, max_length=64)
    request_key: UUID
    codes: list[str] = Field(min_length=1, max_length=5000)

    @model_validator(mode='after')
    def unique_codes(self):
        if len(set(self.codes)) != len(self.codes): raise ValueError('Повтор кода в выборе')
        return self


class UnitCostReviewInput(UnitCostPreviewInput):
    name: str = Field(min_length=1, max_length=200)
    source_ref: str = Field(min_length=3, max_length=1000)
    note: str = Field(default='', max_length=1000)
