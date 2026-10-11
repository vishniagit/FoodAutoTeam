import base64
from decimal import Decimal
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api.domains import catalog_export, sku_matrix
from apps.api.models import Base, SKU
from apps.api.security import actor
from apps.api.services.catalog_export import MIME, workbook as export_workbook
from apps.api.services.sku_matrix import SML, workbook


@pytest.fixture
def export_api():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SKU(id='one', tenant_id='tenant', code='001-ABC', name='=HYPERLINK("https://example.invalid")',
            category='Еда', brand='+Кириллица & бренд', ean='0000000000000', stock=0,
            price=Decimal('1234567890.01'), cost=Decimal('19.99'), version=3))
        db.add(SKU(id='other', tenant_id='other-tenant', code='PRIVATE', name='Чужой товар',
            category='Еда', stock=0, price=Decimal('777.77'), cost=Decimal('666.66')))
        db.commit()
    app = FastAPI(); app.state.engine = engine; app.include_router(catalog_export.router); app.include_router(sku_matrix.router)
    user = {'id': 'person', 'tenant_id': 'tenant', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: user
    with TestClient(app) as client:
        yield client, engine, user
    engine.dispose()


def body(identity='one', version=3):
    return {'items': [{'sku_id': identity, 'version': version}]}


def decoded(response):
    assert response.status_code == 200, response.text
    parsed = workbook(base64.b64encode(response.content).decode(), 'Каталог')
    return {'headers': list(parsed['headers'].values()), 'rows': [{'cells': {parsed['headers'][column]: value
        for column, value in cells.items()}} for _, cells, _ in parsed['records']]}


def test_literal_unicode_ean_decimal_and_preview_roundtrip_without_writes(export_api):
    client, engine, _ = export_api
    result = client.post('/catalog-export/xlsx', json=body())
    assert result.headers['content-type'] == MIME and result.headers['cache-control'] == 'no-store'
    assert result.headers['x-slim-team-export-rows'] == '1'
    report = decoded(result)
    assert report['rows'][0]['cells']['Артикул'] == '001-ABC'
    assert report['rows'][0]['cells']['EAN'] == '0000000000000'
    assert report['rows'][0]['cells']['Цена'] == '1234567890.01'
    assert report['rows'][0]['cells']['Себестоимость'] == '19.99'
    assert report['rows'][0]['cells']['Название'].startswith('=HYPERLINK')
    with ZipFile(BytesIO(result.content)) as archive:
        root = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
        assert not root.findall(f'.//{{{SML}}}f')
        assert all(cell.get('t') == 'inlineStr' for cell in root.findall(f'.//{{{SML}}}c'))
        assert '_rels/.rels' in archive.namelist() and '[Content_Types].xml' in archive.namelist()
    preview = client.post('/sku-matrix/preview', json={'xlsx_base64': base64.b64encode(result.content).decode(),
        'sheet_name': 'Каталог', 'mapping': {'code': 'Артикул', 'name': 'Название', 'category': 'Категория',
            'brand': 'Бренд', 'ean': 'EAN', 'price': 'Цена', 'cost': 'Себестоимость', 'stock': 'Остаток'}, 'links': []})
    assert preview.status_code == 200, preview.text
    assert preview.json()['rows'][0]['candidates'][0]['sku_id'] == 'one'
    with Session(engine) as db:
        sku = db.scalar(select(SKU).where(SKU.id == 'one'))
        assert sku.version == 3 and sku.stock == 0 and sku.cost == Decimal('19.99')
    assert client.post('/catalog-export/xlsx', json=body()).content == result.content


def test_readonly_role_has_no_cost_column_or_hidden_cost_value(export_api):
    client, _, user = export_api; user['roles'] = ['viewer']
    result = client.post('/catalog-export/xlsx', json=body())
    report = decoded(result)
    assert 'Себестоимость' not in report['headers'] and '19.99' not in str(report['rows'])
    assert report['rows'][0]['cells']['Цена'] == '1234567890.01'


@pytest.mark.parametrize('role', ['finance', 'product_manager'])
def test_existing_finance_or_catalog_write_grant_permits_cost(export_api, role):
    client, _, user = export_api; user['roles'] = [role]
    assert decoded(client.post('/catalog-export/xlsx', json=body()))['rows'][0]['cells']['Себестоимость'] == '19.99'


def test_tenant_and_catalog_permissions_enforced(export_api):
    client, _, user = export_api
    assert client.post('/catalog-export/xlsx', json=body('other', 1)).status_code == 404
    assert client.post('/catalog-export/xlsx', json={'items': [*body()['items'], *body('other', 1)['items']]}).status_code == 404
    user['roles'] = []
    assert client.post('/catalog-export/xlsx', json=body()).status_code == 403


@pytest.mark.parametrize('payload', [{'items': []}, {'items': body()['items']*2}, body(version=True),
    {'items': [{'sku_id': 'one', 'version': 3, 'cost': True}]}, {'items': [{'sku_id': str(i), 'version': 1} for i in range(501)]}])
def test_request_bounds_and_extra_fields_rejected(export_api, payload):
    assert export_api[0].post('/catalog-export/xlsx', json=payload).status_code == 422


def test_stale_catalog_version_never_exports_new_financial_values(export_api):
    client, engine, _ = export_api
    with Session(engine) as db:
        row = db.get(SKU, 'one'); row.version = 4; row.cost = Decimal('999.99'); db.commit()
    result = client.post('/catalog-export/xlsx', json=body())
    assert result.status_code == 409 and '999.99' not in result.text


def test_invalid_xml_text_fails_clearly_without_partial_download(export_api):
    client, engine, _ = export_api
    with Session(engine) as db:
        db.get(SKU, 'one').name = 'Bad\x00name'; db.commit()
    result = client.post('/catalog-export/xlsx', json=body())
    assert result.status_code == 422 and not result.content.startswith(b'PK')


def test_500_repetitive_long_rows_survive_import_zip_guards():
    from types import SimpleNamespace
    products = [SimpleNamespace(id=str(i), code=f'ZERO-{i:04}', name='Я'*200, category='Категория',
        brand='B'*120, ean=None, stock=0, status='draft', version=1, price=Decimal('0.01')) for i in range(500)]
    exported = export_workbook(products)
    parsed = workbook(base64.b64encode(exported).decode(), 'Каталог')
    assert len(parsed['records']) == 500 and parsed['records'][-1][1][2] == 'ZERO-0499'
