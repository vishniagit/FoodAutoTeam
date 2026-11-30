"""Stateless preview and current-source-checked literal extended XLSX."""
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator


router = APIRouter(prefix='/catalog-export/extended', tags=['catalog'])


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sku_id: str = Field(min_length=1, max_length=100, strict=True)
    version: StrictInt = Field(ge=1)


class ExportInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    items: list[Selection] = Field(min_length=1, max_length=500)
    include_cost: StrictBool = False

    @field_validator('items')
    @classmethod
    def unique(cls, items):
        if len({row.sku_id for row in items}) != len(items):
            raise ValueError('Выбранные товары не должны повторяться')
        return items
