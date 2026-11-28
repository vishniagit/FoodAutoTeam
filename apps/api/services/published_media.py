"""No network I/O: explicit publication, public reads and human revocation."""
from ..security import effective_roles
import hashlib
import io
import os
import re
import secrets
import time
from collections import OrderedDict
from threading import Lock
from urllib.parse import urlsplit
from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer
from ..models import Audit, now
from ..published_media_models import PublishedMedia
from ..workspace_models import DesignAsset
from .audit import log
from .operations import owned

DISABLED = 'Публикация фото отключена: не настроен PUBLIC_MEDIA_BASE_URL'
REVOKED = 'Публикация отозвана. Измените изображение и создайте новый экспорт.'
PENDING = 'Фото станет общедоступным после подтверждения действия'


def base_url():
    value = os.getenv('PUBLIC_MEDIA_BASE_URL', '').strip().rstrip('/')
    if not value:
        return ''
    try:
        url = urlsplit(value)
        local = url.hostname in ('127.0.0.1', 'localhost', '::1') and url.scheme == 'http'
        if (url.scheme != 'https' and not local) or not url.hostname or url.username or url.password or url.path or url.query or url.fragment:
            return ''
        url.port  # Validate port too.
    except ValueError:
        return ''
    return value


def public_tenant():
    return os.getenv('MARKETPLACE_TENANT_ID', 'demo')


def require_enabled(user):
    if not base_url():
        raise HTTPException(409, DISABLED)
    if user['tenant_id'] != public_tenant():
        raise HTTPException(404, 'Объект не найден')


def url(row):
    return f'{base_url()}/media/{row.token}.{"png" if row.content_type == "image/png" else "jpg"}'


def view(row):
    return {'id': row.id, 'url': url(row) if row.revoked_at is None and base_url() else None,
            'status': 'published' if row.revoked_at is None else 'revoked',
            'sha256': row.sha256, 'published_at': row.published_at.isoformat(),
            'revoked_at': row.revoked_at.isoformat() if row.revoked_at else None}


def sanitized(asset):
    """Decode bounded pixels, orient, then copy pixels into a metadata-free image."""
    try:
        if not asset.data or len(asset.data) > 10_000_000 or hashlib.sha256(asset.data).hexdigest() != asset.sha256:
            raise ValueError()
        with Image.open(io.BytesIO(asset.data)) as image:
            encoding = image.format
            if encoding not in ('PNG', 'JPEG') or getattr(image, 'n_frames', 1) != 1:
                raise ValueError()
            w, h = image.size
            if (w, h) != (asset.width, asset.height) or not (32 <= w <= 4096 and 32 <= h <= 4096 and w * h <= 4_000_000):
                raise ValueError()
            image.load()
            image = ImageOps.exif_transpose(image)
            mode = 'RGBA' if encoding == 'PNG' and ('A' in image.getbands() or 'transparency' in image.info) else 'RGB'
            pixels = image.convert(mode)
            clean = Image.frombytes(mode, pixels.size, pixels.tobytes())
            output = io.BytesIO()
            clean.save(output, format=encoding, **({'quality': 95} if encoding == 'JPEG' else {}))
            data = output.getvalue()
            if len(data) > 10_000_000:
                raise ValueError()
            return data, clean.width, clean.height, 'image/png' if encoding == 'PNG' else 'image/jpeg'
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise HTTPException(422, 'Нужен проверенный PNG/JPEG до 10 МБ с корректными размерами') from None


def content(db, tenant, digest):
    return db.scalar(select(PublishedMedia).where(PublishedMedia.tenant_id == tenant, PublishedMedia.sha256 == digest).with_for_update())


def publish(db, user, asset_id, *, token=None):
    require_enabled(user)
    # pysqlite may otherwise commit a top-level SAVEPOINT before its audit.
    connection = db.connection()
    if connection.dialect.name == 'sqlite' and not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql('BEGIN')
    asset = owned(db, DesignAsset, asset_id, user['tenant_id'])
    data, width, height, mime = sanitized(asset)
    digest = hashlib.sha256(data).hexdigest()
    row = content(db, user['tenant_id'], digest)
    if row is None:
        row = PublishedMedia(tenant_id=user['tenant_id'], asset_id=asset.id, token=token or secrets.token_urlsafe(24),
            sha256=digest, content_type=mime, bytes=len(data), width=width, height=height, data=data, published_by=user['id'])
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            row = content(db, user['tenant_id'], digest)
            if row is None:
                raise
        else:
            log(db, user, 'media.published', {'publication_id': row.id, 'asset_id': asset.id, 'sha256': digest})
    if row.revoked_at is not None:
        raise HTTPException(409, REVOKED)
    if row.asset_id != asset.id and db.scalar(select(Audit.id).where(Audit.tenant_id == user['tenant_id'],
            Audit.action == 'media.linked', Audit.detail['asset_id'].as_string() == asset.id,
            Audit.detail['publication_id'].as_string() == row.id).limit(1)) is None:
        log(db, user, 'media.linked', {'publication_id': row.id, 'asset_id': asset.id, 'sha256': digest})
    return row


def revoke(db, user, identity):
    if not effective_roles(user) & {'head', 'admin'}:
        raise HTTPException(403, 'Отозвать публикацию может только руководитель или администратор')
    row = owned(db, PublishedMedia, identity, user['tenant_id'])
    changed = db.execute(update(PublishedMedia).where(PublishedMedia.id == row.id, PublishedMedia.revoked_at.is_(None))
        .values(revoked_at=now(), revoked_by=user['id']), execution_options={'synchronize_session': False}).rowcount
    if changed:
        log(db, user, 'media.revoked', {'publication_id': row.id, 'asset_id': row.asset_id, 'sha256': row.sha256})
    db.refresh(row)
    return row


def asset_publications(db, tenant, assets):
    """Batched export statuses, including identical exports sharing one publication."""
    source = {a.id: a.sha256 for a in assets}
    if not source:
        return {}
    rows = db.execute(select(PublishedMedia, DesignAsset.sha256).options(defer(PublishedMedia.data)).join(DesignAsset,
        (DesignAsset.id == PublishedMedia.asset_id) & (DesignAsset.tenant_id == PublishedMedia.tenant_id))
        .where(PublishedMedia.tenant_id == tenant, DesignAsset.sha256.in_(set(source.values())))).all()
    by_digest = {digest: view(row) for row, digest in rows}
    result = {identity: by_digest.get(digest) for identity, digest in source.items()}
    links = list(db.scalars(select(Audit).where(Audit.tenant_id == tenant, Audit.action == 'media.linked',
        Audit.detail['asset_id'].as_string().in_(source))))
    identities = {entry.detail['publication_id'] for entry in links}
    linked = {row.id: view(row) for row in db.scalars(select(PublishedMedia).options(defer(PublishedMedia.data)).where(
        PublishedMedia.tenant_id == tenant, PublishedMedia.id.in_(identities)))} if identities else {}
    for entry in links:
        result[entry.detail['asset_id']] = linked.get(entry.detail['publication_id'])
    return result


def replace_refs(value, replacements):
    if isinstance(value, dict):
        return {k: replace_refs(v, replacements) for k, v in value.items()}
    if isinstance(value, list):
        return [replace_refs(v, replacements) for v in value]
    return replacements.get(value, value) if isinstance(value, str) else value


def prepare_action(db, user, payload):
    """Reserve unguessable preview URLs in the PRIVATE draft; publish no bytes."""
    from ..connectors.mp_actions import editor_asset_id
    refs = set()
    def collect(value):
        if isinstance(value, dict):
            for item in value.values(): collect(item)
        elif isinstance(value, list):
            for item in value: collect(item)
        elif editor_asset_id(value):
            refs.add(value)
    collect(payload)
    if not refs or not base_url():
        return {}
    require_enabled(user)
    plan, reserved = {}, {}
    for ref in sorted(refs):
        asset = owned(db, DesignAsset, editor_asset_id(ref), user['tenant_id'])
        data, _, _, mime = sanitized(asset)
        digest = hashlib.sha256(data).hexdigest()
        row = content(db, user['tenant_id'], digest)
        if row and row.revoked_at is not None:
            raise HTTPException(409, REVOKED)
        token = row.token if row else reserved.setdefault(digest, secrets.token_urlsafe(24))
        ext = 'png' if mime == 'image/png' else 'jpg'
        plan[ref] = {'token': token, 'url': f'{base_url()}/media/{token}.{ext}'}
    return plan


def publish_action(db, user, row):
    from ..connectors.mp_actions import action_type, editor_asset_id, has_editor_media, EDITOR_PUBLICATION_NOTICE
    if not has_editor_media(row.payload):
        return
    require_enabled(user)
    # Only card actions with a validated factory export can carry private refs.
    if row.kind not in ('card_create', 'card_update', 'card_media') or 'factory' not in row.payload:
        raise HTTPException(422, 'Экспорт нужно выбрать и проверить в фабрике карточек')
    plan = row.preview.get('media_plan') or prepare_action(db, user, row.payload)
    replacements = {ref: url(publish(db, user, editor_asset_id(ref), token=item['token'])) for ref, item in plan.items()}
    row.payload = replace_refs(row.payload, replacements)
    if has_editor_media(row.payload):
        raise HTTPException(422, 'Повторите проверку фото в фабрике')
    adapter = action_type(row.provider, row.kind, row.payload)
    errors = adapter.validate()
    if errors:
        raise HTTPException(422, {'message': 'Не удалось подготовить публикацию', 'errors': errors})
    row.request = adapter.build_request().dump()
    row.preview = {**row.preview, 'after': adapter.desired(), 'media_links': list(dict.fromkeys(replacements.values())),
        'media_plan': {}, 'validation_warnings': [w for w in row.preview.get('validation_warnings', [])
            if w not in (PENDING, EDITOR_PUBLICATION_NOTICE)], 'publication_blocked': False}


class PublicMediaLimiter:
    """Bounded fixed windows per trusted ASGI peer; never retain URL tokens."""
    def __init__(self, limit=1200, window=60, capacity=10000):
        self.limit, self.window, self.capacity = limit, window, capacity
        self.peers, self.lock = OrderedDict(), Lock()

    def allow(self, peer, *, limit=None):
        at = time.monotonic()
        with self.lock:
            start, count = self.peers.pop(peer, (at, 0))
            if at - start >= self.window:
                start, count = at, 0
            self.peers[peer] = (start, count + 1)
            if len(self.peers) > self.capacity:
                self.peers.popitem(last=False)
            return count < (self.limit if limit is None else limit)


def public_read(db, filename):
    match = re.fullmatch(r'([A-Za-z0-9_-]{32,64})\.(png|jpg)', filename)
    if not match:
        return None
    row = db.scalar(select(PublishedMedia).where(PublishedMedia.token == match[1],
        PublishedMedia.tenant_id == public_tenant(), PublishedMedia.revoked_at.is_(None)))
    if row is None or match[2] != ('png' if row.content_type == 'image/png' else 'jpg'):
        return None
    return row
