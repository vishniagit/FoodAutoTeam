import base64
import io
import json
from pathlib import Path
import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from apps.api.models import Base, SKU, Audit
from apps.api.workspace_models import DesignAsset
from apps.api.security import actor
from apps.api.domains.platform_v3 import design


@pytest.fixture
def setup(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'photo.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine, tables=[SKU.__table__, Audit.__table__, DesignAsset.__table__])
    with Session(engine) as db:
        for tenant in ('one', 'two'):
            db.add(SKU(id='sku-'+tenant, tenant_id=tenant, code=tenant, name='Товар', category='Еда', stock=0, price=0, cost=0))
        db.commit()
    user = {'id': 'designer', 'roles': ['designer'], 'tenant_id': 'one', 'demo': False}
    app = FastAPI(); app.state.engine = engine
    app.include_router(design.router, prefix='/v3')
    app.dependency_overrides[actor] = lambda: user
    with TestClient(app) as client:
        yield client, engine, user
    engine.dispose()


def upload(client, **updates):
    output = io.BytesIO(); Image.new('RGB', (128, 128), 'green').save(output, 'PNG')
    return client.post('/v3/design/assets', json={'sku_id':'sku-one', 'name':'Новое фото', 'rights':'Собственное фото',
        'png':'data:image/png;base64,'+base64.b64encode(output.getvalue()).decode(), **updates})


def test_empty_create_metadata_bytes_pagination_and_audit(setup):
    c, engine, _ = setup
    assert c.get('/v3/design/assets?sku_id=sku-one').json()['items'] == []
    identities = [upload(c).json()['id'] for _ in range(10)]
    page = c.get('/v3/design/assets?sku_id=sku-one&limit=8')
    assert page.status_code == 200 and page.headers['cache-control'] == 'no-store'
    first = page.json(); assert first['has_more'] and len(first['items']) == 8
    second = c.get('/v3/design/assets', params={'sku_id':'sku-one', 'limit':8, 'cursor':first['next_cursor']}).json()
    assert not second['has_more'] and len(second['items']) == 2
    assert set(identities) == {a['id'] for a in first['items']+second['items']}
    detail = c.get('/v3/design/assets/'+identities[0]).json()
    assert detail['rights'] == 'Собственное фото'
    image = c.get(detail['image_url'].removeprefix('/api'))
    assert image.headers['content-type'] == 'image/png'
    assert image.headers['cache-control'] == 'no-store'
    assert Image.open(io.BytesIO(image.content)).size == (128, 128)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DesignAsset)) == 10
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == 'design.asset_created')) == 10
        assert {a.detail['id'] for a in db.scalars(select(Audit).where(Audit.action == 'design.asset_created'))} == set(identities)
        assert {a.detail['asset_id'] for a in db.scalars(select(Audit).where(Audit.action == 'photocraft.saved'))} == set(identities)


@pytest.mark.parametrize('role,read,write', [('head',200,201),('designer',200,201),('product_manager',200,201),('marketplace_manager',403,403),('viewer',403,403)])
def test_rights_on_every_route(setup, role, read, write):
    c, _, user = setup
    identity = upload(c).json()['id']; user['roles'] = [role]
    for path in ('?sku_id=sku-one', '/'+identity, '/'+identity+'/image'):
        assert c.get('/v3/design/assets'+path).status_code == read
    assert upload(c).status_code == write


def test_tenant_cursor_and_validation(setup):
    c, _, user = setup
    identity = upload(c).json()['id']
    for params in ({'limit':0}, {'cursor':'forged'}, {'limit':101}):
        assert c.get('/v3/design/assets', params={'sku_id':'sku-one', **params}).status_code == 422
    assert upload(c, sku_id='sku-two').status_code == 404
    assert upload(c, png='data:image/png;base64,broken').status_code == 422
    assert upload(c, rights='').status_code == 422
    user['tenant_id'] = 'two'
    for suffix in ('', '/image'):
        assert c.get('/v3/design/assets/'+identity+suffix).status_code == 404
    assert c.get('/v3/design/assets?sku_id=sku-one').json()['items'] == []


def test_audit_failure_rolls_back_asset(setup, monkeypatch):
    c, engine, _ = setup
    def fail(*args, **kwargs): raise RuntimeError('audit unavailable')
    monkeypatch.setattr(design.core, 'log', fail)
    with pytest.raises(RuntimeError): upload(c)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DesignAsset)) == 0


def test_platform_csp_and_immutable_only_hashed_vendor_files(tmp_path):
    from apps.api.platform_main import create_app
    (tmp_path/'index.html').write_text('<html>SlimTeam</html>')
    vendor = tmp_path/'vendor/photocraft'; vendor.mkdir(parents=True)
    for file in ('index.html', 'foodautoteam-bridge.js', 'photocraft-web-4cc0a6fe355463b6.js', 'photocraft-web-4cc0a6fe355463b6_bg.wasm'):
        (vendor/file).write_text('fixture')
    c = TestClient(create_app(tmp_path))
    for path in ('/', '/editor', '/vendor/photocraft/index.html', '/vendor/photocraft/foodautoteam-bridge.js',
                 '/vendor/photocraft/photocraft-web-4cc0a6fe355463b6.js', '/vendor/photocraft/photocraft-web-4cc0a6fe355463b6_bg.wasm'):
        r = c.get(path); assert r.status_code == 200
        photo = path.startswith('/vendor/photocraft/')
        assert r.headers['x-frame-options'] == ('SAMEORIGIN' if photo else 'DENY')
        assert ("frame-ancestors 'self'" if photo else "frame-ancestors 'none'") in r.headers['content-security-policy']
        assert ("'wasm-unsafe-eval'" in r.headers['content-security-policy']) == photo
        assert ('immutable' in r.headers['cache-control']) == ('photocraft-web-' in path)
    assert c.get('/vendor/photocraft/missing.wasm').status_code == 404
    escaped = c.get('/vendor/photocraft/%2e%2e/%2e%2e/index.html')
    assert "frame-ancestors 'none'" in escaped.headers['content-security-policy']


def test_photocraft_save_is_publishable_but_raw_upload_is_not(setup):
    from apps.api.services import platform_editor
    c, engine, user = setup
    saved = upload(c).json()["id"]
    with Session(engine) as db:
        raw, _, _ = platform_editor.make_asset(db, user, "sku-one", "Исходник", "Наше фото", upload_png())
        raw_id = raw.id
        db.commit()
        allowed = select(Audit.detail["asset_id"].as_string()).where(
            Audit.tenant_id == "one", Audit.action.in_(platform_editor.PUBLISHABLE_ACTIONS))
        publishable = set(db.scalars(allowed))
    assert saved in publishable and raw_id not in publishable


def upload_png():
    output = io.BytesIO(); Image.new("RGB", (128, 128), "blue").save(output, "PNG")
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()
