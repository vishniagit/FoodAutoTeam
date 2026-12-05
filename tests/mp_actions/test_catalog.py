import json
from datetime import timedelta
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.models import Audit, now
from apps.api.mp_action_models import MPCategory, MPAttribute, MPAttributeValue, MPActionLane
from apps.api.services import mp_catalog
from apps.api.services.pagination import utc


def category(db, provider='ozon'):
    row = MPCategory(tenant_id='demo', provider=provider, external_id='10', name='Чай',
                     data={'description_category_id': 10, 'type_id': 11, 'refresh_requested': True})
    db.add(row)
    db.commit()
    return row


def test_local_cache_has_explicit_no_data_and_tenant_isolation(engine):
    with Session(engine) as db:
        assert mp_catalog.required_attributes('ozon', '10', db=db, tenant='demo')['reason']
        row = category(db)
        mp_catalog.store_attributes(db, 'demo', 'ozon', row, {'result': [{'id': 100, 'name': 'Состав', 'is_required': True}]})
        db.commit()
        assert mp_catalog.required_attributes('ozon', '10', db=db, tenant='other')['reason']
        assert not mp_catalog.validate_card('ozon', '10', {}, db=db, tenant='demo')['valid']
        assert mp_catalog.validate_card('ozon', '10', {'attributes': [{'id': 100, 'values': [{'value': 'Чай'}]}]}, db=db, tenant='demo')['valid']


@pytest.mark.parametrize('provider', ['wb', 'ozon', 'ym'])
def test_required_attributes_parse_native_shape(engine, provider):
    with Session(engine) as db:
        row = category(db, provider)
        item = {'charcID': 100, 'name': 'Состав', 'required': True} if provider == 'wb' else {'id': 100, 'name': 'Состав', 'required': True}
        data = {'data': [item]} if provider == 'wb' else {'result': [item]} if provider == 'ozon' else {'result': {'parameters': [item]}}
        mp_catalog.store_attributes(db, 'demo', provider, row, data)
        db.commit()
        assert mp_catalog.required_attributes(provider, '10', db=db, tenant='demo')['items'][0]['id'] == '100'


def test_scheduler_disabled_constructs_no_transport(engine, monkeypatch):
    monkeypatch.setattr(mp_catalog, 'fetch', lambda *a, **k: pytest.fail('catalog should be disabled'))
    assert mp_catalog.tick(engine) == {'status': 'disabled', 'external_requests': 0}


def test_daily_scheduler_lazy_values_and_pacing(engine, monkeypatch):
    monkeypatch.setenv('MP_CATALOG_SYNC_ENABLED', 'true')
    calls = []
    def handle(request):
        calls.append(request.url.path)
        if request.url.path == '/content/v2/object/all': return httpx.Response(200, json={'data': [{'subjectID': 10, 'parentID': 1, 'subjectName': 'Чай'}]})
        if request.url.path == '/v1/description-category/tree': return httpx.Response(200, json={'result': [{'description_category_id': 10, 'category_name': 'Напитки', 'children': [{'type_id': 11, 'type_name': 'Чай', 'children': []}]}]})
        if request.url.path == '/v2/categories/tree': return httpx.Response(200, json={'result': {'id': 10, 'name': 'Чай', 'children': []}})
        if request.url.path == '/v1/description-category/attribute': return httpx.Response(200, json={'result': [{'id': 100, 'name': 'Состав', 'is_required': True, 'dictionary_id': 20}]})
        if request.url.path == '/v1/description-category/attribute/values': return httpx.Response(200, json={'result': [{'id': 200, 'value': 'Чай'}], 'has_next': False})
        pytest.fail('unexpected endpoint ' + request.url.path)
    transport = httpx.MockTransport(handle)
    at = now()
    mp_catalog.tick(engine, transport=transport, at=at)
    assert len(calls) == 3
    mp_catalog.tick(engine, transport=transport, at=at + timedelta(hours=1))
    assert len(calls) == 3
    user = {'id': 'designer', 'roles': ['designer'], 'tenant_id': 'demo'}
    with Session(engine) as db:
        mp_catalog.request_category(db, user, 'ozon', '10:11', values=True)
    mp_catalog.tick(engine, transport=transport, at=at + timedelta(hours=2))
    mp_catalog.tick(engine, transport=transport, at=at + timedelta(hours=2, seconds=2))
    with Session(engine) as db:
        assert db.scalar(select(MPAttributeValue).where(MPAttributeValue.provider == 'ozon')).value == 'Чай'
        assert db.scalar(select(Audit).where(Audit.action == 'mp_catalog.requested'))
    assert len(calls) == 5
    mp_catalog.tick(engine, transport=transport, at=at + timedelta(days=1, seconds=10))
    assert len(calls) == 8


def test_lazy_dictionary_values_pagination(engine):
    with Session(engine) as db:
        row = category(db)
        mp_catalog.store_attributes(db, 'demo', 'ozon', row, {'result': [{'id': 100, 'name': 'Состав', 'is_required': True}]})
        db.flush()
        attribute = db.scalar(select(MPAttribute))
        cursor = mp_catalog.store_values(db, 'demo', 'ozon', row, attribute, {'result': [{'id': 1, 'value': 'Чай'}], 'has_next': True})
        assert cursor == {'last_value_id': 1} and not attribute.values_loaded
        mp_catalog.store_values(db, 'demo', 'ozon', row, attribute, {'result': [{'id': 2, 'value': 'Мята'}], 'has_next': False})
        db.commit()
        assert attribute.values_loaded
        assert len(list(db.scalars(select(MPAttributeValue)))) == 2


def test_category_types_are_not_collapsed():
    result = mp_catalog.category_rows('ozon', {'result': [{'description_category_id': 1, 'category_name': 'Напитки', 'children': [{'type_id': 2, 'type_name': 'Чай'}, {'type_id': 3, 'type_name': 'Кофе'}]}]})
    assert [r['external_id'] for r in result] == ['1', '1:2', '1:3']


def test_validate_card_checks_native_yandex_dictionary_value_ids(engine):
    with Session(engine) as db:
        row = category(db, 'ym')
        mp_catalog.store_attributes(db, 'demo', 'ym', row, {'result': {'parameters': [
            {'id': 100, 'name': 'Вкус', 'required': True, 'type': 'ENUM', 'allowCustomValues': False, 'values': [{'id': 200, 'value': 'Мята'}]}]}})
        db.flush()
        attribute = db.scalar(select(MPAttribute))
        # Yandex Market sends the allowed values with the parameters: no second request.
        assert attribute.values_loaded
        assert db.scalar(select(MPAttributeValue.value)) == 'Мята'
        mp_catalog.store_values(db, 'demo', 'ym', row, attribute, {'result': {'parameters': [attribute.data]}})
        db.commit()
        assert mp_catalog.validate_card('ym', '10', {'parameterValues': [{'parameterId': 100, 'valueId': 200}]}, db=db, tenant='demo')['valid']
        assert not mp_catalog.validate_card('ym', '10', {'parameterValues': [{'parameterId': 100, 'valueId': 999}]}, db=db, tenant='demo')['valid']


def test_validate_card_rejects_invalid_number_and_empty_wrapped_value(engine):
    with Session(engine) as db:
        row = category(db)
        mp_catalog.store_attributes(db, 'demo', 'ozon', row, {'result': [{'id': 100, 'name': 'Вес', 'is_required': True, 'type': 'Integer'}]})
        db.commit()
        for value in ('NaN', '1.5', ''):
            assert not mp_catalog.validate_card('ozon', '10', {'attributes': [{'id': 100, 'values': [{'value': value}]}]}, db=db, tenant='demo')['valid']
        assert mp_catalog.validate_card('ozon', '10', {'attributes': [{'id': 100, 'values': [{'value': '10'}]}]}, db=db, tenant='demo')['valid']


def test_only_dictionary_attributes_wait_for_values():
    """Free-text and numeric attributes have no value list: asking for one would fail forever."""
    assert mp_catalog.has_values('ozon', {'dictionary_id': 20}) and not mp_catalog.has_values('ozon', {'dictionary_id': 0})
    assert mp_catalog.has_values('wb', {'name': 'Цвет'}) and not mp_catalog.has_values('wb', {'name': 'Состав'})
    assert mp_catalog.has_values('ym', {'type': 'ENUM'}) and not mp_catalog.has_values('ym', {'type': 'TEXT'})


def test_catalog_request_keeps_the_sync_account_free(engine, monkeypatch):
    """A WB dictionary request paces the content streams, not orders, stocks and reviews."""
    from datetime import datetime
    from sqlalchemy import text
    from apps.api.services import mp_action_worker
    monkeypatch.setenv('MP_CATALOG_SYNC_ENABLED', 'true')
    monkeypatch.setattr(mp_action_worker, 'basic_wb_token', lambda: True)
    def handle(request):
        if request.url.path == '/content/v2/object/all': return httpx.Response(200, json={'data': [{'subjectID': 10, 'parentID': 1, 'subjectName': 'Чай'}]})
        return httpx.Response(200, json={'result': []})
    at = now()
    mp_catalog.tick(engine, transport=httpx.MockTransport(handle), at=at)
    with Session(engine) as db:
        held = db.scalar(text("SELECT next_request_at FROM marketplace_accounts WHERE provider = 'wb'"))
        held = datetime.fromisoformat(held) if isinstance(held, str) else held
        assert utc(held) <= at + timedelta(seconds=61)
        assert utc(db.get(MPActionLane, 'wb').next_at) >= at + timedelta(seconds=1801)


def test_refused_requests_are_surfaced_not_repeated(engine, monkeypatch):
    monkeypatch.setenv('MP_CATALOG_SYNC_ENABLED', 'true')
    calls = []
    def handle(request):
        calls.append(request.url.path)
        if request.url.path == '/v1/description-category/tree':
            return httpx.Response(200, json={'result': [{'description_category_id': 10, 'category_name': 'Напитки', 'children': [{'type_id': 11, 'type_name': 'Чай', 'children': []}]}]})
        if request.url.path == '/v1/description-category/attribute':
            return httpx.Response(400, json={'message': 'bad type'})
        return httpx.Response(200, json={'data': [], 'result': {'id': 1, 'name': 'Все', 'children': []}})
    transport = httpx.MockTransport(handle)
    at = now()
    mp_catalog.tick(engine, transport=transport, at=at)
    user = {'id': 'designer', 'roles': ['designer'], 'tenant_id': 'demo'}
    with Session(engine) as db:
        mp_catalog.request_category(db, user, 'ozon', '10:11', values=True)
    for step in range(1, 5):
        mp_catalog.tick(engine, transport=transport, at=at + timedelta(minutes=step))
    assert calls.count('/v1/description-category/attribute') == 1
    with Session(engine) as db:
        row = db.scalar(select(MPCategory).where(MPCategory.provider == 'ozon', MPCategory.external_id == '10:11'))
        assert row.data['attributes_reason'] and not row.data['refresh_requested']
        # A new request from a person clears the reason and asks again.
        mp_catalog.request_category(db, user, 'ozon', '10:11', values=True)
        assert 'attributes_reason' not in row.data and row.data['refresh_requested']


def test_failing_tree_waits_an_hour(engine, monkeypatch):
    monkeypatch.setenv('MP_CATALOG_SYNC_ENABLED', 'true')
    calls = []
    def handle(request):
        calls.append(request.url.path)
        return httpx.Response(403, json={'message': 'denied'})
    at = now()
    for step in range(5):
        mp_catalog.tick(engine, transport=httpx.MockTransport(handle), at=at + timedelta(minutes=step))
    assert calls.count('/v1/description-category/tree') == 1
