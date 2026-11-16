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


def assets(db, user, sku_id, *, media=False):
    owned(db, SKU, sku_id, user['tenant_id'])
    query = select(DesignAsset, func.length(DesignAsset.data)).options(defer(DesignAsset.data)).where(
        DesignAsset.tenant_id == user['tenant_id'], DesignAsset.sku_id == sku_id)
    if media:
        query = query.where((DesignAsset.kind == 'source') | DesignAsset.id.in_(
            select(Audit.detail['asset_id'].as_string()).where(
                Audit.tenant_id == user['tenant_id'], Audit.action == 'editor.exported')))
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
