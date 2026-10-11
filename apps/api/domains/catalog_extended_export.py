"""Stateless preview and current-source-checked literal extended XLSX."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator

from ..security import require
from ..services.catalog_export import MIME
from ..services.catalog_export_runtime import read_sources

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


class DownloadInput(ExportInput):
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$', strict=True)


@router.post('/preview')
def preview(body: ExportInput, request: Request, response: Response, user=Depends(require('catalog.read'))):
    response.headers['Cache-Control'] = 'no-store'
    result, _ = read_sources(request.app.state.engine, user, body)
    return result


@router.post('/xlsx')
def download(body: DownloadInput, request: Request, user=Depends(require('catalog.read'))):
    result, data = read_sources(request.app.state.engine, user, body)
    if result['preview_hash'] != body.preview_hash:
        raise HTTPException(409, 'Источники изменились; выполните новый предпросмотр')
    return Response(data, media_type=MIME, headers={'Content-Disposition': 'attachment; filename="slimteam-catalog-extended.xlsx"',
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        'X-Slim-Team-Source-Hash': result['source_hash'], 'X-Slim-Team-Export-Rows': str(result['counts']['total'])})
