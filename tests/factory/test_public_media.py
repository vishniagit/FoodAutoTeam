"""Publication uses only local pixels; no marketplace/client network calls."""
import base64
import hashlib
import io
import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit
from apps.api.mp_action_models import MPAction
from apps.api.published_media_models import PublishedMedia
from apps.api.platform_main import create_app
from apps.api.services import mp_action_worker, published_media
from apps.api.workspace_models import DesignAsset
from conftest import form
from test_editor_media import export
from test_factory import seed_snapshot


@pytest.fixture
def configured(seeded, monkeypatch):
    monkeypatch.setenv('PUBLIC_MEDIA_BASE_URL', 'https://platform.slimteam.ru')
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'test')
    return seeded


def public(client):
    app = create_app(dist='/tmp/codex-P10c-missing-dist')
    app.state.engine = client.app.state.engine
    # Deliberately skip lifespan: no core background jobs/auth services needed.
    return TestClient(app)


def publish(client, asset):
    return client.post('/v3/editor/assets/'+asset['id']+'/publish', json={'confirmed': True})


def test_public_headers_copy_exif_dedup_and_revoke(configured):
    c = configured
    image = Image.new('RGB', (900, 1200), 'green')
    exif = Image.Exif(); exif[270] = 'PRIVATE EXIF'; exif[315] = 'PRIVATE AUTHOR'
    meta = PngImagePlugin.PngInfo(); meta.add_text('XML:com.adobe.xmp', 'PRIVATE XMP')
    out = io.BytesIO(); image.save(out, format='PNG', exif=exif, pnginfo=meta)
    source = out.getvalue()
    asset = c.post('/v3/editor/assets', json={'sku_id': 'sku', 'name': 'Источник', 'rights': 'Наше фото',
        'image': 'data:image/png;base64,'+base64.b64encode(source).decode()}).json()
    response = publish(c, asset)
    assert response.status_code == 200, response.text
    publication = response.json()
    assert publish(c, asset).json() == publication
    anonymous = public(c)
    path = '/' + publication['url'].split('/', 3)[3]
    response = anonymous.get(path)
    assert response.status_code == 200
    assert response.content != source
    assert response.headers['content-type'] == 'image/png'
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert response.headers['content-disposition'] == 'inline'
    assert response.headers['cache-control'] == 'public, max-age=86400'
    assert response.headers['etag'] == '"'+hashlib.sha256(response.content).hexdigest()+'"'
    assert 'set-cookie' not in response.headers
    with Image.open(io.BytesIO(response.content)) as clean:
        assert not clean.getexif() and not clean.info
        assert clean.size == image.size and clean.getpixel((0, 0)) == image.getpixel((0, 0))
    with Session(c.app.state.engine) as db:
        row = db.scalar(select(PublishedMedia))
        assert len(base64.urlsafe_b64decode(row.token+'==')) >= 16
        assert row.data == response.content and row.bytes == len(row.data)
        assert db.get(DesignAsset, asset['id']).data == source
        assert len(list(db.scalars(select(Audit).where(Audit.action == 'media.published')))) == 1
    for role in ['designer', 'marketplace_manager']:
        c.app.state.user['roles'] = [role]
        assert c.post('/v3/editor/publications/'+publication['id']+'/revoke', json={'confirmed': True}).status_code == 403
    c.app.state.user['roles'] = ['head']
    assert c.post('/v3/editor/publications/'+publication['id']+'/revoke', json={'confirmed': False}).status_code == 422
    assert anonymous.get(path).status_code == 200
    result = c.post('/v3/editor/publications/'+publication['id']+'/revoke', json={'confirmed': True})
    assert result.status_code == 200 and result.json()['status'] == 'revoked'
    assert anonymous.get(path).status_code == 404
    assert publish(c, asset).status_code == 409
    with Session(c.app.state.engine) as db:
        assert db.scalar(select(Audit).where(Audit.action == 'media.revoked'))


def test_uniform_404_tenant_extension_and_unpublished(configured):
    c = configured; asset = export(c)
    anonymous = public(c)
    unknown = anonymous.get('/media/'+'x'*32+'.png')
    assert unknown.status_code == 404 and unknown.content == b''
    publication = publish(c, asset).json()
    path = '/' + publication['url'].split('/', 3)[3]
    for bad in [path.replace('.png', '.jpg'), '/media/no-token.png', '/media/a/b.png', asset['image_url'].replace('/api/v3/editor/assets/', '/media/')]:
        response = anonymous.get(bad)
        assert (response.status_code, response.content) == (404, unknown.content)
    with Session(c.app.state.engine) as db:
        row = db.get(PublishedMedia, publication['id']); row.tenant_id = 'foreign'; db.commit()
    response = anonymous.get(path)
    assert (response.status_code, response.content) == (404, unknown.content)


@pytest.mark.parametrize('provider', ['wb', 'ozon', 'ym'])
def test_draft_preview_is_private_publish_only_on_human_confirmation(configured, monkeypatch, provider):
    c = configured; asset = export(c)
    checked = c.post('/v3/factory/products/sku/validate', json=form(provider, photos=[{'url': asset['image_url']}])).json()
    assert checked['valid'], checked['errors']
    assert 'Файл будет опубликован после настройки хранилища' not in checked['warnings']
    action = c.post('/v3/actions', json=checked['draft']).json()['items'][0]
    path = '/' + action['preview']['media_links'][0].split('/', 3)[3]
    assert public(c).get(path).status_code == 404
    with Session(c.app.state.engine) as db:
        assert db.scalar(select(PublishedMedia)) is None
    c.app.state.user['roles'] = ['designer']
    assert c.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1, 'reason': 'Проверены собственные изменения карточки'}).status_code == 403
    c.app.state.user['roles'] = ['head']
    assert c.post('/v3/actions/'+action['id']+'/confirm', json={'version': 9}).status_code == 409
    assert public(c).get(path).status_code == 404
    response = c.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1, 'reason': 'Проверены собственные изменения карточки'})
    assert response.status_code == 200, response.text
    confirmed = response.json()
    link = confirmed['preview']['media_links'][0]
    assert asset['image_url'] not in str(confirmed['payload'])
    assert link in str(confirmed['payload'])
    if provider != 'wb':
        assert link in str(confirmed['request'])
    assert public(c).get(path).status_code == 200
    def forbidden(*args, **kwargs): raise AssertionError('Marketplace calls forbidden')
    with Session(c.app.state.engine) as db:
        assert mp_action_worker.step(db, provider, executor_factory=forbidden) == 'dry_run_ok'
    statuses = c.get('/v3/editor/media/sku').json()
    assert statuses[0]['publication']['url'] == link


def test_disabled_acl_missing_assets_invalid_format_and_limits(configured, monkeypatch):
    c = configured; asset = export(c)
    assert c.post('/v3/editor/assets/'+asset['id']+'/publish', json={}).status_code == 422
    c.app.state.user['roles'] = ['viewer']
    assert publish(c, asset).status_code == 403
    c.app.state.user['roles'] = ['head']
    assert publish(c, {'id': 'missing'}).status_code == 404
    c.app.state.user['tenant_id'] = 'foreign'
    assert publish(c, asset).status_code == 404
    c.app.state.user['tenant_id'] = 'test'
    monkeypatch.delenv('PUBLIC_MEDIA_BASE_URL')
    assert publish(c, asset).status_code == 409
    monkeypatch.setenv('PUBLIC_MEDIA_BASE_URL', 'https://platform.slimteam.ru')
    with Session(c.app.state.engine) as db:
        row = DesignAsset(tenant_id='test', sku_id='sku', name='Bad', rights='Test', kind='render',
            data=b'<svg/>', width=900, height=1200, sha256=hashlib.sha256(b'<svg/>').hexdigest(), creator='owner')
        db.add(row); db.commit(); identity = row.id
    assert publish(c, {'id': identity}).status_code == 422
    anonymous = public(c); anonymous.app.state.media_limiter = published_media.PublicMediaLimiter(limit=2)
    assert anonymous.get('/media/missing.png').status_code == 404
    assert anonymous.get('/media/another.png').status_code == 404
    response = anonymous.get('/media/missing.png')
    assert response.status_code == 429 and response.headers['retry-after'] == '60'
    assert anonymous.app.state.media_limiter.allow('another-peer')


@pytest.mark.parametrize('value,expected', [('', False), ('https://platform.slimteam.ru', True),
    ('http://platform.slimteam.ru', False), ('https://user:pass@platform.slimteam.ru', False),
    ('https://platform.slimteam.ru/path', False), ('http://127.0.0.1:13113', True)])
def test_base_url(value, expected, monkeypatch):
    monkeypatch.setenv('PUBLIC_MEDIA_BASE_URL', value)
    assert bool(published_media.base_url()) == expected


def test_audit_failure_rolls_back_public_copy(configured, monkeypatch):
    c = configured; asset = export(c)
    def fail(*args): raise RuntimeError('Synthetic audit failure')
    monkeypatch.setattr(published_media, 'log', fail)
    with Session(c.app.state.engine) as db:
        with pytest.raises(RuntimeError, match='Synthetic audit'):
            published_media.publish(db, c.app.state.user, asset['id'])
        db.rollback()
        assert db.scalar(select(PublishedMedia)) is None


def test_identical_new_export_shares_link_and_status(configured):
    c = configured
    first, second = export(c), export(c)
    assert first['id'] != second['id']
    one, two = publish(c, first), publish(c, second)
    assert one.json()['url'] == two.json()['url']
    assert all(a['publication']['url'] == one.json()['url'] for a in c.get('/v3/editor/media/sku').json())
    user = c.app.state.user
    c.app.state.user = None
    assert publish(c, first).status_code == 401
    c.app.state.user = user


def test_jpeg_metadata_removed(configured):
    image = Image.new('RGB', (900, 1200), 'white')
    exif = Image.Exif(); exif[270] = 'Private'; exif[274] = 1
    out = io.BytesIO(); image.save(out, format='JPEG', exif=exif)
    c = configured
    asset = c.post('/v3/editor/assets', json={'sku_id': 'sku', 'name': 'JPG', 'rights': 'Наше фото',
        'image': 'data:image/jpeg;base64,'+base64.b64encode(out.getvalue()).decode()}).json()
    publication = publish(c, asset).json()
    assert publication['url'].endswith('.jpg')
    response = public(c).get('/'+publication['url'].split('/', 3)[3])
    assert response.headers['content-type'] == 'image/jpeg'
    with Image.open(io.BytesIO(response.content)) as clean:
        assert not clean.getexif() and 'exif' not in clean.info and 'xmp' not in clean.info
        assert clean.size == image.size


def test_limiter_recovers_and_bounds_memory(monkeypatch):
    at = [0]
    monkeypatch.setattr(published_media.time, 'monotonic', lambda: at[0])
    limiter = published_media.PublicMediaLimiter(limit=1, window=60, capacity=2)
    assert limiter.allow('one') and not limiter.allow('one')
    at[0] = 61
    assert limiter.allow('one')
    assert limiter.allow('two') and limiter.allow('three')
    assert len(limiter.peers) == 2


def test_metadata_variants_share_publication_and_status(configured):
    c = configured; assets = []
    for note in ('private one', 'private two'):
        image = Image.new('RGB', (900, 1200), 'white')
        info = PngImagePlugin.PngInfo(); info.add_text('Author', note)
        output = io.BytesIO(); image.save(output, 'PNG', pnginfo=info)
        asset = c.post('/v3/editor/assets', json={'sku_id': 'sku', 'name': 'Вариант', 'rights': 'Наше фото',
            'image': 'data:image/png;base64,'+base64.b64encode(output.getvalue()).decode()}).json()
        assets.append(asset)
    one, two = [publish(c, asset).json() for asset in assets]
    assert one['url'] == two['url']
    statuses = c.get('/v3/editor/workspace/sku').json()['assets']
    assert all(asset['publication']['url'] == one['url'] for asset in statuses)
    assert c.post('/v3/editor/publications/'+one['id']+'/revoke', json={'confirmed': True}).status_code == 200
    assert all(asset['publication']['status'] == 'revoked' for asset in c.get('/v3/editor/workspace/sku').json()['assets'])


def test_revoke_missing_and_foreign_publication(configured):
    c = configured
    path = '/v3/editor/publications/missing/revoke'
    assert c.post(path, json={'confirmed': True}).status_code == 404
    publication = publish(c, export(c)).json()
    c.app.state.user['tenant_id'] = 'foreign'
    path = '/v3/editor/publications/'+publication['id']+'/revoke'
    assert c.post(path, json={'confirmed': True}).status_code == 404
    c.app.state.user = None
    assert c.post(path, json={'confirmed': True}).status_code == 401


def test_failed_batch_confirmation_rolls_back_publication(configured):
    c = configured; asset = export(c)
    drafts = [c.post('/v3/factory/products/sku/validate', json=form(provider, photos=[{'url': asset['image_url']}])).json()['draft']
              for provider in ('wb', 'ozon')]
    batch = c.post('/v3/actions', json={'items': drafts}).json()
    rows = sorted(batch['items'], key=lambda row: row['id'])
    versions = {rows[0]['id']: 1, rows[1]['id']: 99}
    response = c.post('/v3/actions/batches/'+batch['batch_id']+'/confirm', json={'versions': versions, 'reason': 'Проверены собственные изменения карточек'})
    assert response.status_code == 409
    with Session(c.app.state.engine) as db:
        assert db.scalar(select(PublishedMedia)) is None
        assert db.scalar(select(Audit).where(Audit.action == 'media.published')) is None
        assert all(row.status == 'draft' and row.version == 1 for row in db.scalars(select(MPAction)))


def test_card_media_confirmation_rebuilds_public_request(configured):
    c = configured; asset = export(c)
    seed_snapshot(c, 'wb', [{'nmID': 123, 'subjectID': 900001, 'title': 'Гранола', 'description': 'Описание',
        'brand': 'Slim Team', 'vendorCode': 'P10a-1', 'characteristics': [],
        'dimensions': {'length': 10, 'width': 20, 'height': 30, 'weightBrutto': .15},
        'sizes': [{'techSize': '0', 'skus': ['1234567890123']}], 'photos': [{'big': 'https://example.test/old.jpg'}]}])
    checked = c.post('/v3/factory/products/sku/validate', json=form(mode='update', external_id='123',
        photos=[{'url': asset['image_url']}])).json()
    assert checked['valid'], checked['errors']
    action = c.post('/v3/actions', json=checked['media_draft']).json()['items'][0]
    with Session(c.app.state.engine) as db:
        assert db.scalar(select(PublishedMedia)) is None
    response = c.post('/v3/actions/'+action['id']+'/confirm', json={'version': 1, 'reason': 'Проверены собственные изменения карточки'})
    assert response.status_code == 200
    confirmed = response.json(); link = confirmed['payload']['media'][0]
    assert link.startswith('https://platform.slimteam.ru/media/')
    assert link in str(confirmed['request']) and asset['image_url'] not in str(confirmed['request'])
