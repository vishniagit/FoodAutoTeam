"""Offline regression coverage for the owner's catalog matrix."""
import base64
from datetime import date
from io import BytesIO
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from openpyxl import Workbook
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from apps.api.calculation_models import ProductCostVersion
from apps.api.catalog_matrix_models import SKUCodeAlias
from apps.api.database import migrate
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer
from apps.api.models import Audit, SKU
from apps.api.security import actor
from apps.api.services import catalog_codes, catalog_matrix as matrix, fulfillment, onec_stock, unit_sync
from apps.api.services.catalog_matrix_workbook import MAIN
from apps.api.unit_sync_models import UnitArticleLink
from apps.api.warehouse_stock_models import FulfillmentDecision
from apps.api.workspace_models import BundleComponent, ProductLink
from test_platform_api_core import client, engine, offline, user  # noqa: F401

URL = '/v3/products/matrix'
CODES = '/v3/products/catalog/items'
ACTOR = user()
TENANT = ACTOR['tenant_id']


def workbook(rows=(), recipes=(), *, top=0):
    book = Workbook()
    main = book.active
    main.title = '26.11.2026'
    for _ in range(top):
        main.append(['Справочная строка'])
    main.append([('  Артикул\n продавца на WB  ' if k == 'wb_article' else v) for k, v in MAIN.items()])
    for row in rows:
        main.append([row.get(k) for k in MAIN])
    sheet = book.create_sheet('Состав на сегодня')
    sheet.append([MAIN['code'], 'компонент 1, имя', 'компонент 1, КОД', 'компонент 2, имя',
                  'компонент 2, КОД', 'WB артикул', 'OZON артикул'])
    for recipe in recipes:
        sheet.append(recipe)
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def sku(db, identity, code, name='Тестовый товар', **kwargs):
    row = SKU(tenant_id=TENANT, id=identity, code=code, name=name,
        **{'category': 'Еда', 'stock': 0, 'price': 25, 'cost': 12, 'status': 'active', **kwargs})
    db.add(row)
    return row


def offer(db, identity, provider, external, sku_id=None, **kwargs):
    if not db.get(Account, provider):
        db.add(Account(id=provider, tenant_id=TENANT, provider=provider, account_key='fixture',
                       label=provider, secret_ref='fixture'))
    db.add(Offer(id=identity, tenant_id=TENANT, account_id=provider, external_sku=external,
                 sku_id=sku_id, unit_factor=1, packaging='product', **kwargs))


def preview(client, body):
    response = client.post(URL + '/preview', json={'xlsx_base64': base64.b64encode(body).decode()})
    assert response.status_code == 200, response.text
    return response.json()


def selected(result, *kinds):
    return [item['id'] for item in result['items'] if item['can_apply'] and item['kind'] in kinds]


def application(result, ids, key='test-mx-idempotency'):
    return dict(sha256=result['sha256'], selections=ids, idempotency_key=key)


def test_parse_cells_sheet_headers_and_validation():
    parsed = matrix.parse(workbook([
        dict(code=3100200301.0, wb_sku='7.34247142e8', ozon_article=' --- нет МП --- ',
             name='Товар x2 шт', kind='Комплектация', ean=4601234567893.0),
        dict(code=3100200302.0, wb_sku=734247142.0, ean=4601234567893, name='Другой товар'),
    ], [[3100200301, 'Единица', 'PIECE', 'Единица', 'PIECE', 'wb', 'ozon']], top=2))
    row = parsed['rows'][0]
    assert (row['row'], row['code'], row['wb_sku'], row['ozon_article'], row['ean']) == (
        4, '3100200301', '734247142', '', '4601234567893')
    assert parsed['recipes']['3100200301']['components'] == {'PIECE': 2}
    assert {error['field'] for error in parsed['errors']} == {'ean', 'wb_sku'}


def test_preview_and_apply_atomic_replay_and_stale(client, engine):
    with Session(engine) as db:
        sku(db, 'set', 'OLD-SET', 'Набор')
        sku(db, 'piece', 'OLD-PIECE', 'Компонент', is_component=True)
        offer(db, 'card-wb', 'wb', '55', 'set')
        offer(db, 'card-ozon', 'ozon', '88')
        db.commit()
    source = workbook([
        dict(code='NEW-SET', name='Новый набор х2 шт', kind='Комплектация', wb_sku=55, ozon_sku=88, ff_code='PB-1'),
        dict(code='NEW-PIECE', name='Новый компонент', kind='Единица'),
    ], [['NEW-SET', 'Компонент', 'NEW-PIECE', 'Компонент', 'NEW-PIECE']])
    first = preview(client, source)
    assert {item['kind'] for item in first['items']} >= {
        'code_differs', 'data_differs', 'card_link', 'missing_sku', 'composition_differs', 'ff_code', 'not_in_matrix',
    }
    assert {x['kind'] for x in first['items'] if x['default_selected']} == {'code_differs', 'card_link'}
    broken = application(first, selected(first, 'code_differs', 'card_link', 'composition_differs'))
    assert client.post(URL + '/apply', json=broken).status_code == 422
    with Session(engine) as db:
        assert db.get(SKU, 'set').code == 'OLD-SET'
        assert db.get(Offer, 'card-ozon').sku_id is None
        assert db.scalar(select(SKUCodeAlias)) is None
        assert db.scalar(select(Audit)) is None
    payload = application(first, selected(first, 'code_differs', 'card_link', 'composition_differs', 'missing_sku', 'data_differs'))
    applied = client.post(URL + '/apply', json=payload)
    assert applied.status_code == 200, applied.text
    assert client.post(URL + '/apply', json=payload).json() == applied.json()
    assert client.post(URL + '/apply', json=broken).status_code == 409
    assert client.post(URL + '/apply', json={**payload, 'idempotency_key': 'another-stale-request'}).status_code == 409
    following = preview(client, source)
    assert not any(item['can_apply'] for item in following['items'])
    with Session(engine) as db:
        assert db.get(SKU, 'set').name == 'Новый набор х2 шт'
        assert db.get(Offer, 'card-ozon').sku_id == 'set'
        created = catalog_codes.resolve(db, TENANT, 'NEW-PIECE')
        assert created.is_component
        assert db.scalar(select(BundleComponent).where(BundleComponent.bundle_id == 'set')).component_id == created.id
        event = db.get(Audit, applied.json()['journal_id'])
        assert event.detail['sha256'] == first['sha256']
        assert {item['row'] for item in event.detail['items']} == {2, 3}
    exported = client.get(URL + '/export')
    assert exported.status_code == 200
    assert all(item['kind'] == 'ok' for item in preview(client, exported.content)['items'])


def test_code_change_retains_identity_dependencies_and_reserves_alias(client, engine):
    with Session(engine) as db:
        sku(db, 'set', 'MX-OLD')
        sku(db, 'piece', 'PIECE', is_component=True)
        sku(db, 'other', 'OTHER')
        offer(db, 'wb-card', 'wb', '55', 'set')
        db.add(BundleComponent(tenant_id=TENANT, bundle_id='set', component_id='piece', quantity=2))
        db.add(ProductLink(tenant_id=TENANT, sku_id='set', system='onec', account='x', external_id='FF-ID',
                           status='confirmed', confirmed_by='fixture', unit_factor=2))
        db.add(FulfillmentDecision(tenant_id=TENANT, kind='kit', code='MX-OLD', name='Набор', status='confirmed_human',
                                   source='fixture', confidence='high', proposal={'sku_id': 'set'}))
        db.add(UnitArticleLink(tenant_id=TENANT, internal_key='existing', name='Строка ЮНИТ', sku_id='set', evidence={}))
        db.add(ProductCostVersion(tenant_id=TENANT, sku_id='set', version=1, effective_on=date(2026, 11, 26),
            state='approved', unit='шт', unit_cost=12, source_ref='fixture', lines=[], snapshot={},
            request_key='fixture', request_hash='fixture', created_by='fixture'))
        db.commit()
    response = client.post(CODES + '/set/code', json={'version': 1, 'code': 'mx-new', 'reason': 'Сверка с файлом'})
    assert response.status_code == 200, response.text
    assert response.json()['version'] == 2
    assert {'price', 'cost'}.isdisjoint(response.json())
    conflict = client.post(CODES + '/other/code', json={'version': 1, 'code': 'MX-OLD', 'reason': 'Сверка'})
    assert conflict.status_code == 409 and 'MX-NEW' in conflict.text
    create = client.post(URL + '/items', json={'code': 'MX-OLD', 'name': 'Новый товар'})
    assert create.status_code == 409
    assert client.get('/v3/products/catalog/choices?q=MX-OLD').json()['items'][0]['id'] == 'set'
    assert any(item['id'] == 'set' for item in client.get('/v3/search?q=MX-OLD').json()['items'])
    history = client.get(CODES + '/set/codes').json()
    assert history['aliases'][0]['code'] == 'MX-OLD'
    assert history['items'][0]['summary'] == 'MX-OLD → MX-NEW'
    with Session(engine) as db:
        current = db.get(SKU, 'set')
        assert (current.status, current.price, current.cost) == ('active', 25, 12)
        for model, attr in [(Offer, 'sku_id'), (BundleComponent, 'bundle_id'), (ProductCostVersion, 'sku_id')]:
            assert getattr(db.scalar(select(model)), attr) == 'set'
        assert onec_stock.catalog(db, TENANT)['MX-OLD'].id == 'set'
        balances = onec_stock.normalized([{'code': 'mx-old', 'warehouse': 'ФФ', 'quantity': 3}])
        assert onec_stock.totals_by_sku(db, TENANT, balances)[2] == {'set': 3}
        linked_balances = onec_stock.normalized([{'code': 'ff-id', 'warehouse': 'ФФ', 'quantity': 3}])
        assert onec_stock.totals_by_sku(db, TENANT, linked_balances)[2] == {'set': 6}
        unit_sync.propose(db, SimpleNamespace(tenant_id=TENANT, id='file'), {'rows': [
            {'catalog_code': 'MX-OLD', 'onec_code': '', 'article': 'Новая строка', 'name': 'Новая строка'},
        ]}, ACTOR)
        assert db.scalar(select(UnitArticleLink).where(UnitArticleLink.internal_key != 'existing')).sku_id == 'set'
        ff = {'version': 1, 'components': [{'ff_code': 'OTHER-FF', 'sku': 'mx-old', 'name': 'Связь',
                                         'action': 'link', 'confidence': 'high'}],
              'kits': [], 'confidence_legend': {'high': 'Точное совпадение'}, 'prepared_by': 'fixture', 'source': 'fixture'}
        assert fulfillment.apply_file(db, TENANT, ff, apply=True)['articles'] == 1
        assert db.scalar(select(ProductLink).where(ProductLink.external_id == 'OTHER-FF')).sku_id == 'set'
        db.commit()
    assert client.post(CODES + '/set/codes/release', json={'code': 'MX-OLD', 'reason': 'Файлы обновлены'}).status_code == 204
    with Session(engine) as db:
        assert catalog_codes.backfill_from_audit(db, TENANT) == []
        assert catalog_codes.resolve(db, TENANT, 'MX-OLD') is None


def test_exchange_and_archive_move_preserve_distinct_ids(client, engine):
    with Session(engine) as db:
        sku(db, 'one', 'ONE', 'Товар один')
        sku(db, 'two', 'TWO', 'Товар два')
        sku(db, 'archived', 'DUPLICATE', 'Архивный дубль', status='archived')
        sku(db, 'main', 'ACTIVE', 'Активный товар')
        offer(db, 'wb-card', 'wb', '42', 'main')
        db.commit()
    document = preview(client, workbook([
        dict(sku_id='one', code='TWO', name='Товар один'), dict(sku_id='two', code='ONE', name='Товар два'),
        dict(code='DUPLICATE', wb_sku='42', name='Активный товар'),
    ]))
    ids = selected(document, 'code_differs')
    assert len(ids) == 4
    assert client.post(URL + '/apply', json=application(document, ids[:1])).status_code == 409
    ok = client.post(URL + '/apply', json=application(document, ids))
    assert ok.status_code == 200, ok.text
    with Session(engine) as db:
        assert {row.id: row.code for row in db.scalars(select(SKU))} == {
            'one': 'TWO', 'two': 'ONE', 'archived': 'DUPLICATE-DUP', 'main': 'DUPLICATE'}
        assert catalog_codes.resolve(db, TENANT, 'ACTIVE').id == 'main'
        assert catalog_codes.backfill_from_audit(db, TENANT) == []


def test_decisions_errors_warnings_and_fulfillment_guard(client, engine):
    with Session(engine) as db:
        sku(db, 'set', 'SET', 'Набор х3 шт')
        sku(db, 'piece', 'PIECE', 'Компонент', is_component=True)
        sku(db, 'seller', 'WRONG', 'Другой товар')
        offer(db, 'ym-conflict', 'ym', '55', 'seller', article='WRONG', name='Набор х3 шт')
        offer(db, 'ozon-excluded', 'ozon', '56', 'set')
        db.add(FulfillmentDecision(tenant_id=TENANT, kind='kit', code='SET', name='Набор',
            confidence='high', status='confirmed_human', source='fixture', proposal={'sku_id': 'set'}))
        db.commit()
    file = workbook([
        dict(code='SET', name='Набор х3 шт', kind='Комплектация'),
        dict(code='PIECE', name='Компонент', kind='Единица'),
        dict(code='WRONG', name='Другой товар'),
        dict(code='NO-RECIPE', name='Неизвестный набор', kind='Комплектация'),
        dict(code='UNKNOWN-PIECE', name='Набор с ошибкой', kind='Комплектация'),
    ], [['SET', 'Компонент', 'PIECE'], ['UNKNOWN-PIECE', 'Не найдено', 'MISSING']])
    result = preview(client, file)
    assert {i['kind'] for i in result['items']} >= {'warning', 'matrix_error', 'needs_decision', 'not_in_matrix', 'ok'}
    blocked = next(i for i in result['items'] if i['kind'] == 'composition_differs')
    assert not blocked['can_apply'] and blocked['href'] == '/supply?tab=fulfillment'
    ym = next(i for i in result['items'] if i['kind'] == 'needs_decision' and i['provider'] == 'ym')
    assert ym['decision_actions'] == ['keep', 'link', 'unlink'] and not ym['default_selected']
    decision = client.post(URL + '/decision', json=dict(sha256=result['sha256'], issue_id=ym['id'],
        action='link', sku_id='set', sku_version=1, reason='Проверено в исходнике'))
    assert decision.status_code == 200, decision.text
    assert not any(i['kind'] == 'needs_decision' and i['provider'] == 'ym' for i in preview(client, file)['items'])
    excluded = next(i for i in result['items'] if i['kind'] == 'not_in_matrix' and i['provider'] == 'ozon')
    assert client.post(URL + '/decision', json=dict(sha256=result['sha256'], issue_id=excluded['id'],
        action='unlink', reason='Карточка не используется')).status_code == 200
    assert not any(i['offer_id'] == 'ozon-excluded' for i in preview(client, file)['items'])
    assert client.put(URL + '/items/set/bundle', json={'version': 1, 'components': []}).status_code == 409


def test_roles_and_input_failures(client, engine):
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    assert client.get(URL).json() == {'items': [], 'offset': 0, 'total': 0, 'has_more': False}
    assert client.get(URL + '/export').status_code == 200
    assert preview(client, workbook())['items'] == []
    for method, path in [('POST', '/apply'), ('POST', '/decision'), ('POST', '/items'),
                         ('PATCH', '/items/missing/data'), ('PUT', '/items/missing/bundle')]:
        assert client.request(method, URL + path, json={}).status_code == 403
    assert client.get(CODES + '/missing/codes').status_code == 404
    assert client.post(CODES + '/missing/code', json={}).status_code == 403
    assert client.post(CODES + '/missing/codes/release', json={}).status_code == 403
    for raw in (b'', b'not an xlsx', workbook([dict(code='=CONCAT("MX","1")', name='Товар')])):
        r = client.post(URL + '/preview', json={'xlsx_base64': base64.b64encode(raw).decode() or 'AAAA'})
        assert r.status_code == 422 and r.json()['detail']


def test_create_edit_bundle_registry_and_backfill(client, engine):
    parent = client.post(URL + '/items', json={'code': 'PARENT', 'name': 'Родительский товар'}).json()
    child = client.post(URL + '/items', json={'code': 'CHILD', 'name': 'Компонент', 'is_component': True}).json()
    path = f'{URL}/items/{parent["id"]}'
    data = client.patch(path + '/data', json={'version': parent['version'], 'name': 'Набор товара', 'ean': '4601234567893'})
    assert data.status_code == 200, data.text
    assert client.put(path + '/bundle', json={'version': data.json()['version'],
        'components': [{'component_id': child['id'], 'quantity': 2}]}).status_code == 200
    page = client.get(URL, params={'only_issues': False, 'kind': 'bundle', 'q': parent['id']}).json()
    assert page['items'][0]['components'][0]['id'] == child['id']
    assert 'cost' not in page['items'][0]
    with Session(engine) as db:
        for index in range(8):
            db.add(Audit(tenant_id=TENANT, actor='fixture', action='catalog.updated',
                         detail={'id': parent['id'], 'changes': {'code': {'before': f'BEFORE-{index}', 'after': 'PARENT'}}}))
        db.commit()
        assert len(catalog_codes.backfill_from_audit(db, TENANT)) == 8
        db.rollback()
        assert db.scalar(select(SKUCodeAlias)) is None
        assert len(catalog_codes.backfill_from_audit(db, TENANT)) == 8
        db.commit()
        assert catalog_codes.backfill_from_audit(db, TENANT) == []


def test_migration_roundtrip(tmp_path):
    db_engine = create_engine('sqlite:///' + str(tmp_path / 'mx.sqlite'))
    migrate(db_engine)
    expected = {'sku_code_aliases', 'catalog_matrix_previews', 'catalog_matrix_batches'}
    with db_engine.connect() as connection:
        cfg = Config('alembic.ini')
        cfg.attributes['connection'] = connection
        assert expected <= set(inspect(connection).get_table_names())
        connection.commit()
        command.downgrade(cfg, 'ms7a1b2c3d4e')
        connection.commit()
        assert expected.isdisjoint(inspect(connection).get_table_names())
        connection.commit()
        command.upgrade(cfg, 'mx1a1b2c3d4e')
        connection.commit()
        assert expected <= set(inspect(connection).get_table_names())
        connection.commit()
        command.upgrade(cfg, 'head')
        connection.commit()
        command.check(cfg)
    db_engine.dispose()
