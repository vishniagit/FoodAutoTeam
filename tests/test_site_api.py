import json
import socket
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from apps.api.finance_source_models import FinancialLinkedSource
from apps.api.main import app as internal
from apps.api.marketplace_work_models import MarketplaceFact, MarketplaceJob, MarketplaceOffer, MarketplaceStream
from apps.api.models import Audit, Base, SKU, now
from apps.api.platform_main import create_app
from apps.api.security import actor
from apps.api.services import calc_settings, site_credentials, stream_health
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.site_models import ApiClient, ApiClientUsage
from sa_site_fixture import seed_site

ADMIN = '/api/v3/settings/site'
PUBLIC = '/public/v1'
ORIGIN = 'https://shop.example.ru'
BROWSER = dict(name='Витрина', kind='browser', scopes=['catalog', 'prices', 'availability', 'reviews'], origins=[ORIGIN])
SERVER = dict(name='Сервер', kind='server', scopes=[*BROWSER['scopes'], 'stock'])
HEAD = {'id': 'owner', 'tenant_id': 'site', 'roles': ['head'], 'demo': False}


@pytest.fixture
def stand(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('SA tests must not use network')
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    engine = create_engine(f'sqlite:///{tmp_path}/sa.sqlite', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        seed_site(db)
        seed_site(db, 'other', publish=False)
    platform = create_app(tmp_path)
    platform.state.engine = engine
    monkeypatch.setattr(internal.state, 'engine', engine, raising=False)
    monkeypatch.setattr(internal.state, 'request_limiter', RequestLimiter(config_from_env({})), raising=False)
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: HEAD)
    site_credentials.CACHE.invalidate('site')
    site_credentials.CACHE.invalidate('other')
    yield TestClient(platform), engine
    engine.dispose()


def create(client, data=BROWSER):
    response = client.post(f'{ADMIN}/clients', json=data)
    assert response.status_code == 201, response.text
    return response.json()


def auth_header(key, **kwargs):
    return {'X-Api-Key': key, **kwargs}


def same_keys(value, expected):
    assert set(value) == set(expected)


def test_credentials_cors_revocation_and_logs(stand, caplog):
    client, engine = stand
    route = f'{PUBLIC}/products'
    missing = client.get(route)
    assert missing.status_code == 401
    assert client.get(route, headers=auth_header('stp_' + 'X' * 40)).json() == missing.json()
    assert client.get(route + '?limit=not-a-number').status_code == 401
    invalid = client.post(f'{ADMIN}/clients', json={**BROWSER, 'scopes': ['stock']})
    assert invalid.status_code == 422
    expired = create(client, {**BROWSER, 'expires_at': (now() - timedelta(days=1)).isoformat()})
    assert client.get(route, params={'key': expired['key']}).json() == missing.json()
    server = create(client, SERVER)
    assert client.get(route, params={'key': server['key']}).status_code == 401
    assert 'Секретный ключ передан в адресе' in caplog.text
    no_cors = client.get(route, headers=auth_header(server['key'], Origin=ORIGIN))
    assert no_cors.status_code == 200 and 'Access-Control-Allow-Origin' not in no_cors.headers
    assert no_cors.headers['cache-control'] == 'private, no-store'
    data = create(client)
    key, row = data['key'], data['client']
    assert site_credentials.KEY.fullmatch(key) and row['key_prefix'] == key[:12]
    actual = client.get(route, params={'key': key}, headers={'Origin': ORIGIN})
    assert actual.status_code == 200, actual.text
    assert actual.headers['Access-Control-Allow-Origin'] == ORIGIN
    assert 'Access-Control-Allow-Credentials' not in actual.headers
    preflight = client.options(route, headers={'Origin': ORIGIN, 'Access-Control-Request-Method': 'GET',
                                               'Access-Control-Request-Headers': 'x-api-key'})
    assert preflight.status_code == 204 and preflight.headers['Access-Control-Max-Age'] == '600'
    for origin in ('https://www.shop.example.ru', 'https://shop.example.ru.other.example', 'http://shop.example.ru'):
        assert client.get(route, params={'key': key}, headers={'Origin': origin}).status_code == 403
    assert client.get(route, params={'key': key}, headers=auth_header(key)).status_code == 401
    assert key not in client.get(f'{ADMIN}/clients').text
    assert client.put(f'{ADMIN}/clients/{row["id"]}', json={**BROWSER, 'name': 'Витрина', 'version': 1}).status_code == 200
    assert client.post(f'{ADMIN}/clients/{row["id"]}/revoke', json={'version': 1}).status_code == 409
    assert client.post(f'{ADMIN}/clients/{row["id"]}/revoke', json={'version': 2}).status_code == 200
    assert client.get(route, params={'key': key}).json() == missing.json()
    assert client.options(route, headers={'Origin': ORIGIN, 'Access-Control-Request-Method': 'GET'}).status_code == 403
    assert client.app.state.public_site.usage.pending
    with Session(engine) as db:
        assert db.scalar(select(ApiClientUsage)) is None
        audit = json.dumps([entry.detail for entry in db.scalars(select(Audit))])
        assert key not in audit and server['key'] not in audit
    client.app.state.public_site.usage.flush(engine, final=True)
    assert client.get(f'{ADMIN}/clients').json()[0]['requests'] > 0
    assert key not in caplog.text and server['key'] not in caplog.text and '?key=' not in caplog.text


def test_browser_origins_default_empty_and_legacy_mask_is_inert(stand):
    client, engine = stand
    route = f'{PUBLIC}/products'
    data = {field: value for field, value in BROWSER.items() if field != 'origins'}
    legacy_host = '\u0074ilda.ws'
    mask = f'https://*.{legacy_host}'
    assert client.get(ADMIN).json()['origins'] == []
    new = create(client, data)
    assert new['client']['origins'] == []
    assert client.get(route, headers=auth_header(new['key'], Origin=ORIGIN)).status_code == 403
    assert client.post(f'{ADMIN}/clients', json={**data, 'origins': [mask]}).status_code == 422

    with Session(engine) as db, db.begin():
        db.get(ApiClient, new['client']['id']).origins = [mask, ORIGIN]
    for origin in (mask, f'https://preview.{legacy_host}'):
        denied = client.get(route, headers=auth_header(new['key'], Origin=origin))
        assert denied.status_code == 403 and denied.json()['error']['code'] == 'origin_denied'
        assert 'Access-Control-Allow-Origin' not in denied.headers
        assert client.options(route, headers={'Origin': origin, 'Access-Control-Request-Method': 'GET'}).status_code == 403
    assert client.get(route, headers=auth_header(new['key'], Origin=ORIGIN)).headers['Access-Control-Allow-Origin'] == ORIGIN
    edited = client.put(f'{ADMIN}/clients/{new["client"]["id"]}', json={**data, 'name': 'Магазин', 'version': 1})
    assert edited.status_code == 200 and edited.json()['origins'] == [mask, ORIGIN]


def test_public_contract_and_all_data_sources(stand):
    client, _ = stand
    headers = auth_header(create(client, SERVER)['key'])
    data = {}
    for route in ('products', 'products/granola', 'categories', 'reviews', 'meta'):
        result = client.get(f'{PUBLIC}/{route}', headers=headers)
        assert result.status_code == 200, result.text
        payload = result.json()
        same_keys(payload, 'data meta'.split())
        same_keys(payload['meta'], 'updated_at count next_cursor'.split())
        data[route] = payload['data']
    assert len(data['products']) == 1
    product = data['products'][0]
    assert product == data['products/granola']
    assert client.get(f'{PUBLIC}/products/Granola-01', headers=headers).json()['data'] == product
    same_keys(product, 'slug code title subtitle description categories tags photos weight_g shelf_life composition nutrition facts links prices availability stock'.split())
    for category in product['categories']:
        same_keys(category, ['slug', 'name'])
    for photo in product['photos']:
        same_keys(photo, ['url', 'width', 'height'])
    for fact in product['facts']:
        same_keys(fact, ['name', 'value'])
    for link in product['links'] + data['meta']['links']:
        same_keys(link, ['provider', 'name', 'url'])
    for price in product['prices']:
        same_keys(price, 'provider price old_price discount_pct updated_at note'.split())
    for entry in product['availability']:
        same_keys(entry, ['provider', 'level'])
    for entry in product['stock']:
        same_keys(entry, ['provider', 'quantity'])
    for category in data['categories']:
        same_keys(category, ['slug', 'name', 'count'])
    same_keys(data['meta'], ['brand', 'product_count', 'links', 'updated_at'])
    same_keys(product['nutrition'], ['kcal', 'protein_g', 'fat_g', 'carbs_g'])
    assert product['title'] == 'Гранола тестовая' and product['description'] == 'Мягкий вкус\nХрустящие хлопья'
    assert product['photos'][0]['width'] == 516
    assert product['composition'] == 'Овёс, яблоко'
    assert product['nutrition'] == {'kcal': 360, 'protein_g': 8, 'fat_g': 5.5, 'carbs_g': None}
    assert {link['provider']: link['url'] for link in product['links']}['ym'] == 'https://market.yandex.ru/card/granola/43321'
    assert [price['price'] for price in product['prices']] == [200, 233.5]
    assert product['availability'] == [{'provider': 'wb', 'level': 'none'}, {'provider': 'ozon', 'level': 'low'}, {'provider': 'ym', 'level': 'available'}]
    assert [x['quantity'] for x in product['stock']] == [0, 5, 25]
    assert len(data['categories']) == 6
    assert len(data['reviews']) == 1
    review = data['reviews'][0]
    same_keys(review, ['provider', 'rating', 'date', 'text', 'pros', 'cons', 'product'])
    same_keys(review['product'], ['slug', 'title'])
    assert review['text'] == 'Очень вкусно'
    assert data['meta']['product_count'] == 1
    assert not any(word in json.dumps(data, ensure_ascii=False) for word in ('ЧастноеИмя', 'ТНВЭД', 'Ставка НДС', 'site-sku'))
    assert client.get(f'{PUBLIC}/products/Archive', headers=headers).status_code == 404
    assert client.get(f'{PUBLIC}/products?provider=ym&category=breakfast&q=гранола', headers=headers).json()['meta']['count'] == 1
    assert client.get(f'{PUBLIC}/products?cursor=bad', headers=headers).status_code == 400
    assert client.get(f'{PUBLIC}/products?limit=101', headers=headers).status_code == 422
    assert client.post(f'{PUBLIC}/products', headers=headers).status_code == 405
    assert client.request('GET', f'{PUBLIC}/products', headers=headers, content='x').status_code == 400
    assert client.get(f'{PUBLIC}/unknown', headers=headers).status_code == 404
    docs = client.get(f'{PUBLIC}/openapi.json').json()
    assert set(docs['paths']) >= {f'{PUBLIC}/{path}' for path in ('products', 'products/{slug}', 'categories', 'reviews', 'meta', 'openapi.json')}
    for route in ('products', 'products/granola', 'meta', 'categories', 'reviews', 'openapi.json'):
        response = client.head(f'{PUBLIC}/{route}', headers=headers)
        assert response.status_code == 200 and response.content == b''


def test_public_scopes_cache_rate_and_tenant(stand, monkeypatch):
    client, engine = stand
    path = f'{PUBLIC}/products'
    browser = auth_header(create(client)['key'], Origin=ORIGIN)
    first = client.get(path, headers=browser)
    assert first.headers['cache-control'] == 'public, max-age=60'
    assert 'stock' not in first.json()['data'][0]
    assert client.get(path, headers={**browser, 'If-None-Match': first.headers['etag']}).status_code == 304
    limited = auth_header(create(client, {**BROWSER, 'scopes': ['catalog'], 'rate_per_minute': 1})['key'])
    assert 'prices' not in client.get(path, headers=limited).json()['data'][0]
    result = client.get(path, headers=limited)
    assert result.status_code == 429 and result.headers['retry-after'] == '60'
    other = {**HEAD, 'tenant_id': 'other'}
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: other)
    key = auth_header(create(client)['key'])
    assert client.get(path, headers=key).json()['data'] == []
    assert client.get(f'{PUBLIC}/products/granola', headers=key).status_code == 404
    assert client.post(f'{ADMIN}/clients/check', json={'key': browser['X-Api-Key']}).json()['error']
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: HEAD)
    update_page = client.put(f'{ADMIN}/products/site-sku', json={'version': 1, 'published': True, 'title': 'Новое имя'})
    assert update_page.status_code == 200, update_page.text
    changed = client.get(path, headers={**browser, 'If-None-Match': first.headers['etag']})
    assert changed.status_code == 200 and changed.json()['data'][0]['title'] == 'Новое имя'
    with Session(engine) as db, db.begin():
        db.execute(update(SKU).where(SKU.id == 'site-sku').values(status='archived'))
    assert client.get(path, headers=browser).json()['data'] == []
    read_only = auth_header(create(client, {**BROWSER, 'scopes': ['reviews']})['key'])
    assert client.get(path, headers=read_only).status_code == 403
    assert client.get(f'{PUBLIC}/reviews', headers=limited).status_code == 429
    assert client.get(f'{PUBLIC}/reviews', headers=auth_header(create(client, {**BROWSER, 'scopes': ['catalog']})['key'])).status_code == 403


def test_settings_edit_preview_reviews_tags_and_permissions(stand, monkeypatch):
    client, _ = stand
    headers = auth_header(create(client)['key'])
    assert client.post(f'{ADMIN}/clients/check', json={'key': headers['X-Api-Key'], 'origin': ORIGIN}).json()['count'] == 1
    assert len(client.get(f'{ADMIN}/products').json()['items']) == 2
    preview = client.get(f'{ADMIN}/products/site-sku').json()
    assert preview['description_source'] == 'Карточка Wildberries'
    assert client.put(f'{ADMIN}/products/site-sku', json={'version': 1, 'description': '<p>HTML</p>'}).status_code == 422
    category = client.post(f'{ADMIN}/categories', json=dict(name='Новинки', slug='new', sort=0, hidden=False, version=0)).json()
    assert client.put(f'{ADMIN}/categories/{category["id"]}', json=dict(name='Новые', slug='new', sort=1, hidden=False, version=1)).status_code == 200
    assert client.put(f'{ADMIN}/profile', json={'version': 0, 'brand': 'Тест', 'links': {}, 'facts': ['ТНВЭД']}).status_code == 422
    assert client.put(f'{ADMIN}/profile', json={'version': 0, 'brand': 'Тест', 'links': {}, 'facts': ['Вкус']}).status_code == 200
    review = client.get(f'{ADMIN}/reviews').json()[0]
    path = f'{ADMIN}/reviews/{review["id"]}'
    assert client.put(path, json={'hidden': True, 'version': 0}).status_code == 200
    assert client.get(f'{PUBLIC}/reviews', headers=headers).json()['data'] == []
    assert client.put(path, json={'hidden': False, 'version': 1}).status_code == 200
    assert client.get(f'{PUBLIC}/reviews', headers=headers).json()['data']
    tags = '/api/v3/settings/product-tags'
    tag_data = dict(name='Новинка', slug='new', sort=0, hidden=False, on_site=True, color='success', version=0)
    tag = client.post(tags, json=tag_data).json()
    assignment = '/api/v3/product-tags/assignments'
    update_tags = {'items': [{'id': 'site-sku', 'version': 1}], 'tag_ids': [tag['id']]}
    assert client.put(assignment, json=update_tags).status_code == 200
    assert client.get(assignment, params={'ids': 'site-sku'}).json()[0]['tags'][0]['name'] == 'Новинка'
    public = client.get(f'{PUBLIC}/products?tag=new', headers=headers).json()['data'][0]
    assert public['tags'] == [{'slug': 'new', 'name': 'Новинка'}]
    assert client.put(f'{tags}/{tag["id"]}', json={**tag_data, 'hidden': True, 'version': 1}).status_code == 200
    assert client.get(f'{PUBLIC}/products?tag=new', headers=headers).json()['data'] == []
    assert client.put(assignment, json=update_tags).status_code == 409
    batch = f'{ADMIN}/products/batch'
    assert client.post(batch, json={'items': [{'id': 'site-sku', 'version': 1}], 'action': 'hide'}).status_code == 200
    assert client.get(f'{PUBLIC}/products', headers=headers).json()['data'] == []
    assert client.post(batch, json={'items': [{'id': 'site-sku', 'version': 2}], 'action': 'publish'}).status_code == 200
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: {**HEAD, 'roles': ['marketplace_manager']})
    assert client.get(ADMIN).status_code == 200
    assert client.get(tags).status_code == 200
    assert client.post(f'{ADMIN}/clients', json=BROWSER).status_code == 403
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: {**HEAD, 'roles': ['designer']})
    assert client.get(ADMIN).status_code == 403


def test_freshness_parameters_and_disabled_stream(stand, monkeypatch):
    client, engine = stand
    monkeypatch.setattr(stream_health.work, 'stream_configured', lambda *_: True)
    monkeypatch.setattr(stream_health.work, 'account_key', lambda _: 'fixture')
    from apps.api.services import onec_stock
    at = now()
    monkeypatch.setattr(onec_stock, 'overview', lambda *_: {
        'snapshot': {'as_of': at.date(), 'loaded_at': at - timedelta(hours=37)}})
    assert client.get('/api/v3/settings/integrations').json()['sources'][0]['state'] == 'stale'
    with Session(engine) as db, db.begin():
        db.add(FinancialLinkedSource(tenant_id='site', document_id='fixture-sheet', url='https://example.org/fixture',
            name='Синтетическая таблица', owner_subject='owner', owner_roles=['head'], configuration={'private': False},
            enabled=True, last_success_at=at - timedelta(hours=50), next_run_at=at + timedelta(hours=1)))
        for provider, enabled in [('wb', True), ('ozon', False)]:
            db.add(MarketplaceStream(id=provider, tenant_id='site', account_id=f'site-{provider}',
                kind='stocks' if enabled else 'ads', enabled=enabled, interval_minutes=60,
                next_run_at=at + timedelta(hours=1), last_success_at=at - timedelta(hours=4)))
            if not enabled:
                db.add(MarketplaceJob(tenant_id='site', account_id='site-ozon', stream_id='ozon', kind='ads',
                    since=at.date(), until=at.date(), status='retry', next_attempt_at=at + timedelta(hours=1)))
    assert client.get('/api/v3/settings/integrations').json()['sources'][1]['state'] == 'stale'
    with Session(engine) as db:
        calc_settings.update(db, HEAD, 0, {'sync.onec_stale_hours': 48, 'sync.sheets_stale_hours': 60}, scoped_changes=[
            {'scope': 'wb', 'key': 'sync.stale_hours', 'value': 5}])
        streams = stream_health.integration_rows(db, 'site')
        states = {r['provider']: r for r in streams}
        assert not states['wb']['stale'] and states['ozon']['next_attempt_at'] is None
    assert [row['state'] for row in client.get('/api/v3/settings/integrations').json()['sources']] == ['ok', 'ok']


def test_sa_alembic_roundtrip(tmp_path):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from apps.api.database import migrate
    from sqlalchemy import inspect
    engine = create_engine(f'sqlite:///{tmp_path}/roundtrip.sqlite')
    cfg = Config(Path(__file__).resolve().parents[1] / 'alembic.ini')
    migrate(engine)
    with engine.begin() as connection:
        cfg.attributes['connection'] = connection
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata) == []
        command.downgrade(cfg, 'st1a1b2c3d4e')
        assert 'site_products' not in inspect(connection).get_table_names()
        command.upgrade(cfg, 'head')
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata) == []
    engine.dispose()


def test_initial_categories_are_editable_in_each_company(stand, monkeypatch):
    client, _ = stand
    body = {'name': 'Завтраки компании', 'slug': 'breakfast', 'sort': 0, 'hidden': False, 'version': 0}
    route = f'{ADMIN}/categories/breakfast'
    assert client.put(route, json=body).status_code == 200
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: {**HEAD, 'tenant_id': 'other'})
    assert client.put(route, json={**body, 'name': 'Утреннее меню'}).status_code == 200
    monkeypatch.setitem(internal.dependency_overrides, actor, lambda: HEAD)
    categories = client.get(ADMIN).json()['categories']
    assert next(category for category in categories if category['id'] == 'breakfast')['name'] == body['name']


def test_site_flags_short_links_and_ip_limit(stand, monkeypatch):
    client, engine = stand
    monkeypatch.setenv('PUBLIC_SHORT_BASE_URL', 'https://platform.example')
    headers = auth_header(create(client)['key'])
    first = client.get(f'{PUBLIC}/products/granola', headers=headers)
    with Session(engine) as db:
        calc_settings.update(db, HEAD, 0, {'site.show_prices': False, 'site.show_availability': False,
                                          'site.show_rating': True, 'site.track_clicks': True})
    page = client.get(f'{PUBLIC}/products/granola', headers={**headers, 'If-None-Match': first.headers['etag']})
    assert page.status_code == 200
    product = page.json()['data']
    assert 'prices' not in product and 'availability' not in product
    same_keys(product['rating'], ['provider', 'value', 'count', 'note'])
    assert product['rating']['count'] == 5
    assert all(link['url'].startswith('https://platform.example/go/') for link in product['links'][:2])
    assert product['links'][2]['url'].startswith('https://market.yandex.ru/card/')
    for link in product['links'][:2]:
        path = link['url'].removeprefix('https://platform.example')
        assert client.get(path, follow_redirects=False).status_code == 302
    client.app.state.public_site.ip.limit = 1
    assert client.get(f'{PUBLIC}/meta', headers=headers).status_code == 429


def test_main_card_is_ranked_by_orders_and_stock_sums_the_latest_day(stand):
    client, engine = stand
    day = now().date()
    with Session(engine) as db, db.begin():
        db.add(MarketplaceOffer(id='alt-wb', tenant_id='site', account_id='site-wb', external_sku='789012', sku_id='site-sku'))
        common = dict(tenant_id='site', account_id='site-wb', external_sku='789012', day=day, job_id='fixture', payload_hash='fixture')
        db.add_all([
            MarketplaceFact(**common, source_id='order-alt', kind='orders', category='ordered', quantity=1, raw={}),
            MarketplaceFact(**common, source_id='price-alt', kind='prices', category='price', amount=10,
                            raw={'sizes': [{'discountedPrice': 10, 'price': 15}]}),
            MarketplaceFact(**common, source_id='stock-alt', kind='stocks', category='quantity', quantity=3, raw={}),
        ])
    headers = auth_header(create(client, SERVER)['key'])
    url = f'{PUBLIC}/products/granola'
    automatic = client.get(url, headers=headers).json()['data']
    assert automatic['links'][0]['url'].endswith('/789012/detail.aspx')
    assert automatic['prices'][0]['price'] == 10
    assert automatic['stock'][0]['quantity'] == 3
    saved = client.put(f'{ADMIN}/products/site-sku', json={
        'version': 1, 'published': True, 'slug': 'granola', 'main_cards': {'wb': 'site-wb-offer'},
    })
    assert saved.status_code == 200
    explicit = client.get(url, headers=headers).json()['data']
    assert explicit['links'][0]['url'].endswith('/123456/detail.aspx')
    assert explicit['prices'][0]['price'] == 200
    assert explicit['stock'][0]['quantity'] == 3


def test_market_price_and_review_shapes(stand):
    client, engine = stand
    at = now()
    with Session(engine) as db, db.begin():
        db.execute(update(MarketplaceFact).where(MarketplaceFact.id == 'site-ym-price').values(updated_at=at))
        for provider, external, raw in (
            ('ozon', '876543', {'text': 'Хорошая упаковка', 'createdDate': (at - timedelta(minutes=1)).isoformat()}),
            ('ym', 'm-01', {'description': {'comment': 'Удобный завтрак', 'pros': 'Вкус'},
                            'createdAt': at.isoformat(), 'statistics': {'rating': 5}}),
        ):
            db.add(MarketplaceFact(tenant_id='site', account_id=f'site-{provider}', external_sku=external,
                source_id='review', day=at.date(), kind='reviews', category='rated', quantity=5,
                raw=raw, payload_hash='fixture', job_id='fixture'))
    headers = auth_header(create(client)['key'])
    prices = client.get(f'{PUBLIC}/products/granola', headers=headers).json()['data']['prices']
    market = next(price for price in prices if price['provider'] == 'ym')
    assert market['price'] == 220 and market['old_price'] == 250 and market['discount_pct'] == 12
    reviews = client.get(f'{PUBLIC}/reviews?product=Granola-01', headers=headers).json()['data']
    assert [(row['provider'], row['text']) for row in reviews[:2]] == [
        ('ym', 'Удобный завтрак'), ('ozon', 'Хорошая упаковка')]
