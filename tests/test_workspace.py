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


def sku(client): return client.get('/catalog').json()[0]


def supplier(client):
    r = client.post('/suppliers', json={'name': 'Проверенный поставщик', 'country': 'Россия', 'lead_days': 14, 'moq': 10, 'pack_size': 5})
    assert r.status_code == 201, r.text
    return r.json()['id']


def ledger(client, rows, **values):
    s = sku(client)
    return {'source_key': 'week-2026-40', 'channel': 'WB', 'account': 'main', 'control_total': str(sum((Decimal(r['amount']) for r in rows), Decimal(0))), 'rows': [{'source_id': str(i), 'sku_code': s['code'], 'day': str(now().date()), 'quantity': 1, **r} for i, r in enumerate(rows)], **values}


def test_finance_import_revision_raw_and_checksums(client):
    login(client)
    body = ledger(client, [{'article': 'revenue', 'amount': '1000'}, {'article': 'cost', 'amount': '-350'}, {'article': 'commission', 'amount': '-150'}])
    first = client.post('/ledger/import', json=body)
    assert first.status_code == 200, first.text
    assert client.post('/ledger/import', json=body).json()['unchanged']
    pnl = client.get('/ledger/pnl').json()
    assert pnl['complete'] and pnl['rows'][0]['profit'] == '500.00'
    body['rows'][0]['amount'], body['control_total'] = '1200', '700'
    assert client.post('/ledger/import', json=body).json()['revision'] == 2
    assert client.get('/ledger/pnl').json()['rows'][0]['profit'] == '700.00'
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(SourceSnapshot)).all()) == 2
    body['control_total'] = '999'
    assert client.post('/ledger/import', json=body).status_code == 422
    assert client.get('/ledger/pnl').json()['rows'][0]['profit'] == '700.00'


def test_unmatched_and_missing_cost_not_hidden(client):
    login(client)
    body = ledger(client, [{'article': 'revenue', 'amount': '1000'}, {'article': 'new-operation', 'amount': '-100'}])
    client.post('/ledger/import', json=body)
    r = client.get('/ledger/pnl').json()
    assert not r['complete'] and len(r['unmatched']) == 1 and not r['rows'][0]['cost_recorded']
    assert any(t['source'] == 'unmatched_finance_lines' for t in client.get('/tasks').json())
    body['rows'][1]['article'] = 'commission'
    client.post('/ledger/import', json=body)
    assert next(t for t in client.get('/tasks').json() if t['source'] == 'unmatched_finance_lines')['status'] == 'done'


def test_overhead_allocation_preserves_cents(client):
    login(client)
    products = client.get('/catalog').json()
    body = ledger(client, [{'article': 'revenue', 'amount': '100'}, {'article': 'revenue', 'amount': '200', 'sku_code': products[1]['code']}, {'article': 'storage', 'amount': '-1.00', 'sku_code': None}])
    assert client.post('/ledger/import', json=body).status_code == 200
    rows = client.get('/ledger/pnl').json()['rows']
    assert sum(Decimal(r['articles']['storage']) for r in rows) == Decimal('-1.00')


def test_payout_task_dedupe_and_resolution(client):
    login(client)
    body = {'reference': 'WB-week-40', 'expected': '10000', 'actual': '9000'}
    for _ in range(5): assert client.post('/ledger/reconcile', json=body).json()['difference'] == '-1000.00'
    tasks = [t for t in client.get('/tasks').json() if t['source'] == 'payout_mismatch']
    assert len(tasks) == 1
    body['actual'] = '10000'
    assert client.post('/ledger/reconcile', json=body).json()['matched']
    assert next(t for t in client.get('/tasks').json() if t['id'] == tasks[0]['id'])['status'] == 'done'


def test_cash_forecast_thirteen_weeks(client):
    login(client)
    assert client.post('/ledger/cash', json={'day': str(now().date()), 'label': 'Оплата поставщику', 'amount': '-1000'}).status_code == 201
    result = client.get('/ledger/cash?opening=500').json()
    assert len(result) == 13 and result[0]['gap'] and result[0]['balance'] == '-500.00'
    assert client.post('/ledger/calculator', json={'price': '500', 'cost': '200', 'fees_pct': '30', 'ad_pct': '10', 'logistics': '30', 'tariff_date': str(now().date())}).json()['profit'] == '70.00'


@pytest.mark.parametrize('role', ROLES)
def test_new_domain_permissions(client, role):
    login(client, role)
    expected = role in {'head', 'admin', 'finance', 'analyst'}
    assert client.get('/ledger/pnl').status_code == (200 if expected else 403)
    assert client.get('/master-data/quality').status_code == 200
    assert client.post('/integration-accounts', json={'system': 'wb', 'name': 'Main', 'secret_ref': 'secret://wb/main'}).status_code == (201 if role in {'head', 'admin'} else 403)


def test_bundle_cycle_and_links_dedup_quality(client):
    login(client)
    products = client.get('/catalog').json()
    a, b = products[0]['id'], products[1]['id']
    assert client.put('/master-data/bundles/'+a, json={'components': [{'component_id': b, 'quantity': 2}]}).status_code == 200
    assert client.put('/master-data/bundles/'+b, json={'components': [{'component_id': a, 'quantity': 1}]}).status_code == 422
    link = {'sku_id': a, 'system': 'onec', 'account': 'main', 'external_id': 'guid-1'}
    r = client.post('/master-data/links', json=link)
    assert r.status_code == 201
    assert client.post('/master-data/links', json={**link, 'sku_id': b}).status_code == 409
    assert client.post('/master-data/links/'+r.json()['id']+'/confirm').status_code == 200
    for _ in range(3): client.post('/master-data/quality/run')
    tasks = [t for t in client.get('/tasks').json() if t['source'] == 'sku_link_missing']
    assert len(tasks) == len({t['object_ref'] for t in tasks})


def test_supplier_order_receipt_ratings_and_permissions(client, monkeypatch, moscow_instant):
    from apps.api.services import marketplace_reports

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return moscow_instant.astimezone(tz)

    monkeypatch.setattr(marketplace_reports, 'datetime', Clock)
    today = moscow_instant.date()
    login(client)
    sid, product = supplier(client), sku(client)
    from test_procurement_conditions import terms
    terms(client,product,sid,moq=10,pack_units=5,lead_days=14,effective_on='2026-11-01')
    body = {'supplier_id': sid, 'sku_id': product['id'], 'quantity': 10, 'unit_cost': '100.25', 'expected_on': str(today)}
    assert client.post('/purchase-orders', json={**body, 'expected_on': str(today-timedelta(days=1))}).status_code == 422
    assert client.post('/purchase-orders', json={**body, 'quantity': 11}).status_code == 422
    order = client.post('/purchase-orders', json=body).json()
    identity = order['id']
    login(client, 'buyer')
    assert client.patch('/purchase-orders/'+identity, json={'version': 1, 'action': 'approve'}).status_code == 403
    login(client)
    assert client.patch('/purchase-orders/'+identity, json={'version': 1, 'action': 'approve'}).json()['status'] == 'approved'
    assert client.patch('/purchase-orders/'+identity, json={'version': 1, 'action': 'ship'}).status_code == 409
    assert client.patch('/purchase-orders/'+identity, json={'version': 2, 'action': 'ship'}).json()['status'] == 'in_transit'
    login(client, 'logistician')
    assert 'unit_cost' not in client.get('/purchase-orders').json()[0]
    receipt = {'version': 3, 'received': 9, 'defective': 2, 'lot': 'LOT-1', 'expires_on': str(today+timedelta(days=90))}
    assert client.post('/purchase-orders/'+identity+'/receipt', json=receipt).json()['good_units'] == 7
    assert client.post('/purchase-orders/'+identity+'/receipt', json=receipt).status_code == 422
    login(client)
    assert next(s for s in client.get('/catalog').json() if s['id'] == product['id'])['stock'] == product['stock']
    rating = client.get('/suppliers').json()[0]
    assert rating['quality_rating'] == '77.78'
    assert any(t['source'] == 'quality_claim' for t in client.get('/tasks').json())


def test_ideas_economics_committee_archive(client):
    login(client)
    body = {'title': 'Новая гранола', 'concept': 'Меньше сахара', 'price': '500', 'cost': '400', 'fees_pct': '30', 'min_margin_pct': '20'}
    i = client.post('/ideas', json=body).json()
    # The committee may review a low-margin idea; the margin warning remains visible.
    submitted = client.patch('/ideas/'+i['id'], json={'version': 1, 'action': 'submit'})
    assert submitted.status_code == 200 and submitted.json()['status'] == 'committee'
    i = client.post('/ideas', json={**body, 'cost': '200'}).json()
    assert client.patch('/ideas/'+i['id'], json={'version': 1, 'action': 'submit'}).json()['status'] == 'committee'
    login(client, 'product_manager')
    assert client.patch('/ideas/'+i['id'], json={'version': 2, 'action': 'approve'}).status_code == 403
    login(client)
    assert client.patch('/ideas/'+i['id'], json={'version': 2, 'action': 'reject'}).status_code == 422
    assert client.patch('/ideas/'+i['id'], json={'version': 2, 'action': 'reject', 'reason': 'Ниша занята'}).json()['status'] == 'rejected'
    assert client.get('/ideas').json()[0]['similar_archived']


@pytest.mark.parametrize('text', ['Отравился', 'Плесень в упаковке', 'Просрочка', 'Вызвала аллергию'])
def test_review_safety_blocks_normal_flow(client, text):
    login(client)
    body = {'source_id': 'review-1', 'channel': 'WB', 'sku_id': sku(client)['id'], 'text': text+' user@example.org +7 999 123 45 67', 'rating': 1}
    r = client.post('/reviews', json=body).json()
    assert r['safety_flag'] and r['status'] == 'escalated'
    assert client.post('/reviews', json=body).json()['unchanged']
    row = client.get('/reviews').json()[0]
    assert 'user@example.org' not in row['text'] and '999' not in row['text']
    r = client.put('/reviews/'+r['id']+'/draft', json={'version': 1, 'draft': 'Ваше обращение передано специалисту'}).json()
    assert r['status'] == 'escalated' and not r['sent']
    assert len([t for t in client.get('/tasks').json() if t['source'] == 'review_escalation']) == 2


def test_content_doc_gate_and_edit_resets_approval(client):
    login(client)
    product = sku(client)
    body = {'sku_id': product['id'], 'channel': 'WB', 'title': 'Гранола', 'description': 'Хрустящая гранола на завтрак'}
    c = client.post('/content-cards', json=body).json()
    assert client.post('/content-cards/'+c['id']+'/approve', json={'version': 1}).status_code == 422
    assert client.post('/master-data/documents', json={'sku_id': product['id'], 'kind': 'declaration', 'number': 'TEST-1', 'valid_from': str(now().date()), 'valid_until': str(now().date()+timedelta(days=20)), 'file_ref': 'https://example.org/document.pdf'}).status_code == 201
    assert client.post('/content-cards/'+c['id']+'/approve', json={'version': 1}).json()['status'] == 'approved'
    assert client.put('/content-cards/'+c['id'], json={**body, 'description': 'Новое описание', 'version': 2}).json()['status'] == 'draft'
    operations_tick(app.state.engine)
    operations_tick(app.state.engine)
    assert len([t for t in client.get('/tasks').json() if t['source'] == 'quality_doc_expiring']) == 1


def test_catalog_import_validation_and_idempotence(client):
    login(client)
    body = {'source_key': 'test', 'csv_text': 'Артикул;Название;Категория;Цена;Себестоимость\nCSV-1;Тестовый товар;Снеки;100,50;50,10', 'mapping': {'code': 'Артикул', 'name': 'Название', 'category': 'Категория', 'price': 'Цена', 'cost': 'Себестоимость'}, 'dry_run': True}
    before = len(client.get('/catalog').json())
    assert client.post('/catalog-import', json=body).json()['new'] == 1
    assert len(client.get('/catalog').json()) == before
    body['dry_run'] = False
    assert client.post('/catalog-import', json=body).json()['created'] == 1
    assert client.post('/catalog-import', json=body).json()['created'] == 0
    assert len(client.get('/catalog').json()) == before + 1
    body['csv_text'] += '\nCSV-2;Неверная строка;Снеки;not-money;20'
    assert client.post('/catalog-import', json=body).json()['defects']


def test_outbox_rollback_and_idempotence(client):
    login(client)
    with Session(app.state.engine) as db:
        db.add(OutboxEvent(tenant_id='demo', event_type='payout.mismatch', payload={}))
        db.flush()
        db.rollback()
    assert operations_tick(app.state.engine) == 0
    client.post('/ledger/reconcile', json={'reference': 'test', 'expected': '1000', 'actual': '0'})
    assert operations_tick(app.state.engine) == 1
    assert operations_tick(app.state.engine) == 0
    login(client, 'finance')
    assert len([n for n in client.get('/notifications').json() if n['kind'] == 'event']) == 1


def test_tenant_isolation_new_objects(client):
    login(client)
    sid = supplier(client)
    product = sku(client)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert client.get('/suppliers').json() == []
    assert client.post('/purchase-orders', json={'supplier_id': sid, 'sku_id': product['id'], 'quantity': 10, 'unit_cost': '100', 'expected_on': str(now().date())}).status_code == 404
    assert client.get('/ledger/pnl').json()['rows'] == []
    assert client.post('/master-data/links', json={'sku_id': product['id'], 'system': 'wb', 'account': 'main', 'external_id': '1'}).status_code == 404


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


def test_fifty_alerts_are_one_notification(client):
    login(client)
    with Session(app.state.engine) as db:
        for _ in range(50):
            db.add(OutboxEvent(tenant_id='demo', event_type='payout.mismatch', payload={'reference':'same-payout'}))
        db.commit()
    assert operations_tick(app.state.engine) == 50
    login(client,'finance')
    notifications=[n for n in client.get('/notifications').json() if n['kind']=='event']
    assert len(notifications)==1 and notifications[0]['event_count']==50


def test_backup_restores_current_database(client, tmp_path):
    from scripts.backup import backup
    from pathlib import Path
    login(client)
    destination=tmp_path/'backup.db'
    report=backup(Path(app.state.engine.url.database),destination)
    assert report['integrity']=='ok' and report['restored_row_counts']['skus']==6
    with pytest.raises(ValueError): backup(Path(app.state.engine.url.database),destination)


def test_signed_corrections_need_explanation(client):
    login(client)
    body=ledger(client,[{'article':'commission','amount':'100.00','reversal':True,'correction_reason':'Возврат излишнего удержания'}])
    assert client.post('/ledger/import',json=body).status_code==200
    body['rows'][0]['correction_reason']=''
    assert client.post('/ledger/import',json=body).status_code==422


def test_price_corridor_step_and_semantic_idempotency(client):
    login(client)
    product=sku(client)
    assert client.put('/master-data/policies/'+product['id'],json={'price_floor':'100','price_ceiling':'1000','max_price_step_pct':'10'}).status_code==200
    body={'sku_id':product['id'],'system':'wb','price':'99','idempotency_key':'preview-price-1'}
    assert client.post('/sales/price-preview',json=body).status_code==422
    body['price']='100'
    result=client.post('/sales/price-preview',json=body).json()
    assert result['dry_run'] and result['status']=='approval_required'
    body['price']='100.00'
    assert client.post('/sales/price-preview',json=body).json()['id']==result['id']
    assert sku(client)['price']==product['price']
    body['price']='200'
    assert client.post('/sales/price-preview',json=body).status_code==409


def test_production_activation_gate_rolls_back_decision(client):
    from test_operations import create_sku,request_approval
    login(client)
    product=create_sku(client)
    approval=request_approval(client,product)
    login(client,'finance')
    assert client.post('/approvals/'+approval['id']+'/decision',json={'version':1,'decision':'approve'}).status_code==200
    app.dependency_overrides[actor]=lambda:{'id':'working-head','tenant_id':'demo','roles':['head'],'demo':False}
    response=client.post('/approvals/'+approval['id']+'/decision',json={'version':2,'decision':'approve'})
    assert response.status_code==422
    record=client.get('/approvals').json()[0]
    assert record['status']=='pending' and record['version']==2 and len(record['decisions'])==1
    assert next(s for s in client.get('/catalog').json() if s['id']==product['id'])['status']=='draft'


def test_account_expiry_utc_and_secret_reference_visibility(client):
    login(client)
    body={'system':'wb','name':'Main','secret_ref':'secret://wb/main','expires_at':'2026-12-01T12:00:00+03:00'}
    assert client.post('/integration-accounts',json=body).status_code==201
    assert client.get('/integration-accounts').json()[0]['expires_at'].startswith('2026-12-01T09:00:00')
    login(client,'buyer')
    assert 'secret_ref' not in client.get('/integration-accounts').json()[0]
    login(client)
    assert client.post('/integration-accounts',json={**body,'name':'Other','expires_at':'2026-12-01T12:00:00'}).status_code==422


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
