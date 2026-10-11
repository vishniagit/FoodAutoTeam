"""Read-only version-checked export of an explicitly selected catalog subset."""
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from sqlalchemy import select
from sqlalchemy.orm import load_only

from ..models import SKU
from ..security import db_session, permissions, require
from ..services.catalog_export import FIELDS, MIME, workbook

router = APIRouter(prefix='/catalog-export', tags=['catalog'])


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sku_id: str = Field(min_length=1, max_length=100, strict=True)
    version: StrictInt = Field(ge=1)


class ExportInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    items: list[Selection] = Field(min_length=1, max_length=500)

    @field_validator('items')
    @classmethod
    def unique(cls, items):
        if len({row.sku_id for row in items}) != len(items):
            raise ValueError('Товары в выборке не должны повторяться')
        return items


@router.post('/xlsx')
def export(body: ExportInput, user=Depends(require('catalog.read')), db=Depends(db_session)):
    selected = {row.sku_id: row.version for row in body.items}
    include_cost = bool({'finance.read', 'catalog.write'} & permissions(user))
    columns = [getattr(SKU, key) for key, _ in FIELDS] + ([SKU.cost] if include_cost else [])
    products = db.scalars(select(SKU).options(load_only(*columns, raiseload=True)).where(
        SKU.tenant_id == user['tenant_id'], SKU.id.in_(selected)).order_by(SKU.code, SKU.id)).all()
    if len(products) != len(selected):
        raise HTTPException(404, 'Выбранные товары недоступны в вашей организации')
    if any(sku.version != selected[sku.id] for sku in products):
        raise HTTPException(409, 'Каталог изменился. Обновите товары перед выгрузкой')
    try:
        data = workbook(products, include_cost=include_cost)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return Response(data, media_type=MIME, headers={'Content-Disposition': 'attachment; filename="slimteam-catalog.xlsx"',
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'X-Slim-Team-Export-Rows': str(len(products))})
