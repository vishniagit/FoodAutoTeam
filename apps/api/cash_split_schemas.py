from datetime import date
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class SplitPart(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    category_code: str = Field(min_length=1, max_length=60)
    kind: str = Field(min_length=1, max_length=30)
    period: date
    note: str = Field(default='', max_length=500)
    vat: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)

    @model_validator(mode='after')
    def vat_limit(self):
        if self.vat is not None and self.vat > self.amount: raise ValueError('НДС части превышает её сумму')
        return self


class CashSplit(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    version: int = Field(ge=1, strict=True)
    request_key: UUID
    reason: str = Field(min_length=3, max_length=500)
    parts: list[SplitPart] = Field(min_length=2, max_length=50)
