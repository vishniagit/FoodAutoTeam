"""Shop routes use public contracts and the same stock evidence as the warehouse."""
import codecs
import csv
import io
import logging
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from apps.api.catalog_matrix_models import SKUCodeAlias
from apps.api.main import app as internal
from apps.api.models import Audit, SKU, now
from apps.api.security import actor
from apps.api.services import calc_settings, onec_stock, shop, shop_feeds, site_api, site_credentials
from apps.api.shipment_models import ShipmentPlan
from apps.api.site_models import ApiClient, ShopProduct, SiteProduct
from apps.api.warehouse_stock_models import InventoryExpectedMovement, OnecStockSettings
from apps.api.workspace_models import BundleComponent, ProductLink, PurchaseOrder, Receipt
from test_site_api import ADMIN, BROWSER, HEAD, PUBLIC, auth_header, create, stand  # noqa: F401

SERVER = dict(name='Магазин', kind='server', scopes=['nomenclature', 'fulfillment', 'prices'])
FEED = {**SERVER, 'kind': 'feed', 'profile': None}
STOCK = f'{PUBLIC}/stock/fulfillment'
CATALOG = f'{PUBLIC}/nomenclature'
FEEDS = f'{PUBLIC}/feeds'
SHOP = f'{ADMIN}/shop'


@pytest.fixture
def stocked(stand):
    client, engine = stand
    at = now()
    day = at.astimezone(onec_stock.MSK).date()
    with Session(engine) as db:
        granola = db.get(SKU, 'site-sku')
        granola.ean, granola.brand = '0123456789012', 'Мой & бренд'
        saved = db.get(SiteProduct, ('site', 'site-sku'))
        saved.title, saved.description = 'Гранола & яблоко', 'Овёс & яблоко ]]> «вкус»'
        db.add_all([
            SKU(id='kit', tenant_id='site', code='Kit', name='Набор', category='Наборы',
                stock=999, price=250, cost=100, status='active'),
            SKU(id='part', tenant_id='site', code='Part', name='Компонент', category='Завтраки',
                stock=999, price=10, cost=5, status='active', is_component=True),
            SKU(id='paused', tenant_id='site', code='Paused', name='На паузе', category='Завтраки',
                stock=999, price=50, cost=20, status='paused', resume_on=day+timedelta(days=1)),
            SKU(id='unmapped', tenant_id='site', code='Unmapped', name='Без связи', category='Завтраки',
                stock=999, price=45, cost=15, status='active'),
            SKU(id='excluded', tenant_id='site', code='Excluded', name='Скрытый', category='Закрытая категория',
                stock=1, price=99, cost=23, status='active'),
            SKU(id='draft', tenant_id='site', code='Draft', name='Черновик', category='Закрытая категория',
                stock=1, price=99, cost=23, status='draft'),
            SKUCodeAlias(tenant_id='site', sku_id='site-sku', code='Old-01', replaced_at=at,
                         replaced_by='owner', source='fixture'),
            BundleComponent(tenant_id='site', bundle_id='kit', component_id='part', quantity=3),
            ProductLink(tenant_id='site', sku_id='site-sku', system='onec', account='main', external_id='1C-G',
                        status='confirmed', unit_factor=Decimal('2.5')),
            OnecStockSettings(tenant_id='site', excluded_warehouses=['Исключённый склад']),
        ])
        db.flush()
        db.add(ShopProduct(sku_id='excluded', tenant_id='site', excluded=True, updated_by='fixture'))
        db.flush()
        items = [dict(warehouse=warehouse, code=code, name=code, quantity=Decimal(quantity))
                 for warehouse, code, quantity in (
            ('Основной', '1C-G', 48), ('Исключённый склад', '1C-G', 400),
            ('Основной', 'Kit', 8), ('Основной', 'Part', 30), ('Основной', 'Paused', 42),
            ('Основной', 'PRIVATE-1C', 500),
        )]
        onec_stock.load(db, HEAD, items, day, source='integration', dry_run=False)
        snapshot = onec_stock.latest(db, 'site')
        shipment = dict(tenant_id='site', sku_id='site-sku', sku_version=1, version=1, channel='wb',
                        account_label='Аккаунт', origin_label='Основной', destination_label='WB',
                        planned_on=day, planned_units=40, accepted_units=0, accepted_final=False,
                        cancelled=False, source_ref='ref', source_note='', head_hash='evidence')
        db.add_all([
            ShipmentPlan(id='old', sent_units=25, created_at=snapshot.created_at-timedelta(days=1),
                         updated_at=snapshot.created_at-timedelta(days=1), **shipment),
            ShipmentPlan(id='sent', sent_units=30, created_at=snapshot.created_at,
                         updated_at=snapshot.created_at+timedelta(microseconds=1), **shipment),
            PurchaseOrder(id='order', tenant_id='site', sku_id='site-sku', supplier_id='PRIVATE-SUPPLIER',
                          quantity=40, unit_cost=Decimal(100), expected_on=day, status='received'),
        ])
        for identity in ('lot', 'pending-lot'):
            db.add(Receipt(id=identity, tenant_id='site', order_id='order', remaining=7, received=7, defective=0,
                           expires_on=day+timedelta(days=30), lot=identity, quarantined=True, note='PRIVATE-LOT'))
        db.add(InventoryExpectedMovement(tenant_id='site', sku_id='site-sku', kind='receipt',
                                         reference='pending-lot', quantity=7, snapshot_id=snapshot.id))
        db.commit()
    return client, engine


def read(client, path, key, **params):
    response = client.get(path, headers=auth_header(key), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_feed_credentials_client_address_scope_and_logging(stand, caplog):
    client, _ = stand
    caplog.set_level(logging.INFO, logger='uvicorn.access')
    key = create(client, {**FEED, 'allowed_ips': ['192.0.2.0/24', '2001:db8::1']})
    secret = key['key']
    assert secret.startswith('stf_')
    assert key['client']['rate_per_minute'] == 30
    assert client.get(FEEDS+'/catalog.yml', params={'key': secret}).json()['error']['code'] == 'ip_denied'
    async def access_log(scope, receive, send):
        async def log_start(message):
            if message['type'] == 'http.response.start':
                logging.getLogger('uvicorn.access').info('%s?%s', scope['path'], scope['query_string'].decode())
            await send(message)
        await client.app(scope, receive, log_start)

    app = ProxyHeadersMiddleware(access_log, trusted_hosts=['127.0.0.2'])
    through_proxy = type(client)(app, client=('127.0.0.2', 51000))
    for address in ('192.0.2.5', '2001:db8::1'):
        forwarded = {'X-Forwarded-For': address}
        response = through_proxy.get(FEEDS+'/catalog.yml', params={'key': secret}, headers=forwarded)
        assert response.status_code == 200, response.text
        denied = through_proxy.get(CATALOG, params={'key': secret}, headers=forwarded)
        assert denied.json()['error']['message'] == 'Этот ключ работает только для фидов'
    server = create(client, {**SERVER, 'allowed_ips': ['192.0.2.5']})['key']
    for address, status in (('192.0.2.5', 200), ('192.0.2.6', 403)):
        assert through_proxy.get(CATALOG, headers=auth_header(server, **{'X-Forwarded-For': address})).status_code == status
    assert client.get(CATALOG, headers=auth_header(server, **{'X-Forwarded-For': '192.0.2.5'})).status_code == 403
    for invalid in ({**FEED, 'scopes': ['catalog']}, {**SERVER, 'allowed_ips': ['192.0.2.5/99']},
                    {**BROWSER, 'allowed_ips': ['192.0.2.5']}, *({**BROWSER, 'scopes': [s]} for s in ('nomenclature', 'fulfillment'))):
        assert client.post(ADMIN+'/clients', json=invalid).status_code == 422
    limited = create(client, {**FEED, 'scopes': ['nomenclature'], 'rate_per_minute': 2})['key']
    assert client.get(FEEDS+'/catalog.csv', params={'key': limited}).status_code == 200
    assert client.get(FEEDS+'/stock.csv', params={'key': limited}).status_code == 403
    assert client.get(FEEDS+'/catalog.csv', params={'key': limited}).status_code == 429
    assert secret not in caplog.text and limited not in caplog.text and '?key=' not in caplog.text


def test_stock_matches_warehouse_and_deductions(stocked):
    client, engine = stocked
    key = create(client, SERVER)['key']
    with Session(engine) as db:
        calc_settings.update(db, HEAD, 0, {'shop.reserve_units': 8, 'shop.reserve_pct': '10'})
        on_hand = next(r['sku']['stock'] for r in onec_stock.overview(db, 'site')['products'] if r['code'] == '1C-G')
    result = read(client, STOCK, key, codes='Old-01,Kit,Paused,Unmapped', detail='warehouses')
    rows = {r['code']: r for r in result['data']}
    granola = rows['Granola-01']
    assert granola['on_hand'] == on_hand == 120
    assert granola['warehouses'] == [{'name': 'Основной', 'quantity': 120}]
    assert granola['quantity'] == 71
    assert {d['reason']: d['quantity'] for d in granola['deductions']} == {
        'shipped_after_snapshot': 30, 'quarantine': 7, 'reserve': 12,
    }
    assert rows['Paused']['quantity'] == 0 and rows['Paused']['deductions'][-1]['reason'] == 'not_active'
    assert rows['Unmapped']['quantity'] == 0 and rows['Unmapped']['on_hand'] == 0
    assert rows['Kit']['on_hand'] == 8 and rows['Kit']['assemblable'] == 7
    assert result['meta']['snapshot']['articles_unmatched'] == 1 and not result['meta']['snapshot']['stale']
    assert 'PRIVATE-1C' not in str(result)
    assert client.get(STOCK, headers=auth_header(key), params={'codes': ','.join(['a']*201)}).status_code == 400
    reply = client.put(SHOP+'/products', json={'items': [{'id': 'site-sku', 'version': 0}], 'reserve_units': 25, 'max_units': 50})
    assert reply.json() == {'count': 1}
    row = read(client, STOCK, key, codes='Granola-01')['data'][0]
    assert row['quantity'] == 50 and row['deductions'][-1]['quantity'] == 25 and 'warehouses' not in row
    assert read(client, CATALOG+'/Granola-01', key)['data']['fulfillment'] == row
    assert next(r['fulfillment'] for r in client.get(SHOP).json()['items'] if r['id'] == 'site-sku') == {**row, 'warehouses': None, 'assemblable': None}


def test_no_snapshot_expiry_and_privilege(stocked, monkeypatch):
    client, engine = stocked
    key = create(client, SERVER)['key']
    with Session(engine) as db, db.begin():
        snapshot = onec_stock.latest(db, 'site')
        snapshot.as_of -= timedelta(days=4)
        snapshot.created_at -= timedelta(days=4)
    old = read(client, STOCK, key, codes='Granola-01')['data'][0]
    assert old['stale'] and old['quantity'] == 0 and old['deductions'][-1]['reason'] == 'stale_snapshot'
    with Session(engine) as db:
        calc_settings.update(db, HEAD, 0, {'shop.zero_when_stale_hours': 0})
    assert read(client, STOCK, key, codes='Granola-01')['data'][0]['quantity'] > 0
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: {**HEAD, 'tenant_id': 'other'})
    foreign = create(client, SERVER)['key']
    assert read(client, STOCK, foreign)['data'] == []
    assert read(client, STOCK, foreign)['meta']['snapshot'] is None
    assert read(client, CATALOG+'/Granola-01', foreign)['data']['uid'] == 'other-sku'
    assert client.put(SHOP+'/products', json={'items': [{'id': 'site-sku', 'version': 0}], 'excluded': True}).status_code == 404
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: {**HEAD, 'roles': ['marketplace_manager']})
    assert client.get(SHOP).status_code == 200
    assert client.put(SHOP+'/products', json={'items': [{'id': 'site-sku', 'version': 0}], 'excluded': True}).status_code == 403
    restricted = create_as_other_browser(client, monkeypatch)
    assert client.get(CATALOG, headers=auth_header(restricted)).status_code == 403
    assert client.get(STOCK, headers=auth_header(restricted)).status_code == 403


def create_as_other_browser(client, monkeypatch):
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: HEAD)
    return create(client, {**BROWSER, 'scopes': ['catalog']})['key']


def test_nomenclature_existing_codes_caching_versions_and_delta(stocked):
    client, engine = stocked
    key = create(client, SERVER)['key']
    headers = auth_header(key)
    direct = read(client, CATALOG+'/0123456789012', key)['data']
    assert direct['uid'] == 'site-sku' and direct['price'] == 100 and direct['name'] == 'Гранола & яблоко'
    assert [p['price'] for p in direct['marketplace_prices']] == [200, 233.5]
    assert read(client, CATALOG+'/old-01', key)['data'] == direct
    assert read(client, CATALOG, key, q='Old-01')['data'] == [direct]
    assert read(client, CATALOG, key, status='paused')['data'][0]['resume_on']
    assert not read(client, CATALOG, key, q='Part')['data']
    assert read(client, CATALOG, key, q='Part', include_components=True)['data'][0]['code'] == 'Part'
    page = read(client, CATALOG, key, status='all', limit=1)
    assert page['meta']['next_cursor'] and read(client, CATALOG, key, status='all', limit=1, cursor=page['meta']['next_cursor'])['data'] != page['data']
    assert client.get(CATALOG+'?updated_since=wrong', headers=headers).status_code == 400
    assert read(client, CATALOG, key, updated_since=(now()+timedelta(days=1)).isoformat())['data'] == []
    record = client.get(CATALOG, headers=headers)
    tag = record.headers['etag']
    assert client.get(CATALOG, headers=auth_header(key, **{'If-None-Match': tag})).status_code == 304
    at = now()
    with Session(engine) as db:
        calc_settings.update(db, HEAD, 0, {'shop.price_source': 'ozon', 'shop.price_markup_pct': '10'})
    assert read(client, CATALOG, key, q='гранола', updated_since=at.isoformat())['data'][0]['price'] == 257
    assert client.get(CATALOG, headers=auth_header(key, **{'If-None-Match': tag})).status_code == 200
    with Session(engine) as db, db.begin():
        sku = db.get(SKU, 'site-sku')
        db.add(SKUCodeAlias(tenant_id='site', sku_id=sku.id, code=sku.code, replaced_at=now(), replaced_by='owner', source='fixture'))
        sku.code = 'Granola/New'
    assert read(client, CATALOG+'/Granola/New', key)['data']['uid'] == direct['uid']
    assert read(client, CATALOG+'/Granola-01', key)['data']['code'] == 'Granola/New'
    updates = {'items': [{'id': 'site-sku', 'version': 0}], 'excluded': True}
    assert client.put(SHOP+'/products', json=updates).status_code == 200
    assert client.put(SHOP+'/products', json=updates).status_code == 409
    assert client.get(CATALOG+'/Granola-01', headers=headers).status_code == 404
    with Session(engine) as db:
        event = db.scalar(select(Audit).where(Audit.action == 'site.shop_product_changed'))
        assert event.detail['before']['excluded'] is False and event.detail['after']['excluded'] is True


def test_freshness_transitions_bypass_cached_bodies_and_enter_deltas(stocked, monkeypatch):
    client, engine = stocked
    key = create(client, SERVER)['key']
    with Session(engine) as db:
        calc_settings.update(db, HEAD, 0, {'shop.zero_when_stale_hours': 1, 'site.cache_minutes': 60})
        snapshot = onec_stock.latest(db, 'site')
        at = shop.instant(snapshot.created_at) + timedelta(minutes=59)
        projection, _ = shop_feeds.generate(db, 'site', ['nomenclature', 'prices'], 'catalog.yml', {})
        assert projection.expiry() >= projection.at + timedelta(minutes=29)
    for module in (shop, site_api, site_credentials):
        monkeypatch.setattr(module, 'now', lambda: at)
    first = client.get(STOCK, headers=auth_header(key), params={'codes': 'Granola-01'})
    assert first.json()['data'][0]['quantity'] > 0
    watermark = at.isoformat()
    at += timedelta(minutes=2)
    conditional = auth_header(key, **{'If-None-Match': first.headers['etag']})
    second = client.get(STOCK, headers=conditional, params={'codes': 'Granola-01'})
    assert second.status_code == 200 and second.json()['data'][0]['quantity'] == 0
    assert read(client, STOCK, key, codes='Granola-01', updated_since=watermark)['data'][0]['quantity'] == 0


def test_feed_formats_headers_preview_and_field_allowlists(stocked):
    client, _ = stocked
    key = create(client, FEED)['key']
    server = create(client, SERVER)['key']
    request = client.get(FEEDS+'/catalog.yml', params={'key': key})
    assert request.status_code == 200 and request.headers['content-type'] == 'application/xml; charset=utf-8'
    assert request.headers['content-disposition'] == 'inline; filename=catalog.yml'
    root = ET.fromstring(request.content)
    assert root.tag == 'yml_catalog' and root.get('date')
    item = root.find(".//offer[@id='Granola-01']")
    assert item.attrib == {'id': 'Granola-01', 'available': 'true'}
    assert set(e.tag for e in item) == {'price', 'currencyId', 'categoryId', 'name', 'picture', 'vendor',
                                       'barcode', 'description', 'param', 'weight', 'count'}
    assert item.findtext('description') == 'Овёс & яблоко ]]> «вкус»' and b'<![CDATA[' in request.content
    assert item.findtext('price') == '100' and item.findtext('currencyId') == 'RUR'
    assert root.find(".//offer[@id='Paused']") is None and 'Закрытая категория' not in request.text
    all_feed = client.get(FEEDS+'/catalog.yml', params={'key': key, 'status': 'all'})
    assert ET.fromstring(all_feed.content).find(".//offer[@id='Paused']").attrib['available'] == 'false'
    docs = client.get(PUBLIC+'/openapi.json').json()
    for path in (CATALOG, CATALOG+'/{code}', STOCK, *(FEEDS+'/'+name for name in ('catalog.yml','catalog.csv','stock.csv'))):
        assert set(docs['paths'][path]) == {'get', 'head'}
        assert 'fields' in {parameter['name'] for parameter in docs['paths'][path]['get']['parameters']}
    assert 'fields' in docs['components']['schemas']['ShopMeta']['properties']
    assert {'FeedKeyQuery': []} in docs['paths'][FEEDS+'/catalog.yml']['get']['security']
    for filename in ('catalog.csv','stock.csv'):
        result = client.get(FEEDS+'/'+filename, params={'key': key})
        assert result.status_code == 200 and result.content.startswith(codecs.BOM_UTF8)
        assert result.headers['content-type'] == 'text/csv; charset=utf-8'
        parsed = list(csv.DictReader(io.StringIO(result.content.decode('utf-8-sig')), delimiter=';'))
        assert parsed[0]['Штрихкод'] == '0123456789012'
        excel = client.get(FEEDS+'/'+filename, params={'key': key, 'excel': True})
        excel_row = next(csv.DictReader(io.StringIO(excel.content.decode('utf-8-sig')), delimiter=';'))
        assert excel_row['Штрихкод'] == '="0123456789012"'
        assert not any(secret in result.text for secret in ('PRIVATE-', 'себестоимость', 'НДС', 'ТНВЭД'))
        head = client.head(FEEDS+'/'+filename, headers=auth_header(server))
        assert head.status_code == 200 and head.content == b'' and head.headers['etag'] == result.headers['etag']
        assert client.get(FEEDS+'/'+filename, params={'key': key}, headers={'If-None-Match': head.headers['etag']}).status_code == 304
    no_price = create(client, {**SERVER, 'scopes': ['nomenclature']})['key']
    data = read(client, CATALOG, no_price)['data']
    assert 'price' not in data[0] and 'fulfillment' not in data[0]
    yml = client.get(FEEDS+'/catalog.yml', headers=auth_header(no_price)).text
    assert '<price>' not in yml and '<count>' not in yml
    assert not any(s in str(data) + request.text for s in ('PRIVATE-', 'cost', 'ТНВЭД', 'НДС', 'buyer', 'supplier'))
    assert set(read(client, STOCK, server)['data'][0]) == {
        'code', 'uid', 'barcode', 'quantity', 'on_hand', 'deductions', 'as_of', 'received_at', 'stale',
    }
    assert set(read(client, CATALOG, server)['data'][0]) == set(data[0]) | {'price', 'marketplace_prices', 'fulfillment'}
    assert set(data[0]) == set('uid code previous_codes barcode name brand category site_categories tags status status_label description photos weight_g shelf_life composition nutrition facts is_bundle components links updated_at'.split())
    check = client.post(ADMIN+'/clients/check', json={'key': key, 'format': 'catalog.yml'}).json()
    assert check['count'] == 3 and len(check['rows']) == 3 and check['rows'][0]['code'] == 'Granola-01'


def test_shop_migration_roundtrip(tmp_path):
    from apps.api.database import migrate
    engine = create_engine(f'sqlite:///{tmp_path}/shop.sqlite')
    migrate(engine)
    config = Config(Path(__file__).resolve().parents[1] / 'alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.downgrade(config, 'sa1a1b2c3d4e')
        assert 'shop_products' not in inspect(connection).get_table_names()
        assert 'allowed_ips' not in {c['name'] for c in inspect(connection).get_columns('api_clients')}
        client = ApiClient.__table__
        connection.exec_driver_sql("INSERT INTO api_clients (id, tenant_id, created_at, updated_at, key_prefix, key_hash, name, kind, scopes, origins, rate_per_minute, created_by, version) VALUES ('old', 'old', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'old', 'old', 'old', 'server', '[\"catalog\"]', '[]', 120, 'old', 1)")
        command.upgrade(config, 'sh1a1b2c3d4e')
        assert 'shop_products' in inspect(connection).get_table_names()
        assert connection.scalar(select(client.c.allowed_ips)) == []
    engine.dispose()


PROFILE = {'groups': ['ids', 'basic', 'stock']}
PROFILE_PATH = f'{ADMIN}/clients/profile'
STOCK_FIELDS = {'uid', 'code', 'previous_codes', 'barcode', 'quantity', 'as_of', 'stale', 'updated_at'}
CATALOG_FIELDS = {'uid', 'code', 'previous_codes', 'barcode', 'name', 'brand', 'category', 'status',
                  'status_label', 'fulfillment', 'updated_at'}


def test_shop_profile_presets_scope_validation_and_preview(stocked, monkeypatch):
    from apps.api.services import shop_profiles

    client, _ = stocked
    options = client.get(PROFILE_PATH + '-options').json()
    presets = {entry['id']: entry['groups'] for entry in options['presets']}
    assert presets['sku_stock'] == PROFILE['groups']
    assert set(presets['catalog_stock']) == set(shop_profiles.GROUPS) - {'links', 'stock_detail'}
    assert set(presets['all']) == set(shop_profiles.GROUPS)
    assert 'prices' not in shop_profiles.preset('all', ['nomenclature', 'fulfillment'])
    assert 'Завтраки' in options['categories']
    selected = create(client, {**SERVER, 'purpose': 'shop'})
    assert selected['client']['profile']['groups'] == PROFILE['groups']
    assert selected['client']['profile_label'] == 'SKU и остатки'
    inferred = create(client, {**SERVER, 'kind': 'feed'})
    assert inferred['client']['purpose'] == 'shop' and inferred['client']['profile']['groups'] == PROFILE['groups']
    stock_only = create(client, {**SERVER, 'kind': 'feed', 'scopes': ['fulfillment']})
    assert stock_only['client']['profile']['groups'] == ['ids', 'stock']
    assert create(client)['client']['purpose'] == 'site'
    for groups in (['ids', 'other'], ['basic']):
        invalid = client.post(ADMIN + '/clients', json={**SERVER, 'profile': {'groups': groups}})
        assert invalid.status_code == 422
    denied = client.post(ADMIN + '/clients', json={
        **SERVER, 'scopes': ['nomenclature'], 'profile': {'groups': ['ids', 'prices']},
    })
    assert denied.status_code == 422
    assert denied.json()['detail'] == 'Для группы «Цены» выдайте ключу раздел «Цены»'
    assert client.post(ADMIN + '/clients', json={**BROWSER, 'profile': PROFILE}).status_code == 422

    payload = dict(profile=PROFILE, scopes=SERVER['scopes'])
    for format, path in (('nomenclature', CATALOG), ('fulfillment', STOCK)):
        preview = client.post(PROFILE_PATH + '-preview', json={**payload, 'format': format}).json()
        live = read(client, path, selected['key'], limit=5)
        assert preview == {'rows': live['data'], 'fields': live['meta']['fields'], 'count': len(live['data'])}
    for format in ('catalog.csv', 'stock.csv'):
        preview = client.post(PROFILE_PATH + '-preview', json={**payload, 'format': format}).json()
        live = client.get(f'{FEEDS}/{format}', headers=auth_header(selected['key']))
        assert preview['csv'] == live.content.decode('utf-8-sig')
        assert 'quantity' in preview['fields'] and 'price' not in preview['fields']
    empty = client.post(PROFILE_PATH + '-preview', json={**payload, 'profile': {**PROFILE, 'categories': ['Нет такой']}})
    assert empty.status_code == 200 and empty.json()['rows'] == [] and empty.json()['count'] == 0
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: {**HEAD, 'roles': ['designer']})
    assert client.get(PROFILE_PATH + '-options').status_code == 403
    assert client.post(PROFILE_PATH + '-preview', json=payload).status_code == 403


def test_profile_limits_fields_products_and_feeds(stocked):
    client, _ = stocked
    profile = {**PROFILE, 'max_units': 5, 'csv_delimiter': ',', 'csv_headers': 'machine'}
    key = create(client, {**SERVER, 'profile': profile})['key']
    catalog = read(client, CATALOG, key, status='all', include_components=True)
    assert [row['code'] for row in catalog['data']] == ['Granola-01', 'Kit', 'Unmapped']
    assert set(catalog['data'][0]) == CATALOG_FIELDS
    assert catalog['data'][0]['fulfillment'].keys() == {'quantity', 'as_of', 'stale'}
    assert catalog['data'][0]['fulfillment']['quantity'] == 5
    assert set(catalog['meta']['snapshot']) == {'as_of', 'stale'}
    assert client.get(CATALOG + '/Paused', headers=auth_header(key)).status_code == 404
    item = read(client, CATALOG + '/Old-01', key, fields='code,stock,prices,fulfillment.on_hand,unknown')
    assert item['data'] == {field: catalog['data'][0][field] for field in ('code', 'fulfillment', 'updated_at')}
    assert set(item['meta']['fields']) == {'code', 'updated_at', 'fulfillment.quantity', 'fulfillment.as_of', 'fulfillment.stale'}
    stock = read(client, STOCK, key, detail='warehouses', include_components=True, status='all')
    assert len(stock['data']) == 3 and set(stock['data'][0]) == STOCK_FIELDS
    assert stock['data'][0]['quantity'] == 5
    narrowed = read(client, STOCK, key, codes='Granola-01', fields='quantity,on_hand,price')
    assert set(narrowed['data'][0]) == {'quantity', 'updated_at'}
    assert set(narrowed['meta']['fields']) == {'quantity', 'updated_at'}
    assert 'snapshot' not in narrowed['meta']
    for file, columns in (('catalog.csv', CATALOG_FIELDS - {'fulfillment'} | {'quantity', 'as_of', 'stale', 'resume_on'}),
                          ('stock.csv', STOCK_FIELDS)):
        response = client.get(f'{FEEDS}/{file}', headers=auth_header(key), params={'excel': 'true'})
        parsed = list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig')), delimiter=','))
        assert set(parsed[0]) == columns
        assert parsed[0]['barcode'] == '="0123456789012"' and parsed[0]['quantity'] == '5'
        reduced = client.get(f'{FEEDS}/{file}', headers=auth_header(key), params={'fields': 'code,cost,prices'})
        assert next(csv.reader(io.StringIO(reduced.content.decode('utf-8-sig')))) == ['code', 'updated_at']
    yml = client.get(FEEDS + '/catalog.yml', headers=auth_header(key))
    offer = ET.fromstring(yml.content).find('.//offer')
    assert offer.findtext('count') == '5' and offer.find('price') is None and offer.find('description') is None
    no_stock = create(client, {**SERVER, 'profile': {'groups': ['ids', 'basic']}})['key']
    response = client.get(FEEDS + '/catalog.yml', headers=auth_header(no_stock), params={'fields': 'stock'})
    offer = ET.fromstring(response.content).find('.//offer')
    assert offer.find('count') is None and offer.find('price') is None
    assert offer.findtext('name') == 'Granola-01' and offer.findtext('categoryId')
    paused = create(client, {**SERVER, 'profile': {'groups': ['ids'], 'statuses': ['paused']}})['key']
    response = client.get(FEEDS + '/catalog.yml', headers=auth_header(paused))
    offer = ET.fromstring(response.content).find(".//offer[@id='Paused']")
    assert offer.attrib['available'] == 'false' and offer.find('count') is None
    selection = {**PROFILE, 'statuses': ['paused', 'active', 'archived'], 'include_components': True,
                 'categories': ['Завтраки']}
    filtered = create(client, {**SERVER, 'profile': selection})['key']
    all_rows = read(client, CATALOG, filtered)['data']
    assert {row['code'] for row in all_rows} == {'Archive', 'Granola-01', 'Part', 'Paused', 'Unmapped'}
    assert read(client, CATALOG + '/Paused', filtered)['data']['fulfillment']['quantity'] == 0
    assert {row['code'] for row in read(client, STOCK, filtered, include_components=False)['data']} == {
        'Archive', 'Granola-01', 'Paused', 'Unmapped',
    }
    assert not any('PRIVATE-' in page.text for page in (response, yml))


def test_profile_edit_keeps_key_and_invalidates_cache(stocked):
    client, engine = stocked
    account = create(client, {**SERVER, 'purpose': 'shop', 'profile': PROFILE})
    identity, key = account['client']['id'], account['key']
    url = ADMIN + '/clients/' + identity
    before = client.get(CATALOG, headers=auth_header(key))
    etag = before.headers['etag']
    assert client.get(CATALOG, headers=auth_header(key, **{'If-None-Match': etag})).status_code == 304
    profile = {'groups': ['ids', 'basic', 'content', 'food', 'bundles', 'prices', 'stock']}
    change = {**SERVER, 'version': 1, 'profile': profile}
    edit = client.put(url, json=change)
    assert edit.status_code == 200 and edit.json()['version'] == 2
    assert edit.json()['profile_label'] == 'Каталог и остатки'
    assert edit.json()['purpose'] == 'shop'
    failure = client.put(url, json=change)
    assert failure.status_code == 409 and 'Обновите страницу' in failure.json()['detail']
    after = client.get(CATALOG, headers=auth_header(key, **{'If-None-Match': etag}))
    assert after.status_code == 200 and after.headers['etag'] != etag
    assert after.json()['data'][0]['price'] == 100 and 'photos' in after.json()['data'][0]
    with Session(engine) as db:
        audit = db.scalar(select(Audit).where(Audit.action == 'site.client_changed'))
        assert audit.detail['profile_before']['groups'] == PROFILE['groups']
        assert audit.detail['profile']['groups'] == profile['groups']
        assert key not in str(audit.detail)
    legacy = create(client, SERVER)
    assert legacy['client']['profile'] is None
    original = read(client, STOCK, legacy['key'])
    assert 'received_at' in original['data'][0] and 'updated_at' not in original['data'][0]
    assert 'fields' not in original['meta'] and original['meta']['snapshot']['articles_unmatched'] == 1


def test_profile_can_override_expired_stock(stocked):
    client, engine = stocked
    with Session(engine) as db:
        snapshot = onec_stock.latest(db, 'site')
        snapshot.as_of -= timedelta(days=7)
        db.commit()
    for flag, expected in ((None, 0), (True, 0), (False, 58)):
        key = create(client, {**SERVER, 'profile': {**PROFILE, 'zero_when_stale': flag}})['key']
        result = read(client, STOCK, key, codes='Granola-01')
        assert result['data'][0]['quantity'] == expected


@pytest.mark.parametrize('kind', ('server', 'feed'))
def test_shop_handover_uses_same_fields_and_no_credentials(stocked, monkeypatch, kind):
    import json
    import re

    client, _ = stocked
    name = 'Учебный <script>alert(1)</script>'
    entry = create(client, {**SERVER, 'kind': kind, 'purpose': 'shop', 'name': name,
                            'allowed_ips': ['192.0.2.0/24'], 'profile': PROFILE})
    key, row = entry['key'], entry['client']
    url = f'{ADMIN}/clients/{row["id"]}/handover'
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: {**HEAD, 'roles': ['marketplace_manager']})
    md = client.get(url, params={'format': 'md'})
    html = client.get(url, params={'format': 'html'})
    for response, format in ((md, 'md'), (html, 'html')):
        assert response.status_code == 200, response.text
        assert response.headers['content-disposition'].endswith(f'.{format}"')
        assert 'no-store' in response.headers['cache-control']
        assert 'ВАШ_КЛЮЧ' in response.text and '192.0.2.0/24' in response.text
        assert key not in response.text and row['key_prefix'] not in response.text
        assert site_credentials.hash_key(key) not in response.text
        assert 'Granola-01' not in response.text and 'PRIVATE-' not in response.text
        assert '401' in response.text and '429' in response.text
        assert '<script>' not in response.text
    assert 'style' in html.text and 'script-src' not in html.text and 'text/html' in html.headers['content-type']
    if kind == 'server':
        assert 'X-Api-Key' in md.text and 'next_cursor' in md.text and 'ETag' in md.text
        entries = re.findall(r'```json\n(.*?)\n```', md.text, re.S)
        for example, route in zip(entries, (CATALOG, STOCK), strict=True):
            demo = json.loads(example)
            preview = client.post(PROFILE_PATH + '-preview', json={
                'profile': PROFILE, 'scopes': row['scopes'], 'format': 'fulfillment' if route == STOCK else 'nomenclature',
            }).json()
            assert len(demo['data']) == 2 and demo['meta']['fields'] == preview['fields']
            assert set(demo['data'][0]) == set(preview['rows'][0])
    else:
        for name in ('catalog.csv', 'catalog.yml', 'stock.csv'):
            assert f'/feeds/{name}?key=ВАШ_КЛЮЧ' in md.text
        for name, csv_sample in zip(('catalog.csv', 'stock.csv'), re.findall(r'```csv\n(.*?)\n```', md.text, re.S), strict=True):
            demo = list(csv.reader(io.StringIO(csv_sample), delimiter=';'))
            preview = client.post(PROFILE_PATH + '-preview', json={
                'profile': PROFILE, 'scopes': row['scopes'], 'format': name,
            }).json()
            assert demo[0] == next(csv.reader(io.StringIO(preview['csv']), delimiter=';'))
            assert len(demo) == 3
    assert client.get(ADMIN + '/clients/missing/handover').status_code == 404
    for user in ({**HEAD, 'roles': ['designer']}, {**HEAD, 'tenant_id': 'other'}):
        monkeypatch.setitem(internal.dependency_overrides, actor, lambda: user)
        assert client.get(url).status_code == (404 if user['tenant_id'] == 'other' else 403)


def test_shop2_migration_roundtrip(tmp_path):
    from apps.api.database import migrate

    engine = create_engine(f'sqlite:///{tmp_path}/shop2.sqlite')
    migrate(engine)
    config = Config(Path(__file__).resolve().parents[1] / 'alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.downgrade(config, 'sh1a1b2c3d4e')
        assert {'purpose', 'profile'}.isdisjoint(column['name'] for column in inspect(connection).get_columns('api_clients'))
        for kind in ('browser', 'server', 'feed'):
            connection.exec_driver_sql(
                "INSERT INTO api_clients (id, tenant_id, created_at, updated_at, key_prefix, key_hash, name, kind, scopes, "
                "origins, rate_per_minute, created_by, version) VALUES (?, 'old', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, "
                "?, ?, 'old', ?, '[\"catalog\"]', '[]', 120, 'old', 1)", (kind, kind, kind, kind))
        command.upgrade(config, 'sh2a1b2c3d4e')
        table = ApiClient.__table__
        assert connection.execute(select(table.c.kind, table.c.purpose, table.c.profile)
                                  .order_by(table.c.kind)).all() == [
            ('browser', 'site', None), ('feed', 'shop', None), ('server', 'server', None),
        ]
    engine.dispose()


def test_recent_upload_of_old_stock_is_marked_stale_at_moscow_boundary(stocked, monkeypatch):
    from datetime import datetime, timezone

    client, engine = stocked
    key = create(client, SERVER)['key']
    # 00:30 Moscow on the 29th: the stock date ended 72.5 hours ago.
    instant = datetime(2026, 11, 28, 21, 30, tzinfo=timezone.utc)
    with Session(engine) as db, db.begin():
        snapshot = onec_stock.latest(db, 'site')
        snapshot.as_of = instant.astimezone(onec_stock.MSK).date() - timedelta(days=4)
        snapshot.created_at = instant - timedelta(minutes=15)
    monkeypatch.setattr(shop, 'now', lambda: instant)
    result = read(client, STOCK, key, codes='Granola-01')
    row = result['data'][0]
    assert row['quantity'] == 0 and row['deductions'][-1]['reason'] == 'stale_snapshot'
    assert row['stale'] and result['meta']['snapshot']['stale']
