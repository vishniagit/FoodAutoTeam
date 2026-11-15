"""P4 HTTP contracts on local fixtures; network is forbidden by offline fixture."""
import base64
from datetime import date, datetime, timezone
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import pytest
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU
from apps.api.security import actor, PERMISSIONS
from apps.api.marketplace_work_models import MarketplaceOffer as Offer
from apps.api.marketplace_work_models import MarketplacePage as Page
from apps.api.calculation_models import ProductCostVersion
from test_platform_api_core import client, engine, populated, offline, user  # noqa: F401


@pytest.mark.parametrize('path', ['/v3/products/matching', '/v3/products?category=Еда&stock_level=low&direction=desc&attention=true'])
def test_empty_and_rights(client, path, monkeypatch):
    assert client.get(path).status_code == 200
    app.dependency_overrides[actor] = lambda: user('viewer')
    monkeypatch.setitem(PERMISSIONS, 'viewer', PERMISSIONS['viewer'] - {'catalog.read'})
    assert client.get(path).status_code == 403
    app.dependency_overrides.pop(actor)
    assert client.get(path).status_code == 401


def test_matching_tenant_alias_and_unlinked(client, populated, engine):
    with Session(engine) as db:
        db.get(Offer, 'offer-wb').article = '1206011106'
        db.add(Offer(id='unlinked', tenant_id='pa1', account_id='wb', external_sku='unknown', article='unknown'))
        db.add(Offer(id='private', tenant_id='other', account_id='wb', external_sku='private'))
        db.add(SKU(id='new', tenant_id='pa1', code='new', name='Без офферов', category='Еда', brand='', status='active', stock=0, price=0, cost=0))
        db.commit()
    response = client.get('/v3/products/matching')
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['unlinked'][0]['id'] == 'unlinked' and len(data['unlinked']) == 1
    assert data['aliases'][0]['code'] == 'sku' and data['aliases'][0]['article'] == '1206011106'
    assert data['missing'][0]['id'] == 'new' and len(data['missing'][0]['providers']) == 3
    assert 'secret' not in response.text and 'private' not in response.text


def test_filters_cursor_and_synthetic_exclusion(client, populated, engine, monkeypatch):
    from apps.api.services import workspace_v2
    original = workspace_v2.metrics
    def stocks(*args, **kw):
        rows = original(*args, **kw)
        for identity, row in rows.items():
            row.update(stock=0 if identity == 'empty' else 5, stock_complete=True)
            for channel in row['account_channels'].values():
                channel.update(stock=0, stock_fresh=True)
        return rows
    monkeypatch.setattr(workspace_v2, 'metrics', stocks)
    with Session(engine) as db:
        db.add(SKU(id='shared', tenant_id='pa1', code='legacy-expense', name='Общие расходы', category='Служебное', brand='', status='active', stock=0, price=0, cost=0))
        db.commit()
    assert client.get('/v3/products?category=Другое').json()['total'] == 0
    assert client.get('/v3/products?category=Еда').json()['total'] == 2
    assert client.get('/v3/products?stock_level=none').json()['items'][0]['id'] == 'empty'
    assert client.get('/v3/products?stock_level=low').json()['items'][0]['id'] == 'sku'
    assert client.get('/v3/products?stock_level=available').json()['total'] == 0
    first = client.get('/v3/products?direction=desc&limit=1').json()
    second = client.get('/v3/products', params={'direction': 'desc', 'limit': 1, 'cursor': first['next_cursor']}).json()
    assert first['items'][0]['id'] == 'sku' and second['items'][0]['id'] == 'empty'
    assert client.get('/v3/products', params={'direction': 'asc', 'cursor': first['next_cursor']}).status_code == 422
    assert client.get('/v3/products?attention=true').json()['total'] == 2
    assert client.get('/v3/products?stock_level=invalid').status_code == 422


def test_detail_text_90_days_cost_quality_and_redaction(client, populated, engine):
    with Session(engine) as db:
        page = db.query(Page).filter_by(tenant_id='pa1', job_id='catalog-job').one()
        db.add(Page(tenant_id='pa1', job_id='catalog-job', number=2, request_cursor={}, next_cursor={}, payload_hash='p4-attributes',
            payload=[{**page.payload[0], 'characteristics': [{'name': 'Вкусы', 'value': ['Ваниль', 'Шоколад']}]}]))
        db.add(ProductCostVersion(tenant_id='pa1', sku_id='sku', version=1, effective_on=date(2026, 10, 1),
            state='confirmed', unit='шт', unit_cost='20.123456', source_ref='Счёт', lines=[], snapshot={},
            request_key='p4', request_hash='hash', created_by='person'))
        db.commit()
    response = client.get('/v3/products/sku')
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data['daily']) == 270
    assert any(p['metrics']['units']['known_value'] is not None for p in data['daily'])
    assert all(p['metrics']['units']['value'] is None for p in data['daily'])  # only 70/90 days covered
    assert len(data['offers']) == 3 and data['weekly']
    assert data['content'][0]['description_text'] == 'Краткое описание'
    assert next(f['value'] for f in data['content'][0]['fields'] if f['label'] == 'Вкусы') == 'Ваниль, Шоколад'
    assert data['cost_history'][0]['unit_cost']['value'] == '20.123456'
    assert data['quality']['checks']
    for role in ('marketplace_manager', 'designer'):
        app.dependency_overrides[actor] = lambda: user(role)
        other = client.get('/v3/products/sku').json()
        assert other['cost_history'] == [] and other['offer_economics'] == []
        assert other['cost_reason'] == 'нет данных: нет права на финансы'
        assert '20.123456' not in str(other)


@pytest.mark.parametrize('role', ['head', 'marketplace_manager', 'designer'])
def test_export_xlsx_selected_redaction_and_formula_safety(client, populated, engine, role):
    with Session(engine) as db:
        db.get(SKU, 'sku').name = '=HYPERLINK("bad")'
        db.commit()
    app.dependency_overrides[actor] = lambda: user(role)
    response = client.post('/v3/products/export', json={'ids': ['sku']})
    assert response.status_code == 200, response.text
    with ZipFile(BytesIO(base64.b64decode(response.json()['content_base64']))) as archive:
        sheet = archive.read('xl/worksheets/sheet1.xml').decode()
        ET.fromstring(sheet)
        assert 'HYPERLINK' in sheet and '<f>' not in sheet
        assert ('Выручка' in sheet) == (role == 'head')
        assert 'Без продаж' not in sheet
    assert client.post('/v3/products/export', json={'ids': ['secret']}).status_code == 404
    assert client.post('/v3/products/export', json={'ids': []}).status_code == 422
    assert client.post('/v3/products/export', json={'ids': ['sku', 'sku']}).status_code == 422


def test_export_empty_and_permissions(client, monkeypatch):
    assert client.post('/v3/products/export', json={'ids': ['missing']}).status_code == 404
    app.dependency_overrides[actor] = lambda: user('viewer')
    monkeypatch.setitem(PERMISSIONS, 'viewer', PERMISSIONS['viewer'] - {'catalog.read'})
    assert client.post('/v3/products/export', json={'ids': ['missing']}).status_code == 403
    app.dependency_overrides.pop(actor)
    assert client.post('/v3/products/export', json={'ids': ['missing']}).status_code == 401


def test_registry_prefs_roundtrip(client):
    original = client.get('/v3/me').json()['prefs']
    value = {**original, 'products': {'layout': 'tiles', 'current': {'name': 'Мало', 'filters': {'stock_level': 'low', 'sort': 'stock', 'direction': 'desc'}, 'columns': ['stock']}, 'views': []}}
    assert client.put('/v3/me/prefs', json=value).status_code == 200
    stored = client.get('/v3/me').json()['prefs']['products']
    assert stored['layout'] == 'tiles' and stored['current']['filters']['stock_level'] == 'low'
    assert client.put('/v3/me/prefs', json={**value, 'products': {'layout': 'bad'}}).status_code == 422


def test_other_package_prefs_are_preserved(client):
    value = client.get('/v3/me').json()['prefs']
    value['future_section'] = {'view': 'table', 'period': '30d'}
    assert client.put('/v3/me/prefs', json=value).status_code == 200
    assert client.get('/v3/me').json()['prefs']['sales'] == value['sales']
