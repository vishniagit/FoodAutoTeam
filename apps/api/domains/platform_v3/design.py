"""PhotoCraft facade; legacy PNG validation, access rules and atomic audit."""
from datetime import datetime
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from ...security import db_session, require
from .. import design as core, design_reads as reads
from ...services.audit import log

router = APIRouter(prefix='/design/assets', tags=['platform-design'])


class Asset(BaseModel):
    id: str
    sku_id: str | None
    name: str
    kind: str
    width: int
    height: int
    sha256: str
    created_at: datetime
    image_url: str
    rights: str | None = None


class AssetPage(BaseModel):
    items: list[Asset]
    next_cursor: str | None
    has_more: bool


def platform_urls(value):
    value['image_url'] = '/api/v3/design/assets/' + value['id'] + '/image'
    return value


@router.get('', response_model=AssetPage)
def assets(response: Response, sku_id: reads.FilterID, limit: reads.Limit = 8, cursor: reads.Cursor = None,
           user=Depends(require('design.read')), db=Depends(db_session)):
    value = reads.assets(response, limit=limit, cursor=cursor, q=None, sku_id=sku_id,
                         category=None, kind=None, user=user, db=db)
    value['items'] = [platform_urls(item) for item in value['items']]
    return value


@router.get('/{asset_id}', response_model=Asset)
def detail(asset_id: reads.Identity, response: Response, user=Depends(require('design.read')), db=Depends(db_session)):
    return platform_urls(reads.asset(asset_id, response, user, db))


@router.get('/{asset_id}/image', responses={200: {'content': {'image/png': {}}}})
def image(asset_id: reads.Identity, user=Depends(require('design.read')), db=Depends(db_session)):
    return core.asset_image(asset_id, user, db)


@router.post('', response_model=Asset, status_code=201)
def create(body: core.AssetInput, response: Response, user=Depends(require('design.write')), db=Depends(db_session)):
    value = core.asset_create(body, user, db)
    # Marks the PhotoCraft result as a publishable product photo, like an editor export.
    log(db, user, 'photocraft.saved', {'asset_id': value['id'], 'sku_id': body.sku_id})
    db.commit()
    return platform_urls(reads.asset(value['id'], response, user, db))
