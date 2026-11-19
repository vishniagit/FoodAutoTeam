"""Editor facade over existing immutable assets, CAS projects and revision chain."""
import base64
import binascii
import hashlib
import io
from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import defer
from ..models import Audit, SKU
from ..workspace_models import BrandPreset, DesignAsset, DesignProject, Employee
from ..design_revision_models import DesignProjectRevision as Revision
from ..security import permissions
from ..domains.platform_v3 import editor_schemas as s
from . import design_revisions as history
from .audit import log
from .operations import claim, owned


def reader(user):
    grants = permissions(user)
    if 'design.read' not in grants and not {'sales.read', 'mp_actions.read'} <= grants:
        raise HTTPException(403, 'Нет доступа к редактору')


def asset_url(identity):
    return '/api/v3/editor/assets/' + identity + '/image'


def asset_view(row, size, metadata=None):
    from .published_media import base_url
    metadata = metadata or {}
    return s.AssetView(id=row.id, name=row.name, kind=row.kind, width=row.width, height=row.height,
                       bytes=size, image_url=asset_url(row.id), created_at=row.created_at.isoformat(),
                       format=metadata.get('format'), encoding=metadata.get('encoding'), publication=metadata.get('publication'),
                       publication_enabled=bool(base_url()))


def decode_image(value):
    prefix, _, encoded = value.partition(',')
    if prefix not in ('data:image/png;base64', 'data:image/jpeg;base64'):
        raise HTTPException(422, 'Нужен PNG или JPG')
    try:
        data = base64.b64decode(encoded, validate=True)
        if not data or len(data) > s.MAX_IMAGE_BYTES:
            raise ValueError()
        with Image.open(io.BytesIO(data)) as image:
            encoding = 'png' if image.format == 'PNG' else 'jpeg' if image.format == 'JPEG' else None
            width, height = image.size
            if encoding is None or prefix != f'data:image/{encoding};base64' or getattr(image, 'n_frames', 1) != 1:
                raise ValueError()
            if not (32 <= width <= 4096 and 32 <= height <= 4096 and width * height <= 4_000_000):
                raise ValueError()
            image.verify()
        # Decode pixels too: verify alone does not detect truncated JPEG streams.
        with Image.open(io.BytesIO(data)) as image:
            image.load()
        return data, width, height, encoding
    except (ValueError, binascii.Error, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise HTTPException(422, 'Повреждённое изображение или превышен лимит 10 МБ / 4 млн пикселей') from None


def make_asset(db, user, sku_id, name, rights, image, kind='source'):
    data, width, height, encoding = decode_image(image)
    row = DesignAsset(tenant_id=user['tenant_id'], sku_id=sku_id, name=name, kind=kind, rights=rights,
                      data=data, width=width, height=height, sha256=hashlib.sha256(data).hexdigest(), creator=user['id'])
    db.add(row)
    db.flush()
    return row, len(data), encoding


PUBLISHABLE_ACTIONS = ('editor.exported', 'photocraft.saved', 'editor.image_saved')


def assets(db, user, sku_id, *, media=False):
    owned(db, SKU, sku_id, user['tenant_id'])
    query = select(DesignAsset, func.length(DesignAsset.data)).options(defer(DesignAsset.data)).where(
        DesignAsset.tenant_id == user['tenant_id'], DesignAsset.sku_id == sku_id)
    if media:
        # Only editor exports and PhotoCraft saves are publishable; raw uploads stay out (P10b rule).
        query = query.where(DesignAsset.id.in_(select(Audit.detail['asset_id'].as_string()).where(
            Audit.tenant_id == user['tenant_id'], Audit.action.in_(PUBLISHABLE_ACTIONS))))
    rows = list(db.execute(query.order_by(DesignAsset.created_at.desc(), DesignAsset.id).limit(100)))
    metadata = {a.detail['asset_id']: a.detail for a in db.scalars(select(Audit).where(
        Audit.tenant_id == user['tenant_id'], Audit.action == 'editor.exported',
        Audit.detail['asset_id'].as_string().in_([row.id for row, _ in rows])))} if rows else {}
    from .published_media import asset_publications
    publications = asset_publications(db, user['tenant_id'], [row for row, _ in rows])
    return [asset_view(row, size, {**metadata.get(row.id, {}), 'publication': publications.get(row.id)}) for row, size in rows]


def workspace(db, user, sku_id):
    from . import codex_runner
    items = assets(db, user, sku_id)
    rows = db.scalars(select(DesignProject).where(DesignProject.tenant_id == user['tenant_id'],
        DesignProject.sku_id == sku_id).order_by(DesignProject.updated_at.desc()).limit(100))
    grants = permissions(user)
    return s.EditorWorkspace(projects=[s.ProjectSummary(id=row.id, title=row.title, version=row.version,
        preview_url=asset_url(row.result_asset_id)) for row in rows if 'editor' in (row.settings or {})],
        assets=items, can_write='design.write' in grants, can_generate='content.write' in grants,
        runner_ready=codex_runner.enabled())


def project(db, user, identity):
    row = owned(db, DesignProject, identity, user['tenant_id'])
    if 'editor' not in (row.settings or {}):
        raise HTTPException(404, 'Проект редактора не найден')
    return row


def revision(db, row, identity):
    rev = db.scalar(select(Revision).where(Revision.tenant_id == row.tenant_id, Revision.project_id == row.id, Revision.id == identity))
    if rev is None or not isinstance(rev.snapshot, dict) or 'editor' not in rev.snapshot or history.integrity(db, rev) != 'verified':
        raise HTTPException(404, 'Версия редактора недоступна')
    return rev


def view(db, row):
    versions = []
    for rev in db.scalars(select(Revision).where(Revision.tenant_id == row.tenant_id,
            Revision.project_id == row.id).order_by(Revision.project_version.desc()).limit(100)):
        if not isinstance(rev.snapshot, dict) or 'editor' not in rev.snapshot or history.integrity(db, rev) != 'verified':
            continue
        render = rev.snapshot.get('render_asset')
        versions.append(s.VersionView(id=rev.id, version=rev.project_version, title=rev.snapshot['project']['title'],
            created_at=rev.captured_at.isoformat(), preview_url=asset_url(render['id']) if render else None))
    comment_rows = list(db.scalars(select(Audit).where(Audit.tenant_id == row.tenant_id, Audit.action == 'editor.comment',
        Audit.detail['project_id'].as_string() == row.id).order_by(Audit.created_at.desc()).limit(50)))
    names = dict(db.execute(select(Employee.subject, Employee.name).where(Employee.tenant_id == row.tenant_id,
        Employee.subject.in_([a.actor for a in comment_rows]))).all()) if comment_rows else {}
    comments = [s.CommentView(id=a.id, author=names.get(a.actor, 'Участник команды'), text=a.detail['text'],
        created_at=a.created_at.isoformat()) for a in comment_rows]
    return s.ProjectView(id=row.id, sku_id=row.sku_id, title=row.title, brief=row.brief, version=row.version,
        document=row.settings['editor'], preview_url=asset_url(row.result_asset_id), versions=versions, comments=comments)


def validate_document(db, user, sku_id, document):
    for layer in document.layers:
        if layer.asset_id:
            asset = owned(db, DesignAsset, layer.asset_id, user['tenant_id'])
            if asset.sku_id != sku_id:
                raise HTTPException(422, 'Фото относится к другому товару')
    # The same cap is enforced by the immutable revision store, before any commit.
    history.bounded(document.model_dump())


def preset(db, user):
    row = db.scalar(select(BrandPreset).where(BrandPreset.tenant_id == user['tenant_id'], BrandPreset.name == 'Редактор SlimTeam · Inter'))
    if row is None:
        row = BrandPreset(tenant_id=user['tenant_id'], name='Редактор SlimTeam · Inter', background='#edf3eb',
            accent='#25644b', text_color='#20392c', font='Arial')
        db.add(row)
        db.flush()
        log(db, user, 'editor.preset_created', {'id': row.id})
    return row


def save(db, user, body, identity=None):
    from ..domains.design import serialize_design_write
    serialize_design_write(db, user)
    owned(db, SKU, body.sku_id, user['tenant_id'])
    row = project(db, user, identity) if identity else None
    if row and row.sku_id != body.sku_id:
        raise HTTPException(422, 'Создайте отдельный проект для другого товара')
    if row:
        claim(db, row, body.version)
    elif body.version != 0:
        raise HTTPException(409, 'Новая версия требует существующего проекта')
    validate_document(db, user, body.sku_id, body.document)
    image, size, encoding = make_asset(db, user, body.sku_id, body.title, 'Авторская композиция; права исходников зарегистрированы', body.preview, 'render')
    if encoding != 'png' or (image.width, image.height) != s.FORMATS[body.document.format]:
        raise HTTPException(422, 'Превью PNG должно соответствовать формату холста')
    p = preset(db, user)
    texts = [layer.text for layer in body.document.layers if layer.kind == 'text' and layer.visible]
    settings = {'editor': body.document.model_dump(), 'composition': {'headline': (texts[0] if texts else body.title)[:120],
        'caption': '\n'.join(texts[1:])[:240], 'layout': 'square' if body.document.format == 'ozon_square' else 'portrait'},
        'preset': {key: getattr(p, key) for key in ('id', 'name', 'background', 'accent', 'text_color', 'font', 'version')}}
    values = dict(sku_id=body.sku_id, title=body.title, brief=body.brief, preset_id=p.id,
        source_asset_id=next((layer.asset_id for layer in body.document.layers if layer.asset_id), image.id),
        result_asset_id=image.id, settings=settings, status='draft', approved_by=None)
    if row:
        for key, value in values.items():
            setattr(row, key, value)
    else:
        row = DesignProject(tenant_id=user['tenant_id'], **values)
        db.add(row)
        db.flush()
    history.capture_transition(db, row, user, 'edited' if identity else 'created')
    log(db, user, 'editor.saved', {'project_id': row.id, 'version': row.version, 'asset_id': image.id, 'bytes': size})
    db.commit()
    return view(db, row)


def restore(db, user, identity, body):
    row = project(db, user, identity)
    rev = revision(db, row, body.revision_id)
    frozen = rev.snapshot
    doc = s.EditorDocument.model_validate(frozen['editor'])
    validate_document(db, user, row.sku_id, doc)
    claim(db, row, body.version)
    row.title, row.brief = frozen['project']['title'], frozen['project']['brief']
    row.settings = {'editor': doc.model_dump(), 'composition': frozen['composition'], 'preset': frozen['preset']}
    row.preset_id = frozen['preset']['id']
    row.source_asset_id, row.result_asset_id = frozen['source_asset']['id'], frozen['render_asset']['id']
    row.status, row.approved_by = 'draft', None
    history.capture_transition(db, row, user, 'edited', 'Восстановлена версия ' + str(rev.project_version))
    log(db, user, 'editor.restored', {'project_id': row.id, 'revision_id': rev.id, 'version': row.version})
    db.commit()
    return view(db, row)


def export(db, user, identity, body):
    row = project(db, user, identity)
    if row.version != body.version:
        raise HTTPException(409, 'Версия изменилась; сохраните и обновите проект')
    image, size, encoding = make_asset(db, user, row.sku_id, f'card_media · {body.format} · {row.title}'[:200],
        'Экспорт композиции; права исходников зарегистрированы', body.image, 'render')
    if (image.width, image.height) != s.FORMATS[body.format] or encoding != body.encoding:
        raise HTTPException(422, 'Размеры или кодировка не соответствуют выбранному формату')
    log(db, user, 'editor.exported', {'project_id': row.id, 'version': row.version, 'sku_id': row.sku_id,
        'asset_id': image.id, 'format': body.format, 'encoding': encoding, 'quality': body.quality, 'bytes': size})
    db.commit()
    return asset_view(image, size, {'format': body.format, 'encoding': encoding})


def projects(db, user, *, q='', sku_id=None, limit=8, cursor=None):
    from sqlalchemy import and_, or_
    from ..workspace_v2_models import WorkspaceProductDetail as Detail
    from ..published_media_models import PublishedMedia
    from . import editor_queue_paging as paging
    from .pagination import utc
    reader(user)
    digest, mark, as_of = paging.scope(user, 'editor.projects', {'q': q, 'sku_id': sku_id}, cursor)
    tenant = user['tenant_id']
    query = (select(DesignProject, SKU.code, SKU.name, Detail.photo_url)
        .join(SKU, and_(SKU.id == DesignProject.sku_id, SKU.tenant_id == tenant))
        .outerjoin(Detail, and_(Detail.sku_id == SKU.id, Detail.tenant_id == tenant))
        .where(DesignProject.tenant_id == tenant,
               DesignProject.settings['editor']['schema_version'].as_integer() == 1,
               DesignProject.updated_at <= as_of))
    if sku_id: query = query.where(DesignProject.sku_id == sku_id)
    if q:
        pattern = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        query = query.where(or_(DesignProject.title.ilike(pattern, escape='\\'),
            SKU.code.ilike(pattern, escape='\\'), SKU.name.ilike(pattern, escape='\\')))
    if mark:
        query = query.where(or_(DesignProject.updated_at < mark.created_at,
            and_(DesignProject.updated_at == mark.created_at, DesignProject.id < mark.identity)))
    rows = list(db.execute(query.order_by(DesignProject.updated_at.desc(), DesignProject.id.desc()).limit(limit + 1)))
    selected = rows[:limit]
    project_map = {r.id: r for r, *_ in selected}
    events = list(db.scalars(select(Audit).where(Audit.tenant_id == tenant,
        Audit.action.in_(('editor.saved', 'editor.restored', 'editor.exported')),
        Audit.detail['project_id'].as_string().in_(list(project_map))).order_by(Audit.created_at.desc(), Audit.id.desc()))) if selected else []
    latest = {}; exports = {}
    for event in events:
        identity = event.detail['project_id']
        if event.action == 'editor.exported':
            if event.detail.get('version') == project_map[identity].version:
                exports.setdefault(identity, event.detail['asset_id'])
        else:
            latest.setdefault(identity, event.actor)
    names = dict(db.execute(select(Employee.subject, Employee.name).where(
        Employee.tenant_id == tenant, Employee.subject.in_(list(latest.values())))).all()) if latest else {}
    publications = dict(db.execute(select(PublishedMedia.asset_id, PublishedMedia.revoked_at).where(
        PublishedMedia.tenant_id == tenant, PublishedMedia.asset_id.in_(list(exports.values())))).all()) if exports else {}
    items = []
    for row, code, name, photo in selected:
        asset = exports.get(row.id)
        status = ('revoked' if publications[asset] else 'published') if asset in publications else 'exported' if asset else 'draft'
        items.append(dict(id=row.id, sku_id=row.sku_id, sku_code=code, sku_name=name, photo_url=photo,
            title=row.title, template=row.settings['editor']['template'], updated_at=utc(row.updated_at).isoformat(),
            updated_by_name=names.get(latest.get(row.id)), revision=row.version, preview_asset_id=asset,
            publication_status=status))
    last = selected[-1][0] if selected else None
    return dict(items=items, reason=None if items else 'нет данных: проекты редактора не найдены',
        next_cursor=paging.bookmark(digest, as_of, last.updated_at, last.id) if len(rows) > limit else None)


def product_photos(db, tenant, sku_ids):
    """R25: a thumbnail per product — the latest saved image, else the WB card photo, else the Ozon one.
    Marketplace URLs pass the same CDN check as the brand card (WB wbbasket/wbstatic, Ozon ozone.ru)."""
    from .brand_card import safe_photo
    from . import content_v2
    from ..marketplace_work_models import MarketplaceOffer as Offer
    result = {}
    if not sku_ids:
        return result
    saved = select(Audit.detail['asset_id'].as_string()).where(Audit.tenant_id == tenant, Audit.action.in_(PUBLISHABLE_ACTIONS))
    for identity, sku_id in db.execute(select(DesignAsset.id, DesignAsset.sku_id).where(DesignAsset.tenant_id == tenant,
            DesignAsset.sku_id.in_(sku_ids), DesignAsset.id.in_(saved)).order_by(DesignAsset.created_at.desc(), DesignAsset.id)):
        result.setdefault(sku_id, asset_url(identity))
    missing = set(sku_ids) - set(result)
    if not missing:
        return result
    from sqlalchemy.exc import SQLAlchemyError
    try:
        # Marketplace photos are a nicety: a deployment without loaded catalogs still shows the picker.
        with db.begin_nested():
            marketplace_photos(db, tenant, missing, result, safe_photo, content_v2, Offer)
    except SQLAlchemyError:
        pass
    return result


def marketplace_photos(db, tenant, missing, result, safe_photo, content_v2, Offer):
    offers = {(o.account_id, o.external_sku): o.sku_id for o in db.scalars(select(Offer).where(
        Offer.tenant_id == tenant, Offer.sku_id.in_(missing)))}
    if not offers:
        return
    for (account, nm), (card, _) in content_v2.latest_cards(db, tenant).items():
        sku_id = offers.get((account, nm))
        if sku_id and sku_id not in result:
            first = (card.get('photos') or [{}])[0] or {}
            url = safe_photo(first.get('c246x328') or first.get('big') or first.get('tm'))
            if url: result[sku_id] = url
    if set(offers.values()) - set(result):
        for (account, code), (row, *_rest) in content_v2.ozon_cards(db, tenant).items():
            sku_id = offers.get((account, code))
            if sku_id and sku_id not in result:
                url = safe_photo((row.get('primary_image') or [None])[0] or (row.get('images') or [None])[0])
                if url: result[sku_id] = url


def products_page(db, user, *, q='', without_projects=False, without_images=False, recent=False, category='',
                  limit=12, cursor=None):
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import and_, or_
    from ..workspace_v2_models import WorkspaceProductDetail as Detail
    from . import platform_products, editor_queue_paging as paging
    reader(user)
    filters = {'q': q, 'without_projects': without_projects}
    # E26 picker filters join the cursor scope only when used, so older cursors stay valid.
    filters.update({key: value for key, value in (('without_images', without_images), ('recent', recent),
                                                   ('category', category)) if value})
    digest, mark, as_of = paging.scope(user, 'editor.products', filters, cursor)
    tenant = user['tenant_id']
    skus = platform_products.catalog(db, user, '')
    categories = sorted({s.category for s in skus if s.category})
    ids = [s.id for s in skus if (not q or q.casefold() in (s.code + ' ' + s.name).casefold())
           and (not category or s.category == category)]
    # Images "in the product" are the publishable media (P10b rule); generation is the latest AI card run.
    saved = select(Audit.detail['asset_id'].as_string()).where(Audit.tenant_id == tenant,
        Audit.action.in_(PUBLISHABLE_ACTIONS))
    images = select(DesignAsset.sku_id, func.count(DesignAsset.id).label('count')).where(
        DesignAsset.tenant_id == tenant, DesignAsset.id.in_(saved)).group_by(DesignAsset.sku_id).subquery()
    generated = select(DesignProject.sku_id, func.max(DesignProject.created_at).label('at')).where(
        DesignProject.tenant_id == tenant, DesignProject.brief.startswith('AI карточка · запуск ')).group_by(
        DesignProject.sku_id).subquery()
    query = select(SKU, Detail.photo_url, images.c.count, generated.c.at).outerjoin(
        Detail, and_(Detail.tenant_id == tenant, Detail.sku_id == SKU.id)).outerjoin(
        images, images.c.sku_id == SKU.id).outerjoin(generated, generated.c.sku_id == SKU.id).where(
        SKU.tenant_id == tenant, SKU.id.in_(ids), SKU.created_at <= as_of)
    if without_projects:
        query = query.where(~select(DesignProject.id).where(DesignProject.tenant_id == tenant,
            DesignProject.sku_id == SKU.id, DesignProject.settings['editor']['schema_version'].as_integer() == 1).exists())
    if without_images:
        query = query.where(images.c.count.is_(None))
    if recent:
        # "Недавно изменённые": any image of the product (upload, render, export) in the last 30 days.
        since = datetime.now(timezone.utc) - timedelta(days=30)
        query = query.where(select(DesignAsset.id).where(DesignAsset.tenant_id == tenant,
            DesignAsset.sku_id == SKU.id, DesignAsset.created_at >= since).exists())
    if mark:
        query = query.where(or_(SKU.created_at < mark.created_at, and_(SKU.created_at == mark.created_at, SKU.id < mark.identity)))
    rows = list(db.execute(query.order_by(SKU.created_at.desc(), SKU.id.desc()).limit(limit + 1)))
    selected = rows[:limit]
    last = selected[-1][0] if selected else None
    photos = product_photos(db, tenant, [r.id for r, *_ in selected])
    return dict(items=[dict(id=r.id, code=r.code, name=r.name, photo_url=photos.get(r.id) or photo, category=r.category or None,
                            images=count or 0, last_image_at=at.isoformat() if at else None)
                       for r, photo, count, at in selected],
        next_cursor=paging.bookmark(digest, as_of, last.created_at, last.id) if len(rows) > limit else None,
        reason=None if rows else 'нет данных: товары по выбранным условиям не найдены', categories=categories)
