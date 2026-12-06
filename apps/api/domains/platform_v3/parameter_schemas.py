from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Identity = Annotated[str, Field(min_length=1, max_length=100)]
Days = Annotated[int, Field(strict=True, ge=0, le=730)]
Units = Annotated[int, Field(strict=True, ge=1, le=10_000_000)]


class ParameterPatch(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    supplier_id: Identity | None = None
    lead_days: Days | None = None
    moq: Units | None = None
    pack_units: Units | None = None


class ParameterSelection(BaseModel):
    sku_id: Identity
    version: int = Field(strict=True, ge=0)


class SelectedParameters(BaseModel):
    mode: Literal['selected']
    items: list[ParameterSelection] = Field(min_length=1, max_length=1000)
    patch: ParameterPatch

    @model_validator(mode='after')
    def validate_changes(self):
        if not self.patch.model_dump(exclude_none=True):
            raise ValueError('Укажите хотя бы один параметр')
        if len({item.sku_id for item in self.items}) != len(self.items):
            raise ValueError('Товар повторяется в пачке')
        return self


class SupplierParameters(BaseModel):
    mode: Literal['supplier']
    supplier_id: Identity


ParameterIntent = Annotated[SelectedParameters | SupplierParameters, Field(discriminator='mode')]


class ParameterToken(BaseModel):
    sku_id: Identity
    code: str = Field(max_length=200)
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')


class ApplyParameters(BaseModel):
    intent: ParameterIntent
    expected: list[ParameterToken] = Field(min_length=1, max_length=1000)


class ParameterRow(ParameterSelection):
    code: str
    name: str
    ean: str | None
    category: str
    supplier_id: str | None
    supplier_name: str | None
    missing: bool
    reason: str | None
    lead_days: int | None
    moq: int | None
    pack_units: int | None
    effective_on: date | None
    saved: dict


class ParameterSupplier(BaseModel):
    id: str
    name: str
    has_defaults: bool


class ParameterWorkspace(BaseModel):
    items: list[ParameterRow]
    suppliers: list[ParameterSupplier]
    today: date
    can_bulk_write: bool
    can_write: bool


class ParameterChange(BaseModel):
    field: Literal['supplier_id', 'lead_days', 'moq', 'pack_units']
    before: str | int | None
    after: str | int


class PlannedParameterRow(BaseModel):
    sku_id: str
    code: str
    name: str
    changes: list[ParameterChange]
    warning: str | None


class ParameterPreview(BaseModel):
    changed: int
    overwritten: int
    rows: list[PlannedParameterRow]
    expected: list[ParameterToken]


class ParameterApplied(BaseModel):
    changed: int
    items: list[ParameterSelection]


class MissingInputWorkbook(BaseModel):
    filename: str
    content_base64: str
