"""Use the catalog's actual marketplace card as an immutable design reference."""
import base64
import hashlib
import io
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from PIL import Image, ImageOps

from ..models import SKU
from ..workspace_models import DesignAsset
from ..workspace_v2_models import WorkspaceProductDetail
from .operations import owned

MAX_BYTES = 8 * 1024 * 1024
CDN_DOMAINS = ('wbbasket.ru', 'wbstatic.net', 'ozone.ru')


def slimteam(brand):
    return ''.join(c for c in (brand or '').casefold() if c.isalnum()) == 'slimteam'


def safe_photo(value):
    if not value or len(value) > 2000 or '\\' in value or any(c.isspace() or ord(c) < 32 for c in value):
        return None
    try:
        parts = urlsplit(value)
        host = (parts.hostname or '').lower()
        if (parts.scheme != 'https' or parts.username or parts.password or parts.fragment or
                parts.port not in (None, 443) or not any(host == d or host.endswith('.' + d) for d in CDN_DOMAINS)):
            return None
    except ValueError:
        return None
    return value


def metadata(db, user, sku_id):
    sku = db.scalar(select(SKU).where(SKU.id == sku_id, SKU.tenant_id == user['tenant_id']))
    if sku is None:
        raise HTTPException(404, 'Объект не найден в вашей организации')
    url = db.scalar(select(WorkspaceProductDetail.photo_url).where(
        WorkspaceProductDetail.tenant_id == user['tenant_id'], WorkspaceProductDetail.sku_id == sku.id))
    supported = slimteam(sku.brand)
    photo = safe_photo(url) if supported else None
    return {'sku_id': sku.id, 'sku_version': sku.version, 'status': sku.status, 'brand_supported': supported,
            'available': bool(photo), 'photo_url': photo}


async def download(url):
    if not safe_photo(url):
        raise HTTPException(422, 'Базовое фото должно быть взято из каталога WB или Ozon.')
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(25, connect=5), follow_redirects=False) as client:
            async with client.stream('GET', url) as response:
                if response.status_code != 200:
                    raise HTTPException(502, 'Не удалось получить базовую карточку. Выберите исходное фото из библиотеки.')
                if response.headers.get('content-type', '').split(';')[0].strip().lower() not in ('image/png', 'image/jpeg', 'image/webp'):
                    raise HTTPException(422, 'Базовая карточка должна быть изображением PNG, JPEG или WebP.')
                chunks = bytearray()
                async for chunk in response.aiter_bytes(65536):
                    chunks.extend(chunk)
                    if len(chunks) > MAX_BYTES:
                        raise HTTPException(422, 'Базовая карточка превышает 8 МБ.')
                return bytes(chunks)
    except httpx.HTTPError:
        raise HTTPException(502, 'Не удалось загрузить базовую карточку. Повторите попытку или выберите своё фото.') from None


def view(asset):
    return {'id': asset.id, 'sku_id': asset.sku_id, 'name': asset.name,
            'image_url': '/api/design/assets/' + asset.id + '/image',
            'width': asset.width, 'height': asset.height}


def png_card(raw):
    try:
        if len(raw) > MAX_BYTES:
            raise ValueError()
        with Image.open(io.BytesIO(raw)) as original:
            if original.format not in ('PNG', 'JPEG', 'WEBP') or original.width * original.height > 16000000:
                raise ValueError()
            photo = ImageOps.exif_transpose(original)
            photo.thumbnail((1600, 1600))
            photo = photo.convert('RGBA' if 'A' in photo.getbands() else 'RGB')
            output = io.BytesIO()
            photo.save(output, format='PNG')
            if len(output.getvalue()) > MAX_BYTES:
                raise ValueError()
            return 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode()
    except (ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, 'Не удалось прочитать базовое фото. Выберите PNG, JPEG или WebP до 8 МБ.') from None


async def import_card(db, user, sku_id, version):
    from ..domains.design import AssetInput, make_asset, serialize_design_write
    from .audit import log

    card = metadata(db, user, sku_id)
    if card['sku_version'] != version or card['status'] == 'archived':
        raise HTTPException(409, 'Товар изменился. Обновите выбранный товар.')
    if not card['available']:
        raise HTTPException(422, 'В каталоге нет базовой карточки SlimTeam. Добавьте исходное фото в референсы.')
    rights = 'Базовая карточка SLIM TEAM из собственного каталога; SHA-256 URL: ' + hashlib.sha256(card['photo_url'].encode()).hexdigest()
    # Downloads happen only on an explicit click. Repeated clicks reuse the snapshot.
    existing = db.scalar(select(DesignAsset).where(DesignAsset.tenant_id == user['tenant_id'],
        DesignAsset.sku_id == sku_id, DesignAsset.kind == 'source', DesignAsset.rights == rights).order_by(DesignAsset.created_at, DesignAsset.id).limit(1))
    if existing:
        return view(existing)
    # No catalog or access-policy transaction spans the CDN request. Acquire
    # the design lock before the SKU lock and recheck the snapshot afterwards.
    db.rollback()
    raw = await download(card['photo_url'])
    png = png_card(raw)
    serialize_design_write(db, user)
    sku = owned(db, SKU, sku_id, user['tenant_id'])
    db.refresh(sku)
    current = metadata(db, user, sku_id)
    if sku.version != version or sku.status == 'archived' or current['photo_url'] != card['photo_url']:
        raise HTTPException(409, 'Товар или базовое фото изменились во время загрузки. Обновите товар.')
    existing = db.scalar(select(DesignAsset).where(DesignAsset.tenant_id == user['tenant_id'],
        DesignAsset.sku_id == sku_id, DesignAsset.kind == 'source', DesignAsset.rights == rights).limit(1))
    if existing:
        return view(existing)
    asset = make_asset(db, user, AssetInput(sku_id=sku_id, name=('Базовая карточка · ' + sku.name)[:200], rights=rights, png=png))
    log(db, user, 'design.base_card_imported', {'id': asset.id, 'sku_id': sku_id, 'sha256': asset.sha256})
    db.commit()
    return view(asset)
