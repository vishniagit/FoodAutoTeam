"""Internet shop controls sharing site permissions and audit."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from ...models import SKU, now
from ...security import db_session
from ...services import shop
from ...services.audit import log
from ...site_models import ShopProduct
from ..public_site import ShopSnapshot, ShopStock
from .ops_common import private_response
from .site import Input, SiteSettingsBatchItem, SiteSettingsSuccess, commit, lock, read_site, version, write_site

router = APIRouter(prefix='/settings/site/shop', tags=['platform-shop'], dependencies=[Depends(private_response)])


class ShopSettingsProduct(BaseModel):
    id: str
    code: str
    barcode: str | None
    name: str
    photo_url: str | None
    status: Literal['active', 'paused', 'archived']
    status_label: str
    fulfillment: ShopStock | None
    price: int | None
    excluded: bool
    reserve_units: int | None
    max_units: int | None
    version: int
    updated_at: datetime | None


class ShopSettings(BaseModel):
    snapshot: ShopSnapshot | None
    exported_count: int
    price_source: str
    price_source_label: str
    items: list[ShopSettingsProduct]


class ShopSettingsBatch(Input):
    items: list[SiteSettingsBatchItem] = Field(min_length=1, max_length=500)
    excluded: bool | None = None
    reserve_units: int | None = Field(None, ge=0, le=1000000)
    max_units: int | None = Field(None, ge=0, le=1000000)


def current(row):
    if row:
        return {field: getattr(row, field) for field in ('excluded', 'reserve_units', 'max_units')}
    return dict(excluded=False, reserve_units=None, max_units=None)


@router.get('', response_model=ShopSettings)
def settings(user=Depends(read_site), db=Depends(db_session)):
    projection = shop.Shop(db, user['tenant_id'], {'prices', 'fulfillment'})
    exported = 0
    items = []
    for sku, saved in projection.catalog.rows:
        if sku.is_component or sku.status not in shop.STATUS_LABELS:
            continue
        values = projection.product(sku, saved)
        override = projection.assortment.overrides.get(sku.id)
        state = current(override)
        photos = values['photos']
        if not state['excluded'] and (sku.status == 'active' or projection.include_paused and sku.status == 'paused'):
            exported += 1
        items.append(dict(id=sku.id, photo_url=photos[0]['url'] if photos else None, **state,
            **{k: values[k] for k in ('code', 'barcode', 'name', 'status', 'status_label', 'price', 'fulfillment')},
            version=override.version if override else 0, updated_at=override.updated_at if override else None))
    return dict(snapshot=projection.availability.meta, exported_count=exported,
                price_source=projection.source, price_source_label=shop.PRICE_LABELS[projection.source],
                items=sorted(items, key=lambda item: item['code']))


@router.put('/products', response_model=SiteSettingsSuccess)
def update_products(body: ShopSettingsBatch, user=Depends(write_site), db=Depends(db_session)):
    updates = body.model_dump(exclude_unset=True, exclude={'items'})
    if not updates or 'excluded' in updates and updates['excluded'] is None:
        raise HTTPException(422, 'Укажите изменение для товаров')
    requested = {item.id: item.version for item in body.items}
    if len(requested) != len(body.items):
        raise HTTPException(422, 'Товар указан несколько раз')
    tenant = lock(db, user)
    sku_ids = list(db.scalars(select(SKU.id).where(SKU.tenant_id == tenant, SKU.id.in_(requested),
        SKU.is_component.is_(False), SKU.status.in_(shop.STATUS_LABELS)).order_by(SKU.id).with_for_update()))
    if len(sku_ids) != len(requested):
        raise HTTPException(404, 'Товар не найден')
    rows = {r.sku_id: r for r in db.scalars(select(ShopProduct).where(
        ShopProduct.tenant_id == tenant, ShopProduct.sku_id.in_(sku_ids)))}
    for sku_id in sku_ids:
        version(rows.get(sku_id), requested[sku_id])
    count = 0
    for sku_id in sku_ids:
        row = rows.get(sku_id)
        before = current(row)
        after = before | updates
        if before == after:
            continue
        if row is None:
            row = ShopProduct(tenant_id=tenant, sku_id=sku_id, version=0)
            db.add(row)
        for key, value in after.items():
            setattr(row, key, value)
        row.version += 1
        row.updated_by, row.updated_at = user['id'], now()
        log(db, user, 'site.shop_product_changed', {'sku_id': sku_id, 'version': row.version, 'before': before, 'after': after})
        count += 1
    commit(db, tenant)
    return {'count': count}
