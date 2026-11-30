import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Task, Notification, now
from apps.api.security import actor, ROLES
from apps.api.workspace_models import ImportBatch, SourceSnapshot, OutboxEvent
from apps.api.services.event_worker import operations_tick
from apps.api.services.operations import forecast, recommend_quantity
from apps.api.services.ai_policy import Route, permitted_route, review_for_model, numbers_from_source
from apps.api.connectors.http import SafeHTTPClient, Method, LocalLimiter, AuthError, TransientError
from test_api import client, login


def test_forecast_and_moq_shelf_life():
    days = [SimpleNamespace(day=now().date()-timedelta(days=i), units=10, stock=100) for i in range(14)]
    days.append(SimpleNamespace(day=now().date()-timedelta(days=15), units=0, stock=0))
    prediction = forecast(days)
    assert prediction['daily'] == '10.00' and prediction['reliable'] and len(prediction['weeks']) == 12
    assert recommend_quantity('10', 0, 0, 14, 7, 20, 12, 180)['quantity'] == 216
    assert recommend_quantity('1', 0, 0, 14, 7, 1000, 10, 30)['blocked']
    assert forecast([])['reliable'] is False


def test_ai_policy_and_source_numbers():
    with pytest.raises(PermissionError): permitted_route(Route('external', 'foreign', True), 'pd')
    assert permitted_route(Route('local', 'local', True), 'pd') == 'local'
    result = review_for_model({'name': 'Имя Фамилия', 'phone': '+79991234567', 'text': 'Вопрос', 'rating': 5})
    assert 'name' not in result and 'phone' not in result and result['data_class'] == 'pd'
    assert numbers_from_source('Продано 100, прибыль 50.25', {Decimal(100), Decimal('50.25')})
    with pytest.raises(ValueError): numbers_from_source('Продано 101', {Decimal(100)})


def test_backup_restores_current_database(client, tmp_path):
    from scripts.backup import backup
    from pathlib import Path
    login(client)
    destination=tmp_path/'backup.db'
    report=backup(Path(app.state.engine.url.database),destination)
    assert report['integrity']=='ok' and report['restored_row_counts']['skus']==6
    with pytest.raises(ValueError): backup(Path(app.state.engine.url.database),destination)


def test_transport_retry_safe_errors_and_pagination():
    async def scenario():
        logs, waits, raws, checkpoints = [], [], [], []
        counter = 0
        def handle(request):
            nonlocal counter
            counter += 1
            if counter == 1: return httpx.Response(429, headers={'X-Ratelimit-Retry': '0.25'}, text='secret-token must not be logged')
            return httpx.Response(200, json={'page': counter - 1})
        async def record(v): logs.append(v)
        async def pause(v): waits.append(v)
        async def raw(m,v): raws.append(v)
        async def checkpoint(v): checkpoints.append(v)
        client = SafeHTTPClient(account_key='tenant/account', base_url='https://api.example.org/', headers={'Authorization': 'secret-token'}, limiter=LocalLimiter(0), metadata_hook=record, raw_hook=raw, transport=httpx.MockTransport(handle), sleeper=pause)
        method = Method('test.list', 'POST', '/v1/list', 'list')
        pages = [p async for p in client.pages(method, {'page': 1}, lambda d,p: {'page': d['page'] + 1} if d['page'] < 2 else None, checkpoint)]
        assert len(pages) == 2 and waits == [0.25] and len(raws) == 2 and len(checkpoints) == 2
        assert 'secret-token' not in repr(logs)
        with pytest.raises(PermissionError): await client.request(Method('write', 'POST', '/write', 'write', True))
        await client.close()
        client = SafeHTTPClient(account_key='tenant/account', base_url='https://api.example.org', headers={}, limiter=LocalLimiter(0), metadata_hook=record, transport=httpx.MockTransport(lambda r: httpx.Response(401, text='secret-token')))
        with pytest.raises(AuthError) as error: await client.request(method)
        assert 'secret-token' not in str(error.value)
        await client.close()
    asyncio.run(scenario())


def test_generated_numbers_ignore_sign_and_name_the_foreign_ones():
    """Prod 19.11.2026: «Сводка дня» wrote «снизилась на 22 %» for the source «-22 %» and was rejected."""
    from apps.api.services.ai_policy import foreign_numbers
    source = {Decimal(-22), Decimal(155), Decimal(452)}
    assert numbers_from_source('Выручка Ozon снизилась на 22 %, WB — 155 452 ₽', source)
    assert foreign_numbers('Рост на 7 % и 155 шт.', source) == ['7']
    with pytest.raises(ValueError): numbers_from_source('Рост на 7 %', source)

def sku(client):
    from apps.api.domains.catalog import product_dict
    with Session(client.app.state.engine) as db:
        row = db.scalar(select(SKU).where(SKU.tenant_id == 'demo').order_by(SKU.code))
        return product_dict(row, {'roles': ['head'], 'demo': True})


def supplier(client):
    from apps.api.workspace_models import Supplier
    with Session(client.app.state.engine) as db:
        row = Supplier(tenant_id='demo', name='Проверенный поставщик', country='Россия',
                       language='Русский', lead_days=14, moq=10, pack_size=5)
        db.add(row)
        db.flush()
        identity = row.id
        db.commit()
        return identity
