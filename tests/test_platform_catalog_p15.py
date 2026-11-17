from tests.xlsx_golden import golden
"""P15 contracts: offline core commands, atomicity, CAS, roles and XLSX."""
import base64
from datetime import date, timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from openpyxl import load_workbook, Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.models import Audit, SKU, Task, now
from apps.api.marketplace_work_models import MarketplaceOffer as Offer
from apps.api.security import actor, PERMISSIONS
from apps.api.services import platform_catalog, ai_jobs
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401

ROOT = '/v3/products/catalog'


@pytest.fixture(autouse=True)
def tenant(monkeypatch):
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'pa1')


READS = ['/choices', '/offers', '/documents', '/expiry', '/import/history', '/import/defects', '/import/columns', '/import/accounts', '/import/template']


@pytest.mark.parametrize('path', READS)
def test_empty_and_authentication(client, path):
    response = client.get(ROOT+path)
    assert response.status_code == 200, response.text
    app.dependency_overrides.pop(actor)
    assert client.get(ROOT+path).status_code == 401


def test_every_catalog_route_requires_identity_and_its_permission(client, monkeypatch):
    import re
    cases = [(method, re.sub(r'\{[^}]+\}', 'missing', path))
        for path, definition in app.openapi()['paths'].items() if path.startswith(ROOT+'/')
        for method in definition if method in {'get', 'put', 'post', 'patch', 'delete'}]
    assert len(cases) == 36  # + S7 status, status-reasons, status-history, switch-off-candidates
    for anonymous in (True, False):
        if anonymous: app.dependency_overrides.pop(actor)
        else:
            app.dependency_overrides[actor] = lambda: user('viewer')
            monkeypatch.setitem(PERMISSIONS, 'viewer', set())
        for method, path in cases:
            response = client.request(method, path, **({} if method == 'get' else {'json': {}}))
            assert response.status_code == (401 if anonymous else 403), (method, path, response.text)


def test_missing_objects_and_archive_restore_lifecycle(client, populated):
    for path in ['/items/missing/data', '/offers/missing/history', '/documents/missing/history', '/items/missing/attributes/visual_brief/history']:
        assert client.get(ROOT+path).status_code == 404
    assert client.post(ROOT+'/items/sku/status', json={'version': 1}).status_code == 200
    data = client.get(ROOT+'/items/sku/data').json()['core']
    assert data['status'] == 'archived' and data['version'] == 2
    assert client.put(ROOT+'/items/sku/spec', json={'version': 0}).status_code == 409
    assert client.post(ROOT+'/items/sku/status', json={'version': 1}).status_code == 409
    assert client.post(ROOT+'/items/sku/status', json={'version': 2}).status_code == 200
    assert client.get(ROOT+'/items/sku/data').json()['core']['status'] == 'draft'


def test_mapping_cannot_use_foreign_sku(client, populated, engine):
    assert client.put(ROOT+'/offers/mapping', json={'items': [mapping(sku='secret')]}).status_code == 404
    with Session(engine) as db: assert db.get(Offer, 'offer-wb').sku_id == 'sku'


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'designer'])
def test_roles_and_tenant(client, populated, role):
    app.dependency_overrides[actor] = lambda: user(role)
    for path in ['/choices', '/offers', '/items/sku/data', '/offers/offer-wb/history']:
        result = client.get(ROOT+path)
        assert result.status_code == 200, result.text
        assert 'secret' not in result.text and 'cost' not in result.text
    assert client.get(ROOT+'/items/secret/data').status_code == 404
    assert client.get(ROOT+'/import/history').status_code == (200 if role == 'head' else 403)
    assert client.get(ROOT+'/documents').status_code == (200 if role == 'head' else 403)


def mapping(identity='offer-wb', version=1, sku='empty', sku_version=1):
    return {'offer_id': identity, 'version': version, 'sku_id': sku, 'sku_version': sku_version, 'packaging': 'product', 'unit_factor': 1}


def test_atomic_mapping_task_closure_history_and_unlink(client, populated, engine):
    with Session(engine) as db:
        db.add(Task(tenant_id='pa1', title='Сопоставить', role='marketplace_manager', source='marketplace_mapping', object_ref='offer-wb', status='open', due_at=now()))
        db.commit()
    assert client.put(ROOT+'/offers/mapping', json={'items': [mapping(), mapping('offer-ozon', version=99)]}).status_code == 409
    with Session(engine) as db:
        assert db.get(Offer, 'offer-wb').sku_id == 'sku'
        assert not db.scalar(select(Audit).where(Audit.action == 'marketplace.offer_linked'))
    result = client.put(ROOT+'/offers/mapping', json={'items': [mapping(), mapping('offer-ozon')]})
    assert result.status_code == 200, result.text
    with Session(engine) as db:
        assert db.get(Offer, 'offer-wb').sku_id == 'empty'
        assert db.scalar(select(Task).where(Task.source == 'marketplace_mapping')).status == 'done'
    assert client.post(ROOT+'/offers/offer-wb/unlink', json={'version': 1}).status_code == 409
    result = client.post(ROOT+'/offers/offer-wb/unlink', json={'version': 2})
    assert result.status_code == 200, result.text
    history = client.get(ROOT+'/offers/offer-wb/history').json()['items']
    assert len(history) == 2 and history[0]['action'] == 'marketplace.offer_unlinked'
    with Session(engine) as db:
        assert db.get(Offer, 'offer-wb').sku_id is None
        assert db.scalar(select(Task).where(Task.source == 'marketplace_mapping', Task.status == 'open'))
    assert client.put(ROOT+'/offers/mapping', json={'items': [mapping(), mapping()]}).status_code == 422


def test_create_from_offer_idempotent_by_cas_and_guard(client, populated, engine):
    assert client.post(ROOT+'/offers/offer-wb/unlink', json={'version': 1}).status_code == 200
    body = {'version': 2, 'product': {'code': 'NEW-15', 'name': 'Новый продукт', 'category': 'Еда', 'price': '150.50', 'cost': '20.25'}}
    result = client.post(ROOT+'/offers/offer-wb/create', json=body)
    assert result.status_code == 201, result.text
    identity = result.json()['id']
    assert any(row['id'] == identity for row in client.get('/v3/products').json()['items'])
    assert client.post(ROOT+'/offers/offer-wb/create', json=body).status_code == 409
    with Session(engine) as db:
        assert db.get(Offer, 'offer-wb').sku_id == identity
        assert len(list(db.scalars(select(SKU).where(SKU.code == 'NEW-15')))) == 1
    # Financial facts stay on the unchanged external offer; existing money
    # services resolve its new SKU through this same mapping.
    assert client.get('/v3/products/'+identity).status_code == 200


def test_mapping_rolls_back_if_projection_fails(client, populated, engine, monkeypatch):
    from apps.api.services import facts_v3
    def fail(*args): raise RuntimeError('Projection fixture failure')
    monkeypatch.setattr(facts_v3, 'rebuild', fail)
    with pytest.raises(RuntimeError, match='Projection fixture failure'):
        client.put(ROOT+'/offers/mapping', json={'items': [mapping()]})
    with Session(engine) as db:
        assert db.get(Offer, 'offer-wb').sku_id == 'sku'
        assert not db.scalar(select(Audit).where(Audit.action == 'marketplace.offer_linked'))


def test_mapping_refreshes_registry_revenue_and_real_cost_projection(client, engine):
    from test_reports_v3 import seed_marketplace
    from apps.api.services import facts_v3
    from apps.api.report_models import FactSKUDay
    from decimal import Decimal
    with Session(engine) as db:
        seed_marketplace(db)
        db.get(SKU, 'sku').status = 'active'
        db.add(SKU(id='target', tenant_id='p9', code='TARGET', name='Новый внутренний товар', category='Еда', stock=0, price=100, cost=30, status='active'))
        facts_v3.rebuild(db, 'p9', date(2026, 10, 1), date(2026, 10, 31)); db.commit()
    app.dependency_overrides[actor] = lambda: user(tenant='p9')
    before = client.get('/v3/products/target').json()['product']['revenue']['value']
    assert before is None  # no offer means no confirmed zero
    result = client.put(ROOT+'/offers/mapping', json={'items': [mapping('offer', sku='target')]})
    assert result.status_code == 200, result.text
    revenue = client.get('/v3/products/target').json()['product']['revenue']['value']
    assert Decimal(revenue) == Decimal('220.02')
    with Session(engine) as db:
        projected = db.scalar(select(FactSKUDay).where(FactSKUDay.tenant_id == 'p9', FactSKUDay.offer == '123'))
        assert projected.sku_id == 'target' and projected.cogs == Decimal('60')
    # Unlink moves revenue to the existing unassigned grain immediately.
    assert client.post(ROOT+'/offers/offer/unlink', json={'version': 2}).status_code == 200
    with Session(engine) as db:
        assert db.scalar(select(FactSKUDay.sku_id).where(FactSKUDay.tenant_id == 'p9', FactSKUDay.offer == '123')) is None
    created = client.post(ROOT+'/offers/offer/create', json={'version': 3, 'product': {
        'code': 'NEW-REVENUE', 'name': 'Товар из предложения с продажами', 'category': 'Еда', 'price': '100', 'cost': '40'}})
    assert created.status_code == 201, created.text
    identity = created.json()['id']
    registry = client.get('/v3/products').json()['items']
    assert Decimal(next(row for row in registry if row['id'] == identity)['revenue']['value']) == Decimal('220.02')
    with Session(engine) as db:
        assert db.scalar(select(FactSKUDay.cogs).where(FactSKUDay.tenant_id == 'p9', FactSKUDay.offer == '123')) == Decimal('80')


def test_data_edit_cas_spec_reaches_factory_source(client, populated, engine):
    core = client.get(ROOT+'/items/sku/data').json()['core']
    body = {k: core[k] for k in ('version', 'name', 'brand', 'category', 'ean', 'is_bundle')}
    body['name'] = 'Обновлённый товар'
    assert client.patch(ROOT+'/items/sku/data', json=body).status_code == 200
    assert client.patch(ROOT+'/items/sku/data', json=body).status_code == 409
    spec = {'version': 0, 'ingredients': 'Яблоки', 'energy_kcal': '123.45', 'protein_g': '1.25', 'source_note': 'Упаковка производителя'}
    assert client.put(ROOT+'/items/sku/spec', json=spec).status_code == 200
    assert client.put(ROOT+'/items/sku/spec', json=spec).status_code == 409
    factory = client.get('/v3/factory/products/sku')
    assert factory.status_code == 200, factory.text
    assert factory.json()['source_facts']['Энергетическая ценность, ккал/100 г'] == '123.45'
    with Session(engine) as db:
        assert ai_jobs.content_source(db, user(), 'sku')['Белки, г/100 г'] == '1.25'
        assert db.scalar(select(Audit).where(Audit.action == 'food_spec.updated'))


def test_operational_owner_role_cas_geometry(client, populated):
    body = {'version': 0, 'sku_version': 1, 'value': 123, 'owner_role': 'product_manager', 'source_kind': 'manual',
        'source_ref': 'Замер упаковки', 'effective_on': str(date.today()), 'idempotency_key': str(uuid4())}
    path = ROOT+'/items/sku/attributes/package_length_mm'
    assert client.put(path, json=body).status_code == 200
    assert client.put(path, json=body).status_code == 200  # existing idempotency
    body['idempotency_key'] = str(uuid4())
    assert client.put(path, json=body).status_code == 409
    app.dependency_overrides[actor] = lambda: user('designer')
    body['version'] = 1
    assert client.put(path, json=body).status_code == 403
    attr = next(a for a in client.get(ROOT+'/items/sku/data').json()['attributes'] if a['key'] == 'visual_brief')
    assert attr['may_write']


def test_provenance_visible_and_field_history(client, populated, engine):
    from apps.api.services import core_field_provenance as provenance
    with Session(engine) as db:
        actual = provenance.actual(db, user(), 'sku', 'name')
    body = {'version': 0, 'sku_version': 1, 'field_value_hash': actual['field_value_hash'], 'owner_role': 'head',
        'source_system': 'company_register', 'source_ref': 'Реестр товаров', 'effective_on': str(date.today()), 'idempotency_key': str(uuid4())}
    result = client.put(ROOT+'/items/sku/provenance/name', json=body)
    assert result.status_code == 200, result.text
    data = client.get(ROOT+'/items/sku/data').json()
    origin = next(p for p in data['provenance'] if p['field_key'] == 'name')
    assert origin['source'] == 'Реестр компании' and origin['current']
    path = ROOT+'/items/sku/attributes/visual_brief'
    assert client.get(path+'/history').json()['items'] == []
    attribute = {'version': 0, 'sku_version': 1, 'owner_role': 'designer', 'value': 'Упаковка светлая', 'source_kind': 'manual',
        'source_ref': 'Задание дизайнера', 'effective_on': str(date.today()), 'idempotency_key': str(uuid4())}
    assert client.put(path, json=attribute).status_code == 200
    assert len(client.get(path+'/history').json()['items']) == 1
    assert client.get(ROOT+'/items/secret/attributes/visual_brief/history').status_code == 404


def test_bulk_unlink_is_atomic_and_expiry_policy_is_versioned(client, populated, engine):
    body = {'items': [{'offer_id': 'offer-wb', 'version': 1}, {'offer_id': 'offer-ozon', 'version': 999}]}
    assert client.post(ROOT+'/offers/unlink', json=body).status_code == 409
    with Session(engine) as db: assert db.get(Offer, 'offer-wb').sku_id == 'sku'
    body['items'][1]['version'] = 1
    assert client.post(ROOT+'/offers/unlink', json=body).status_code == 200
    with Session(engine) as db: assert db.get(Offer, 'offer-wb').sku_id is None
    policy = {'version': 0, 'enabled': False, 'routes': {str(n): 'head' for n in [60, 30, 7, 0]}}
    assert client.put(ROOT+'/expiry/policy', json=policy).status_code == 200
    assert client.put(ROOT+'/expiry/policy', json=policy).status_code == 409
    assert not client.get(ROOT+'/expiry').json()['policy']['enabled']


def test_document_upload_reminder_and_download(client, populated, engine):
    from reportlab.pdfgen.canvas import Canvas
    pdf = BytesIO()
    canvas = Canvas(pdf); canvas.drawString(20, 20, 'P15 offline fixture'); canvas.save()
    body = {'sku_id': 'sku', 'kind': 'declaration', 'number': 'P15-123', 'valid_from': str(date.today()-timedelta(days=50)),
        'valid_until': str(date.today()+timedelta(days=5)), 'file': {'file_name': 'quality.pdf', 'mime_type': 'application/pdf',
        'content_base64': base64.b64encode(pdf.getvalue()).decode()}, 'request_id': str(uuid4())}
    result = client.post(ROOT+'/documents', json=body)
    assert result.status_code == 201, result.text
    assert client.post(ROOT+'/documents', json=body).json()['reused']
    doc = client.get(ROOT+'/documents?expiring=true').json()['items'][0]
    assert client.get(doc['file_ref'].removeprefix('/api')).content.startswith(b'%PDF')
    config = client.get(ROOT+'/expiry').json()['policy']
    result = client.post(ROOT+'/expiry/scan', json={'policy_version': config['version']})
    assert result.status_code == 200, result.text
    with Session(engine) as db:
        assert db.scalar(select(Task).where(Task.source == 'quality_doc_expiring', Task.object_ref == doc['id']))
    assert client.get(ROOT+'/documents/'+doc['id']+'/history').status_code == 200
    body.update(revision='wrong', file=None, file_ref=doc['file_ref'], request_id=str(uuid4()))
    assert client.put(ROOT+'/documents/'+doc['id'], json=body).status_code == 409


def fixture_workbook():
    book = Workbook(); sheet = book.active; sheet.title = 'Товары'
    sheet.append(['Артикул', 'Название', 'Категория', 'Цена', 'Себестоимость', 'Калории'])
    sheet.append(['P15-IMPORT', 'Импортированный товар', 'Еда', '125.50', '31.20', '95.25'])
    sheet.append(['BAD-EAN', 'Дефектный товар', 'Еда', '', '', ''])
    stream = BytesIO(); book.save(stream)
    return base64.b64encode(stream.getvalue()).decode()


def test_import_template_preview_apply_history_and_stale(client, populated):
    template = client.get(ROOT+'/import/template').json()
    assert 'Товары' in load_workbook(BytesIO(base64.b64decode(template['content_base64']))).sheetnames
    body = {'xlsx_base64': fixture_workbook(), 'sheet_name': 'Товары', 'header_row': 1, 'mapping': {'code': 'Артикул', 'name': 'Название', 'category': 'Категория', 'price': 'Цена', 'cost': 'Себестоимость', 'energy_kcal': 'Калории'}}
    assert client.post(ROOT+'/import/inspect', json={'xlsx_base64': body['xlsx_base64']}).status_code == 200
    result = client.post(ROOT+'/import/preview', json=body)
    assert result.status_code == 200, result.text
    preview = result.json()
    assert len(preview['rows']) == 2 and preview['rows'][1]['new_product_errors']
    recorded = client.post(ROOT+'/import/defects', json={**body, 'source_sha256': preview['source_sha256'], 'catalog_hash': preview['catalog_hash']})
    assert recorded.status_code == 200, recorded.text
    defects = client.get(ROOT+'/import/defects').json()['items']
    assert defects and all(d['can_decide'] for d in defects)
    defect = defects[0]
    decided = client.patch(ROOT+'/import/defects/'+defect['id'], json={'version': defect['version'], 'status': 'dismissed', 'reason': 'Проверена тестовая матрица'})
    assert decided.status_code == 200, decided.text
    apply = {**body, 'source_sha256': preview['source_sha256'], 'catalog_hash': preview['catalog_hash'], 'idempotency_key': str(uuid4()),
        'selections': [{'row': 2, 'mode': 'create', 'reason': 'Проверена матрица'}]}
    result = client.post(ROOT+'/import/apply', json=apply)
    assert result.status_code == 200, result.text
    assert result.json()['created'] == 1
    assert client.post(ROOT+'/import/apply', json=apply).status_code == 200
    assert len(client.get(ROOT+'/import/history').json()['items']) == 1
    apply['idempotency_key'] = str(uuid4())
    assert client.post(ROOT+'/import/apply', json=apply).status_code == 409


def test_import_partial_result_reports_failed_rows_and_preserves_success(client, populated):
    body = {'xlsx_base64': fixture_workbook(), 'sheet_name': 'Товары', 'header_row': 1,
        'mapping': {'code': 'Артикул', 'name': 'Название', 'category': 'Категория', 'price': 'Цена', 'cost': 'Себестоимость', 'energy_kcal': 'Калории'}}
    preview = client.post(ROOT+'/import/preview', json=body).json()
    payload = {**body, 'source_sha256': preview['source_sha256'], 'catalog_hash': preview['catalog_hash'], 'idempotency_key': str(uuid4()),
        'selections': [{'row': n, 'mode': 'create', 'reason': 'Проверена частичная обработка'} for n in (2, 3)]}
    result = client.post(ROOT+'/import/apply', json=payload)
    assert result.status_code == 200, result.text
    data = result.json()
    assert data['created'] == 1 and data['failed'] == 1
    assert data['rows'][1]['row'] == 3 and data['rows'][1]['status'] == 'error' and data['rows'][1]['message']
    replay = client.post(ROOT+'/import/apply', json=payload).json()
    assert replay['unchanged'] and replay['created'] == 1 and replay['failed'] == 1


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'designer'])
def test_extended_export_literal_fields_dates_money_and_rights(client, populated, engine, role):
    with Session(engine) as db:
        db.get(SKU, 'sku').name = '=HYPERLINK("bad")'
        db.commit()
    app.dependency_overrides[actor] = lambda: user(role)
    result = client.post(ROOT+'/export', json={'ids': ['sku'], 'include_cost': role == 'head'})
    assert result.status_code == 200, result.text
    book = golden(result, engine, 'platform.catalog.exported')
    assert {'Товары', 'Пищевые сведения', 'Документы', 'Операционные атрибуты', 'Условия выгрузки'} <= set(book.sheetnames)
    assert all(cell.data_type != 'f' for row in book['Товары'] for cell in row)
    sheet = book['Товары']; headers = [c.value for c in sheet[1]]
    assert ('Себестоимость' in headers) == (role == 'head')
    cell = sheet.cell(2, headers.index('Цена')+1)
    assert cell.data_type == 'n' and cell.value == 100 and '₽' in cell.number_format
    assert book['Предложения площадок'].max_row == 4
    assert client.post(ROOT+'/export', json={'ids': ['secret']}).status_code == 404
    if role != 'head': assert client.post(ROOT+'/export', json={'ids': ['sku'], 'include_cost': True}).status_code == 403


@pytest.mark.parametrize('role', ['marketplace_manager', 'designer'])
@pytest.mark.parametrize('method,path,body', [
    ('put', '/offers/mapping', {'items': [mapping()]}), ('post', '/offers/offer-wb/unlink', {'version': 1}),
    ('patch', '/items/sku/data', {'version': 1, 'name': 'Изменённый', 'category': 'Еда'}),
    ('post', '/items/sku/status', {'version': 1}), ('put', '/items/sku/spec', {'version': 0}),
    ('post', '/import/inspect', {'xlsx_base64': 'anything'}), ('post', '/import/preview', {'xlsx_base64': 'x', 'sheet_name': 'x', 'mapping': {}}),
    ('post', '/expiry/scan', {'policy_version': 0})])
def test_write_rights(client, populated, role, method, path, body):
    app.dependency_overrides[actor] = lambda: user(role)
    assert getattr(client, method)(ROOT+path, json=body).status_code == 403


def test_catalog_export_audits_after_read_only_source_snapshot(client, populated, engine, monkeypatch):
    from contextlib import contextmanager
    from sqlalchemy import text
    from apps.api.services import catalog_export_runtime
    original = catalog_export_runtime.frozen_session
    @contextmanager
    def read_only(engine, source_db=None):
        if source_db is not None:
            yield source_db
            return
        with original(engine) as source:
            source.execute(text('PRAGMA query_only = ON'))
            try:
                yield source
            finally:
                source.execute(text('PRAGMA query_only = OFF'))
    monkeypatch.setattr(catalog_export_runtime, 'frozen_session', read_only)
    golden(client.post(ROOT+'/export', json={'ids': ['sku']}), engine, 'platform.catalog.exported')
