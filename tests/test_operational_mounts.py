"""Actual mounted API proof in the migrated disposable test database."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.workspace_models import Supplier
from test_api import client, login


def test_mounted_conditions_have_unknown_terms_and_buyer_only_assignment(client):
    login(client, 'buyer')
    sku = client.get('/catalog-page?limit=25').json()['items'][0]
    engine=create_engine(os.environ['DATABASE_URL'])
    with Session(engine) as db:
        db.add(Supplier(id='synthetic-condition-supplier',tenant_id='demo',name='Synthetic supplier',country='Synthetic',language='Russian',status='active',lead_days=99,moq=99,pack_size=99,version=1));db.commit()
    engine.dispose()
    supplier = next(row for row in client.get('/supplier-options?limit=25').json()['items'] if row['id']=='synthetic-condition-supplier')
    path = '/supplier-sku-conditions/pair/' + sku['id'] + '/' + supplier['id']
    pair = client.get(path)
    assert pair.status_code == 200, pair.text
    body = {'version': 0, 'sku_version': pair.json()['sku']['version'],
            'supplier_version': pair.json()['supplier']['version'], 'assignment': 'primary',
            'state': 'active', 'lead_days': None, 'moq': None, 'pack_units': None,
            'conditions': 'Synthetic conditions', 'source_ref': 'Synthetic manually authored register',
            'effective_on': '2026-01-05', 'idempotency_key': str(uuid4())}
    first = client.put(path, json=body)
    assert first.status_code == 200, first.text
    assert client.put(path, json=body).json()['id'] == first.json()['id']
    exact = client.get('/supplier-sku-conditions/bindings/' + first.json()['binding_id']).json()
    assert exact['lead_days'] is None and exact['moq'] is None
    login(client, 'product_manager')
    assert client.put(path, json={**body, 'version': 1, 'idempotency_key': str(uuid4())}).status_code == 403


def test_mounted_finance_mapping_rejects_buyer_before_source_access(client):
    login(client, 'buyer')
    assert client.get('/finance-mapping/policy?channel=WB&account=Synthetic').status_code == 403
    login(client, 'finance')
    body = {'channel': 'WB', 'account': 'Synthetic', 'version': 0,
            'rules': [{'source_article': 'manual revenue', 'article_code': 'revenue', 'allocation': 'row_sku'}],
            'source_note': 'Synthetic manually reviewed interpretation', 'idempotency_key': str(uuid4())}
    first = client.put('/finance-mapping/policy', json=body)
    assert first.status_code == 200, first.text
    repeat = client.put('/finance-mapping/policy', json=body)
    assert repeat.status_code == 200 and repeat.json()['id'] == first.json()['id']
    assert client.get('/finance-mapping/policy?channel=WB&account=Synthetic').json()['policy']['version'] == 1


def test_mounted_questions_are_internal_and_scrub_known_contact_patterns(client):
    login(client, 'buyer')
    sku = client.get('/catalog-page?limit=25').json()['items'][0]
    body = {'channel': 'WB', 'kind': 'question', 'sku_id': sku['id'], 'source_id': 'synthetic-question',
            'source_ref': 'Synthetic question register', 'text': 'Contact fixture@example.invalid',
            'received_at': (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
            'idempotency_key': str(uuid4())}
    first = client.post('/buyer-conversations', json=body)
    assert first.status_code == 201, first.text
    assert first.json()['externally_sent'] is False
    assert client.post('/buyer-conversations', json=body).json()['id'] == first.json()['id']
    messages = client.get('/buyer-conversations/' + first.json()['id'] + '/messages-page?limit=25').json()
    message = client.get('/buyer-conversations/' + first.json()['id'] + '/messages/' + messages['items'][0]['id'])
    assert '[EMAIL]' in message.text and 'fixture@example.invalid' not in message.text
    login(client, 'finance')
    assert client.get('/buyer-conversations/page?limit=25').status_code == 403


def test_mounted_logistics_declarations_do_not_mutate_stock(client):
    login(client, 'logistician')
    sku = client.get('/catalog-page?limit=25').json()['items'][0]
    body = {'sku_id': sku['id'], 'sku_version': sku['version'], 'channel': 'WB',
            'account_label': 'Synthetic', 'origin_label': 'Synthetic origin',
            'destination_label': 'Synthetic destination', 'planned_on': '2026-01-05', 'planned_units': 10,
            'source_ref': 'Synthetic shipment register', 'source_note': 'Synthetic manual quantities',
            'idempotency_key': str(uuid4())}
    first = client.post('/shipment-plans', json=body)
    assert first.status_code == 201, first.text
    plan_id = first.json()['plan_id']
    fact = {key: body[key] for key in ('sku_version', 'source_ref', 'source_note')}
    sent = client.post('/shipment-plans/' + plan_id + '/sent', json={
        **fact, 'version': 1, 'units': 10, 'observed_on': '2026-01-05', 'idempotency_key': str(uuid4())})
    assert sent.status_code == 200, sent.text
    accepted = client.post('/shipment-plans/' + plan_id + '/accepted', json={
        **fact, 'version': 2, 'units': 8, 'accepted_final': True,
        'observed_on': '2026-01-05', 'idempotency_key': str(uuid4())})
    assert accepted.status_code == 200, accepted.text
    current = client.get('/shipment-plans/' + plan_id).json()['plan']
    assert current['planned_units'] == 10 and current['sent_units'] == 10 and current['accepted_units'] == 8
    assert current['task_id']
    actual = next(row for row in client.get('/catalog-page?limit=25').json()['items'] if row['id']==sku['id'])
    assert actual['stock'] == sku['stock'] and actual['version'] == sku['version']
