"""Local margin inputs and audited policy registration."""
from typing import Annotated
from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import Field, model_validator

from ...autopilot_schemas import Strict
from ...security import db_session, require
from ...services import price_economics as service
from .ops_common import private_response

router = APIRouter(prefix='/price-economics', tags=['platform-sales'], dependencies=[Depends(private_response)])
Identity = Annotated[str, Field(min_length=1, max_length=100)]


class RatesPage(Strict):
    items: list[service.ResolvedRates]
    can_write: bool
    next_cursor: str | None = None
    fact_period: tuple[date, date] | None = None


class FreezeRate(Strict):
    sku_id: Identity
    provider: service.Provider
    freeze_token: str = Field(pattern=r'^[a-f0-9]{64}$')


class FreezeRates(Strict):
    items: list[FreezeRate] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def distinct(self):
        if len({(item.sku_id, item.provider) for item in self.items}) != len(self.items):
            raise ValueError('SKU и площадка повторяются')
        return self


@router.get('/rates', response_model=RatesPage)
def rates(sku_id: Identity | None = None, provider: service.Provider | None = None, missing: bool = False,
          cursor: str = Query('', max_length=100), search: str = Query('', max_length=100), limit: int = Query(30, ge=1, le=50),
          user=Depends(require('price_economics.read')), db=Depends(db_session)):
    items, next_cursor, fact_period = service.rates_page(db, user, sku_id=sku_id, provider=provider, missing=missing,
                                            after=cursor, search=search.strip(), limit=limit)
    return RatesPage(items=items, next_cursor=next_cursor, fact_period=fact_period, can_write=service.can_freeze(user))


@router.post('/freeze', response_model=RatesPage)
def freeze(body: FreezeRates, user=Depends(require('price_economics.write')), db=Depends(db_session)):
    return RatesPage(items=service.freeze_rates(db, user, body.items), can_write=True)
