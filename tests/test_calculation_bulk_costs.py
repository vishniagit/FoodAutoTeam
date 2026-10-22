"""Synthetic cost evidence: group publication is explicit, atomic and tenant scoped."""
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from test_calculation_center import ROOT, import_body, sku
from apps.api.main import app
from apps.api.models import SKU
from apps.api.calculation_models import ProductCostVersion, CalculationSourceRow
from apps.api.food_models import FoodSpecification
from apps.api.marketplace_work_models import MarketplaceOffer
from apps.api.security import actor


def evidence(client):
    first = sku(client)
    with Session(app.state.engine) as db:
        second = SKU(tenant_id='demo', code='CALC-2', name='Кокос 6 шт.', category='Батончики',
                     cost=Decimal(0), price=Decimal(0), stock=0, channels=[], status='active')
        db.add(second); db.commit(); second_id = second.id
    client.post(ROOT+'/imports', json=import_body(rows=[
        {'kind': 'cost', 'sheet': 'Юнит', 'source_line': index+7, 'code': code, 'name': name,
         'cost': price, 'raw': {}, 'issues': ['Нужно подтвердить дату действия стоимости']}
        for index, (code, name, price) in enumerate([('CALC-1', 'Апельсин 6 шт.', '281'), ('CALC-2', 'Кокос 6 шт.', '381')])]))
    rows = client.get(ROOT+'/rows', params={'kind': 'cost'}).json()['items']
    return first, second_id, {'effective_on': '2026-01-01', 'note': 'Единицы и источники проверены', 'request_key': str(uuid4()),
        'items': [{'sku_id': row['sku_id'], 'source_row_id': row['id'], 'source_version': 1,
                   'expected_version': 0, 'unit': 'набор 6 шт.'} for row in rows]}


def test_cost_group_is_explicit_atomic_and_replayable(client):
    first, second, body = evidence(client)
    assert client.get(ROOT).json()['missing'] >= 2
    failed = {**body, 'items': [body['items'][0], {**body['items'][1], 'source_version': 99}]}
    assert client.post(ROOT+'/costs/confirm-bulk', json=failed).status_code == 409
    with Session(app.state.engine) as db:
        assert not list(db.scalars(select(ProductCostVersion)))
        assert all(row.status == 'review' and row.version == 1 for row in db.scalars(select(CalculationSourceRow)))
        assert db.get(SKU, first).cost == 0 and db.get(SKU, second).cost == 0
    saved = client.post(ROOT+'/costs/confirm-bulk', json=body)
    assert saved.status_code == 201, saved.text
    assert saved.json()['total'] == 2
    assert client.post(ROOT+'/costs/confirm-bulk', json=body).json()['unchanged']
    assert client.post(ROOT+'/costs/confirm-bulk', json={**body, 'items': body['items'][:1]}).status_code == 409
    assert client.post(ROOT+'/costs/confirm-bulk', json={**body, 'note': 'Другое основание'}).status_code == 409
    with Session(app.state.engine) as db:
        assert db.get(SKU, first).cost == Decimal('281')
        assert db.get(SKU, second).cost == Decimal('381')
        assert len(list(db.scalars(select(ProductCostVersion)))) == 2
        assert all(row.status == 'applied' for row in db.scalars(select(CalculationSourceRow)))


def test_cost_group_rejects_missing_unit_future_date_and_duplicate_sku(client):
    _, _, body = evidence(client)
    for changed in [
        {**body, 'effective_on': '2099-01-01'},
        {**body, 'items': [{**body['items'][0], 'unit': ''}]},
        {**body, 'items': [body['items'][0], body['items'][0]]},
    ]:
        assert client.post(ROOT+'/costs/confirm-bulk', json=changed).status_code == 422
    login(client, 'analyst')
    assert client.post(ROOT+'/costs/confirm-bulk', json=body).status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'foreign', 'roles': ['head'], 'tenant_id': 'foreign', 'demo': False}
    assert client.post(ROOT+'/costs/confirm-bulk', json=body).status_code == 404


def test_cost_review_keeps_conflicts_and_does_not_publish(client):
    first, _, _ = evidence(client)
    client.post(ROOT+'/imports', json=import_body(name='История', rows=[
        {'kind': 'cost', 'sheet': 'Себес', 'source_line': 5, 'code': 'CALC-1', 'name': 'Апельсин 6 шт.', 'cost': '280.09', 'raw': {}}]))
    report = client.get(ROOT+'/cost-candidates').json()
    item = next(item for item in report['items'] if item['id'] == first)
    assert {candidate['cost'] for candidate in item['candidates']} == {'281', '280.09'}
    assert item['cost'] is None
    assert all(candidate['status'] == 'review' for candidate in item['candidates'])
    page = client.get(ROOT+'/rows', params={'limit': 1}).json()
    assert page['total'] == 3 and len(page['items']) == 1
    assert page['issues_summary'] == [{'issue': 'Нужно подтвердить дату действия стоимости', 'count': 2}]


def test_legacy_article_only_proposes_history_and_preserves_fractional_evidence(client):
    first = sku(client)
    client.post(ROOT+'/imports', json=import_body(rows=[
        {'kind': 'cost', 'sheet': 'Юнит', 'source_line': 7, 'code': 'CALC-1', 'name': 'Апельсин 6 шт.', 'cost': '281', 'old_article': 'orange', 'raw': {}},
        {'kind': 'cost', 'sheet': 'Себес', 'source_line': 5, 'name': 'Апельсин 6 шт.', 'cost': '280.091437858', 'old_article': 'orange', 'raw': {}}]))
    candidate = next(item for item in client.get(ROOT+'/cost-candidates').json()['items'] if item['id'] == first)
    historical = next(item for item in candidate['candidates'] if item['sheet'] == 'Себес')
    assert historical['status'] == 'proposed' and historical['identity_confirmed'] is False
    assert historical['cost'] == '280.091437858'
    body = {'effective_on': '2026-01-01', 'note': 'Проверен синтетический документ', 'request_key': str(uuid4()),
            'items': [{'sku_id': first, 'source_row_id': historical['id'], 'source_version': 1, 'expected_version': 0, 'unit': 'набор 6 шт.'}]}
    assert client.post(ROOT+'/costs/confirm-bulk', json=body).status_code == 409
    linked = client.post(ROOT+'/rows/'+historical['id']+'/resolve', json={'version': 1, 'action': 'link', 'sku_id': first, 'note': 'Проверены состав и единица'})
    assert linked.status_code == 200
    body['items'][0]['source_version'] = linked.json()['version']
    saved = client.post(ROOT+'/costs/confirm-bulk', json=body)
    assert saved.status_code == 201, saved.text
    assert saved.json()['items'][0]['unit_cost'] == '280.091438'
    with Session(app.state.engine) as db:
        cost = db.scalar(select(ProductCostVersion))
        assert cost.snapshot['source_payload']['cost'] == '280.091437858'


def test_identity_comparison_uses_only_available_facts_and_is_tenant_scoped(client):
    first, _, body = evidence(client)
    with Session(app.state.engine) as db:
        db.add(FoodSpecification(tenant_id='demo', sku_id=first, ingredients='Орех, какао', net_weight_g=Decimal('180')))
        db.add(MarketplaceOffer(tenant_id='demo', account_id='synthetic', external_sku='synthetic', sku_id=first, barcodes=['460000000001']))
        db.add(MarketplaceOffer(tenant_id='foreign', account_id='synthetic', external_sku='private', sku_id=first, barcodes=['FOREIGN']))
        db.commit()
    row_id = next(item['source_row_id'] for item in body['items'] if item['sku_id'] == first)
    result = client.get(ROOT+'/rows/'+row_id+'/comparison', params={'sku_id': first})
    assert result.status_code == 200, result.text
    assert result.json()['catalog']['ingredients'] == 'Орех, какао'
    assert result.json()['catalog']['barcodes'] == ['460000000001']
    assert result.json()['source']['weight'] is None
    app.dependency_overrides[actor] = lambda: {'id': 'foreign', 'roles': ['head'], 'tenant_id': 'foreign', 'demo': False}
    assert client.get(ROOT+'/rows/'+row_id+'/comparison', params={'sku_id': first}).status_code == 404


def test_bank_source_raw_is_not_disclosed_to_public_head_role(client):
    first = sku(client)
    client.post(ROOT+'/imports', json=import_body(rows=[
        {'kind': 'budget', 'sheet': 'затраты факт', 'source_line': 10, 'name': 'SYNTHETIC PRIVATE ROW',
         'raw': {'D': 'SYNTHETIC PERSON'}, 'issues': ['SYNTHETIC PRIVATE ISSUE']}]))
    with Session(app.state.engine) as db:
        source = db.scalar(select(CalculationSourceRow))
        source_id = source.id
    page = client.get(ROOT+'/rows', params={'kind': 'budget'}).json()
    assert page['total'] == 0 and page['items'] == [] and page['issues_summary'] == []
    assert client.get(ROOT+'/rows/'+source_id).status_code == 403
    assert client.get(ROOT+'/rows/'+source_id+'/comparison', params={'sku_id': first}).status_code == 403
    assert client.post(ROOT+'/rows/'+source_id+'/resolve', json={'version': 1, 'action': 'reject', 'note': 'Synthetic reason'}).status_code == 403
