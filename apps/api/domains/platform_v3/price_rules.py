"""Marketplace price floor editing and local promo economics."""
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field, field_validator, model_validator

from ...autopilot_schemas import Settings, Strict
from ...security import db_session, require
from ...services import marketplace_price_rules as floors, marketplace_promo_rules as promos
from ...services.attention_rules import AttentionSignal
from ...services.price_economics import RateOrigin
from .ops_common import private_response
from .sales import sales_user

router = APIRouter(prefix='/sales', tags=['platform-sales'], dependencies=[Depends(private_response)])
Provider = Literal['wb', 'ozon', 'ym']
Identity = Annotated[str, Field(min_length=1, max_length=100)]
Money = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=2)]


class FloorRow(Strict):
    sku_id: str
    provider: Provider
    amount: Decimal | None
    effective: Decimal | None
    default_amount: Decimal | None
    economics_source: RateOrigin | None = None


class FloorPage(Strict):
    items: list[FloorRow]
    can_write: bool
    default_margin_pct: Decimal | None = None


class FloorInput(Strict):
    sku_id: Identity
    provider: Provider
    expected_amount: Money | None
    amount: Money | None = None

    @field_validator('amount', 'expected_amount', mode='before')
    @classmethod
    def exact(cls, value):
        return Settings.exact(value)


class FloorBatch(Strict):
    items: list[FloorInput] = Field(min_length=1, max_length=100)
    margin_pct: Decimal | None = Field(default=None, ge=0, lt=100, max_digits=6, decimal_places=2)

    @field_validator('margin_pct', mode='before')
    @classmethod
    def exact(cls, value):
        return Settings.exact(value)

    @model_validator(mode='after')
    def distinct(self):
        if len({(item.sku_id, item.provider) for item in self.items}) != len(self.items):
            raise ValueError('SKU и площадка повторяются')
        if self.margin_pct is not None and any(item.amount is not None for item in self.items):
            raise ValueError('Укажите цену или процент маржи')
        return self


@router.get('/price-floors', response_model=FloorPage)
def price_floors(sku_ids: list[Identity] = Query(min_length=1, max_length=100),
                 user=Depends(sales_user), db=Depends(db_session)):
    return floors.floor_rows(db, user, list(dict.fromkeys(sku_ids)))


@router.put('/price-floors', response_model=FloorPage)
def save_price_floors(body: FloorBatch, user=Depends(require('price_floors.write')), db=Depends(db_session)):
    return floors.save_floors(db, user, body)


class PromoSKU(Strict):
    external_sku: str
    source_sku: str
    sku_id: str | None
    name: str
    joined: bool
    seller_price: Decimal | None
    buyer_price: Decimal | None
    action_price: Decimal | None
    plan_discount: Decimal | None
    max_action_price: Decimal | None
    currency: str | None
    captured_at: datetime | None
    profit: Decimal | None
    margin_pct: Decimal | None
    reason: str | None
    attention: AttentionSignal | None
    economics_source: RateOrigin | None = None
    price_source: Literal['max_action_price'] | None = None
    cost_source: RateOrigin | None = None


class Promo(Strict):
    id: str
    provider: Provider
    name: str
    start: datetime | None
    end: datetime | None
    joined_at: datetime | None
    candidates_at: datetime | None
    items_count: int
    items: list[PromoSKU]
    reason: str | None


class PromoPage(Strict):
    items: list[Promo]
    financial: bool


@router.get('/promos', response_model=PromoPage)
def market_promos(identity: Identity | None = None, offset: int = Query(0, ge=0),
                  limit: int | None = Query(None, ge=1, le=100), user=Depends(sales_user), db=Depends(db_session)):
    return promos.overview(db, user, identity, offset, limit)
