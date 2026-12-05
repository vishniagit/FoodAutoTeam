import base64
import io
import os
from copy import deepcopy
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, select, func
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from apps.api.role_policy_models import RolePolicy
from apps.api.models import Base, SKU, Audit
from apps.api.workspace_v2_models import WorkspaceProductDetail
from apps.api.workspace_models import BrandPreset, DesignAsset, DesignProject, Employee
from apps.api.design_revision_models import DesignProjectRevision as Revision
from apps.api.ai_job_models import AIJob
from apps.api.ai_models import AIGlobalSettings, AIRouteConfig, AIBudget, AIMonthLedger
from apps.api.published_media_models import PublishedMedia
from apps.api.access_policy_models import AccessPolicy, AccessPolicyEvidence
from apps.api.security import actor
from apps.api.domains.platform_v3 import editor
from apps.api.services import platform_editor, design_revisions, card_images, ai_jobs, codex_runner


def png(width=900, height=1200, encoding='PNG'):
    out = io.BytesIO()
    Image.new('RGB', (width, height), '#edf3eb').save(out, encoding)
    return 'data:image/' + ('jpeg' if encoding == 'JPEG' else 'png') + ';base64,' + base64.b64encode(out.getvalue()).decode()


DOC = {'schema_version': 1, 'format': 'wb', 'background': '#edf3eb', 'template': 'benefits', 'layers': [
    {'id': 'title', 'kind': 'text', 'name': 'Название', 'text': 'Карточка товара', 'x': 64, 'y': 100, 'width': 700, 'height': 100}]}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    engine = create_engine('sqlite:///' + str(tmp_path / 'editor.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (SKU, Audit, BrandPreset, DesignAsset, DesignProject, Revision, Employee, AIJob, AIGlobalSettings, AIRouteConfig, AIBudget, AIMonthLedger, AccessPolicy, AccessPolicyEvidence, PublishedMedia, WorkspaceProductDetail, RolePolicy)])
    with Session(engine) as db:
        for tenant in ('one', 'two'):
            db.add(SKU(id='sku-' + tenant, tenant_id=tenant, code=tenant, name='Тестовый продукт', category='Еда', brand='', price=0, cost=0, stock=0))
        db.add(Employee(tenant_id='one', name='Дизайнер', subject='designer', roles=['designer'], active=True))
        db.commit()
    user = {'id': 'designer', 'roles': ['designer'], 'tenant_id': 'one', 'demo': False}
    app = FastAPI()
    app.state.engine = engine
    app.include_router(editor.router, prefix='/v3')
    app.dependency_overrides[actor] = lambda: user
    monkeypatch.setenv('PACKAGING_CODEX_DIR', str(tmp_path / 'codex'))
    monkeypatch.setenv('PACKAGING_CODEX_TMPDIR', str(tmp_path / 'codex-tmp'))
    monkeypatch.setattr(codex_runner, 'enabled', lambda: False)
    with TestClient(app) as client:
        yield client, engine, user
    engine.dispose()


def create(client, **changes):
    return client.post('/v3/editor/projects', json={'sku_id': 'sku-one', 'title': 'Тестовая карточка', 'brief': 'Товар на светлом столе',
        'document': deepcopy(DOC), 'preview': png(), **changes})


def test_empty_and_cross_tenant(setup):
    c, _, user = setup
    assert c.get('/v3/editor/workspace/sku-one').json()['projects'] == []
    assert c.get('/v3/editor/media/sku-one').json() == []
    for path in ('workspace/sku-two', 'projects/missing', 'assets/missing/image', 'media/sku-two', 'images/missing'):
        assert c.get('/v3/editor/' + path).status_code == 404
    assert create(c, sku_id='sku-two').status_code == 404
    row = create(c).json()
    user['tenant_id'] = 'two'
    for path in ('projects/' + row['id'], 'assets/' + row['preview_url'].split('/')[-2] + '/image'):
        assert c.get('/v3/editor/' + path).status_code == 404
    assert c.post('/v3/editor/projects/' + row['id'] + '/comments', json={'text': 'Чужое'}).status_code == 404


@pytest.mark.parametrize('role,read,write', [('designer',200,201),('head',200,201),('marketplace_manager',200,403),('viewer',403,403)])
def test_roles_on_every_endpoint(setup, role, read, write):
    c, _, user = setup
    row = create(c).json()
    user['roles'] = [role]
    assert c.get('/v3/editor/workspace/sku-one').status_code == read
    assert c.get('/v3/editor/projects/' + row['id']).status_code == read
    assert c.get('/v3/editor/media/sku-one').status_code == read
    assert c.get(row['preview_url'].removeprefix('/api')).status_code == read
    assert create(c).status_code == write
    assert c.post('/v3/editor/projects/' + row['id'] + '/comments', json={'text':'Сделайте крупнее'}).status_code == (201 if read == 200 else 403)
    upload = {'sku_id':'sku-one','name':'Фото','rights':'Собственное фото','image':png(128,128)}
    assert c.post('/v3/editor/assets',json=upload).status_code == write
    if write == 403:
        prefix = '/v3/editor/projects/' + row['id']
        assert c.put(prefix,json={'sku_id':'sku-one','title':'Карточка','version':1,'document':DOC,'preview':png()}).status_code == 403
        assert c.post(prefix+'/restore',json={'version':1,'revision_id':row['versions'][0]['id']}).status_code == 403
        assert c.post(prefix+'/export',json={'version':1,'format':'wb','encoding':'png','quality':1,'image':png()}).status_code == 403
        assert c.post(prefix+'/images',json={'version':1,'idempotency_key':str(uuid4())}).status_code == 403
        assert c.get('/v3/editor/images/missing').status_code == (404 if read == 200 else 403)


def test_save_versions_restore_cas_and_atomic_audit(setup, monkeypatch):
    c, engine, _ = setup
    response = create(c)
    assert response.status_code == 201, response.text
    first = response.json()
    identity = first['id']
    body = {'sku_id':'sku-one','title':'Новая надпись','version':1,'document':{**DOC,'background':'#ffffff'},'preview':png()}
    response = c.put('/v3/editor/projects/'+identity,json=body)
    assert response.status_code == 200, response.text
    assert response.json()['version'] == 2
    assert c.put('/v3/editor/projects/'+identity,json=body).status_code == 409
    opened = c.get('/v3/editor/projects/'+identity+'/versions/'+first['versions'][0]['id'])
    assert opened.status_code == 200 and opened.json()['document']['background'] == DOC['background']
    assert opened.json()['version'] == 2  # CAS stays bound to current head when opening an old document.
    assert c.get('/v3/editor/projects/'+identity+'/versions/missing').status_code == 404
    restored = c.post('/v3/editor/projects/'+identity+'/restore',json={'version':2,'revision_id':first['versions'][0]['id']})
    assert restored.status_code == 200, restored.text
    assert restored.json()['document']['background'] == DOC['background'] and restored.json()['version'] == 3
    with Session(engine) as db:
        revisions = db.scalars(select(Revision).order_by(Revision.project_version)).all()
        assert len(revisions) == 3 and all(design_revisions.integrity(db, r) == 'verified' for r in revisions)
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action=='editor.saved')) == 2
        count = db.scalar(select(func.count()).select_from(DesignAsset))
    capture = design_revisions.capture_transition
    def fail(*args, **kwargs):
        capture(*args, **kwargs)
        raise RuntimeError('rollback')
    monkeypatch.setattr(design_revisions, 'capture_transition', fail)
    with pytest.raises(RuntimeError):
        c.put('/v3/editor/projects/'+identity,json={**body,'version':3})
    with Session(engine) as db:
        assert db.get(DesignProject, identity).version == 3
        assert db.scalar(select(func.count()).select_from(DesignAsset)) == count


@pytest.mark.parametrize('fmt,size', [('wb',(900,1200)),('ozon_square',(1000,1000)),('ozon_portrait',(900,1200)),('ym',(900,1200))])
@pytest.mark.parametrize('encoding', ['png','jpeg'])
def test_export_dimensions_weight_product_media(setup, fmt, size, encoding):
    c, _, _ = setup
    row = create(c).json()
    body = {'version':1,'format':fmt,'encoding':encoding,'quality':.92,'image':png(*size,'PNG' if encoding=='png' else 'JPEG')}
    response = c.post('/v3/editor/projects/'+row['id']+'/export',json=body)
    assert response.status_code == 201,response.text
    image = response.json()
    assert image['format'] == fmt and image['encoding'] == encoding and image['created_at']
    listed = c.get('/v3/editor/media/sku-one').json()[0]
    assert (listed['format'], listed['encoding'], listed['created_at']) == (fmt, encoding, image['created_at'])
    assert (image['width'],image['height']) == size and image['bytes'] < 10_000_000
    raw = c.get(image['image_url'].removeprefix('/api'))
    assert raw.headers['content-type'] == 'image/'+encoding
    assert len(raw.content) == image['bytes']
    assert [a['id'] for a in c.get('/v3/editor/media/sku-one').json()] == [image['id']]
    assert c.post('/v3/editor/projects/'+row['id']+'/export',json={**body,'image':png(128,128)}).status_code == 422
    assert c.post('/v3/editor/projects/'+row['id']+'/export',json={**body,'version':99}).status_code == 409


def test_invalid_images_and_document(setup):
    c, _, user = setup
    for preview in ('data:image/png;base64,broken','data:image/svg+xml;base64,AAA=',png(64,64)):
        assert create(c,preview=preview).status_code == 422
    assert create(c,document={**DOC,'layers':DOC['layers']*61}).status_code == 422
    assert create(c,document={**DOC,'layers':DOC['layers']*2}).status_code == 422
    bad = {**DOC['layers'][0],'x':float('inf')}
    assert create(c,document={**DOC,'layers':[{**bad,'x':'Infinity'}]}).status_code == 422
    assert create(c,document={**DOC,'layers':[{**DOC['layers'][0],'kind':'photo','asset_id':'missing'}]}).status_code == 404
    user['tenant_id']='two'
    uploaded=c.post('/v3/editor/assets',json={'sku_id':'sku-two','name':'Фото','rights':'Наше фото','image':png(128,128)}).json()
    user['tenant_id']='one'
    assert create(c,document={**DOC,'layers':[{**DOC['layers'][0],'kind':'photo','asset_id':uploaded['id']}]}).status_code == 404


def test_export_weight_limit_and_contract(setup):
    c, _, _ = setup
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        platform_editor.decode_image('data:image/png;base64,'+base64.b64encode(b'x'*10_000_001).decode())
    assert error.value.status_code == 422
    schema=c.get('/openapi.json').json()
    paths=schema['paths']
    assert len([p for p in paths if p.startswith('/v3/editor/')]) == 19
    assert paths['/v3/editor/projects']['post']['responses']['201']['content']['application/json']['schema']['$ref'].endswith('/ProjectView')


def test_mock_image_queue_task_spec_sse_contract_and_revalidation(setup, monkeypatch):
    c, engine, user = setup
    row = create(c).json()
    prefix='/v3/editor/projects/'+row['id']+'/images'
    body={'version':1,'idempotency_key':str(uuid4())}
    assert c.post(prefix,json=body).status_code == 503
    monkeypatch.setattr(codex_runner,'enabled',lambda:True)
    requested=c.post(prefix,json=body)
    assert requested.status_code == 202,requested.text
    job=requested.json()
    assert job['position']==1
    assert c.post(prefix,json=body).json()['id']==job['id']
    assert ai_jobs.spec('card_images').permission=='content.write'
    def generate(value, refs, workdir):
        assert value['input']['variants']==1 and 'светлом столе' in value['prompt']
        return [base64.b64decode(png(900,1200).split(',')[1])]
    monkeypatch.setattr(codex_runner,'generate',generate)
    sessions=sessionmaker(bind=engine)
    with sessions() as db:
        assert ai_jobs.claim(db)==job['id']
    card_images.run_sync(sessions,job['id'])
    finished=c.get('/v3/editor/images/'+job['id'])
    assert finished.json()['status']=='done',finished.text
    assert finished.json()['asset_id']
    assert c.get('/v3/editor/workspace/sku-one').json()['assets'][0]['id']==finished.json()['asset_id']
    user['id']='another-designer'
    assert c.get('/v3/editor/images/'+job['id']).status_code==404


def test_queue_has_one_slot_and_no_automatic_image_retry(setup, monkeypatch):
    c, engine, _ = setup
    monkeypatch.setattr(codex_runner,'enabled',lambda:True)
    rows=[create(c).json(),create(c).json()]
    jobs=[c.post('/v3/editor/projects/'+r['id']+'/images',json={'version':1,'idempotency_key':str(uuid4())}).json() for r in rows]
    assert jobs[1]['position']==2
    from datetime import timedelta
    from apps.api.models import now
    with Session(engine) as db:
        first=ai_jobs.claim(db)
        assert first==jobs[0]['id'] and ai_jobs.claim(db) is None
        db.get(AIJob,first).lease_until=now()-timedelta(seconds=1)
        db.commit()
        assert ai_jobs.claim(db)==jobs[1]['id']
        assert db.get(AIJob,first).status=='failed'


def test_image_job_fails_when_requester_is_deactivated(setup, monkeypatch):
    c, engine, _ = setup
    monkeypatch.setattr(codex_runner,'enabled',lambda:True)
    row=create(c).json()
    job=c.post('/v3/editor/projects/'+row['id']+'/images',json={'version':1,'idempotency_key':str(uuid4())}).json()
    with Session(engine) as db:
        assert ai_jobs.claim(db)==job['id']
        db.scalar(select(Employee)).active=False
        db.commit()
    def forbidden(*args):
        raise AssertionError('Deactivated requester must never reach the runner')
    monkeypatch.setattr(codex_runner,'generate',forbidden)
    card_images.run_sync(sessionmaker(bind=engine),job['id'])
    with Session(engine) as db:
        assert db.get(AIJob,job['id']).status=='failed'


def test_postgres_concurrent_claim_has_one_image_slot():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('TEST_DATABASE_URL is not configured')
    schema = 'p10b_slot_' + uuid4().hex
    admin = create_engine(url)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine = create_engine(url, connect_args={'options': f'-csearch_path={schema}'})
    try:
        Base.metadata.create_all(engine, tables=[AIJob.__table__, Audit.__table__])
        with Session(engine) as db:
            for i in range(2):
                db.add(AIJob(tenant_id='tenant-'+str(i), task_code='card_images', subject_type='design_revision',
                    subject_id=str(i), requested_by='designer', roles=['designer'], idempotency_key=str(uuid4()), status='queued'))
            db.commit()
        barrier = Barrier(2)
        def take(_):
            with Session(engine) as db:
                barrier.wait(timeout=10)
                return ai_jobs.claim(db)
        with ThreadPoolExecutor(max_workers=2) as pool:
            claimed = list(pool.map(take, range(2)))
        assert sum(identity is not None for identity in claimed) == 1
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(AIJob).where(AIJob.status=='running')) == 1
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


def test_recent_projects_keyset_search_metadata_and_tenant(setup):
    from datetime import timedelta
    from apps.api.models import now
    c, engine, user = setup
    assert c.get('/v3/editor/projects').json()['items'] == []
    assert c.get('/v3/editor/products?without_projects=true').json()['items'][0]['id'] == 'sku-one'
    ids = [create(c, title='Карточка ' + str(i)).json()['id'] for i in range(4)]
    with Session(engine) as db:
        stamp = now()-timedelta(hours=1)
        for identity in ids: db.get(DesignProject, identity).updated_at=stamp
        db.commit()
    first = c.get('/v3/editor/projects?limit=2').json()
    assert [p['id'] for p in first['items']]==sorted(ids,reverse=True)[:2]
    assert first['next_cursor']
    p=first['items'][0]
    assert p['sku_id']=='sku-one' and p['sku_code']=='one' and p['sku_name']=='Тестовый продукт'
    assert p['updated_by_name']=='Дизайнер' and p['revision']==1 and p['template']=='benefits'
    assert p['publication_status']=='draft' and p['preview_asset_id'] is None
    second=c.get('/v3/editor/projects',params={'cursor':first['next_cursor'],'limit':2}).json()
    assert [p['id'] for p in second['items']]==sorted(ids,reverse=True)[2:]
    assert second['next_cursor'] is None
    assert c.get('/v3/editor/projects?q=Карточка').json()['items']
    assert len(c.get('/v3/editor/projects?q=one&sku_id=sku-one').json()['items'])==4
    assert not c.get('/v3/editor/projects?q=%').json()['items']
    assert not c.get('/v3/editor/projects?sku_id=sku-two').json()['items']
    assert not c.get('/v3/editor/products?without_projects=true').json()['items']
    assert c.get('/v3/editor/projects?limit=101').status_code==422
    assert c.get('/v3/editor/projects?cursor=bad').status_code==422
    assert c.get('/v3/editor/projects',params={'cursor':first['next_cursor'],'q':'changed'}).status_code==422
    user['tenant_id']='two'
    assert c.get('/v3/editor/projects').json()['items']==[]
    assert c.get('/v3/editor/projects',params={'cursor':first['next_cursor']}).status_code==422


@pytest.mark.parametrize('role,expected',[('head',200),('marketplace_manager',200),('designer',200),('viewer',403),('finance',403)])
def test_editor_start_endpoints_same_reader_permissions(setup,role,expected):
    c,_,user=setup
    user['roles']=[role]
    for path in ('/v3/editor/projects','/v3/editor/products'):
        assert c.get(path).status_code==expected


def test_recent_project_export_status_and_product_paging(setup):
    c,engine,_=setup
    project=create(c).json()
    asset=c.post('/v3/editor/projects/'+project['id']+'/export',json={'version':1,'format':'wb','encoding':'png','quality':1,'image':png()}).json()
    p=c.get('/v3/editor/projects').json()['items'][0]
    assert p['preview_asset_id']==asset['id'] and p['publication_status']=='exported'
    with Session(engine) as db:
        db.add(SKU(id='extra',tenant_id='one',code='EXTRA',name='Ещё товар',category='Еда',price=0,cost=0,stock=0))
        db.commit()
    page=c.get('/v3/editor/products?limit=1').json()
    assert page['next_cursor']
    second=c.get('/v3/editor/products',params={'limit':1,'cursor':page['next_cursor']}).json()
    assert second['items'][0]['id']!=page['items'][0]['id'] and second['next_cursor'] is None
    assert [p['id'] for p in c.get('/v3/editor/products?q=extra&without_projects=true').json()['items']]==['extra']


def test_e26_product_picker_status_and_filters(setup):
    c, engine, user = setup
    with Session(engine) as db:
        db.add(SKU(id='extra', tenant_id='one', code='EXTRA', name='Ещё товар', category='Напитки', price=0, cost=0, stock=0))
        db.commit()
    page = c.get('/v3/editor/products').json()
    assert page['categories'] == ['Еда', 'Напитки']
    assert {p['id']: (p['images'], p['last_image_at'], p['category']) for p in page['items']} == {
        'sku-one': (0, None, 'Еда'), 'extra': (0, None, 'Напитки')}
    assert c.get('/v3/editor/products?recent=true').json()['items'] == []
    project = create(c).json()
    c.post('/v3/editor/projects/' + project['id'] + '/export', json={'version': 1, 'format': 'wb', 'encoding': 'png', 'quality': 1, 'image': png()})
    items = {p['id']: p for p in c.get('/v3/editor/products').json()['items']}
    assert items['sku-one']['images'] == 1 and items['extra']['images'] == 0
    assert [p['id'] for p in c.get('/v3/editor/products?without_images=true').json()['items']] == ['extra']
    assert [p['id'] for p in c.get('/v3/editor/products?recent=true').json()['items']] == ['sku-one']
    assert [p['id'] for p in c.get('/v3/editor/products', params={'category': 'Напитки'}).json()['items']] == ['extra']
    first = c.get('/v3/editor/products?limit=1&without_images=true').json()
    assert first['next_cursor'] is None
    paged = c.get('/v3/editor/products?limit=1').json()
    assert c.get('/v3/editor/products', params={'limit': 1, 'cursor': paged['next_cursor'], 'category': 'Еда'}).status_code == 422
