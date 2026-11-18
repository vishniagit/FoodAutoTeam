from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
"""Synthetic metadata inventories; no live payloads or destructive actions."""
import json
from datetime import datetime, timezone
import os
from uuid import uuid4
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session
from apps.api.models import Base, Task
from apps.api.workspace_models import Customer, Deal, CRMActivity, Review, Idea
from apps.api.buyer_conversation_models import BuyerThread, BuyerMessage, BuyerThreadEvent
from apps.api.review_analysis_models import ReviewAnalysis, ReviewIdeaLink
from apps.api.services import pii_lifecycle_preview as service
from apps.api.services.pii_scrubbing import scrub
from apps.api.domains import pii_lifecycle as domain
from apps.api.security import actor, db_session

HEAD = {'id': 'test-head', 'tenant_id': 'test', 'roles': ['head']}
NOW = datetime(2026, 10, 6, 12, tzinfo=timezone.utc)
TABLES = [model.__table__ for model in (Task, TaskDependency, TaskMention, TaskTelegramDelivery, Customer, Deal, CRMActivity, Review, Idea,
          BuyerThread, BuyerMessage, BuyerThreadEvent, ReviewAnalysis, ReviewIdeaLink)]


@pytest.fixture
def db(tmp_path, monkeypatch):
    engine = create_engine('sqlite:///' + str(tmp_path / 'preview.db'))
    Base.metadata.create_all(engine, tables=TABLES)
    monkeypatch.setattr(service, 'now', lambda: NOW)
    with Session(engine) as session:
        yield session
    engine.dispose()


def review(db, identity='r', tenant='test'):
    row = Review(id=identity, tenant_id=tenant, sku_id='s', source_id=identity, channel='WB',
                 text='PRIVATE_EMAIL@example.com', rating=2, safety_flag=False, created_at=NOW)
    db.add(row)
    db.commit()
    return row


def preview(db, resource='review', identity='r', user=HEAD, **extra):
    return service.inventory(db, user, service.PreviewInput(resource=resource, id=identity, **extra))


@pytest.mark.parametrize('input_text,category,mask', [
    ('Письмо abc+test@example.com', 'email', '[EMAIL]'),
    ('Телефон +7 (999) 123-45-67', 'phone', '[PHONE]'),
    ('ФИО: Иванов Иван Иванович', 'labelled_name', '[NAME]'),
    ('имя покупателя: Ёлкина Анна', 'labelled_name', '[NAME]'),
    ('Адрес доставки: г. Казань, ул. Лесная, дом 1', 'labelled_address', '[ADDRESS]'),
    ('номер заказа: ORDER-123', 'labelled_order', '[ORDER]'),
    ('Паспорт серия 12 34 номер 123456', 'labelled_passport', '[PASSPORT]'),
])
def test_known_patterns_are_bounded_masks(input_text, category, mask):
    result = scrub(input_text)
    assert mask in result.text and dict(result.counts)[category] == 1
    assert result.data_class == 'pd' and not result.coverage_verified and not result.reversible
    assert scrub(result.text).text == result.text


@pytest.mark.parametrize('value', ['Иван Чай 100 грамм', 'Адресный уход для кожи', 'Заказной набор 12345', 'SKU 1234567890', 'Анна Иванова любит чай'])
def test_no_unlabelled_name_or_product_guesses(value):
    result = scrub(value)
    assert result.text == value and sum(dict(result.counts).values()) == 0


@pytest.mark.parametrize('value', [True, 1, None, 'x' * 32769], ids=['bool', 'integer', 'null', 'oversized'])
def test_scrubber_rejects_untyped_or_oversized_input(value):
    with pytest.raises(ValueError):
        scrub(value)


def test_acl_checked_before_any_sql(db):
    def forbidden(*_):
        pytest.fail('Unauthorized SQL')
    event.listen(db.bind, 'before_cursor_execute', forbidden)
    try:
        with pytest.raises(HTTPException) as error:
            preview(db, resource='crm_customer', user={'id': 'v', 'tenant_id': 'test', 'roles': ['viewer']})
        assert error.value.status_code == 403
    finally:
        event.remove(db.bind, 'before_cursor_execute', forbidden)


def test_root_and_subgraph_tenant_and_no_private_projection(db):
    review(db)
    review(db, 'foreign', 'other')
    db.add_all([ReviewAnalysis(id='a', tenant_id='test', fingerprint='a', input_snapshot={'reviews': [{'id': 'r', 'text': 'PRIVATE_COPY'}]}, result_snapshot={'quote': 'PRIVATE_COPY'}, created_at=NOW),
                ReviewAnalysis(id='foreign-a', tenant_id='other', fingerprint='a', input_snapshot={'reviews': [{'id': 'r'}]}, result_snapshot={}, created_at=NOW)])
    db.commit()
    sql = []
    def observe(_, __, statement, *___):
        sql.append(statement)
    event.listen(db.bind, 'before_cursor_execute', observe)
    result = preview(db)
    event.remove(db.bind, 'before_cursor_execute', observe)
    assert result['counts'] == {'reviews': 1, 'review_analyses': 1, 'review_idea_links': 0}
    assert 'PRIVATE' not in json.dumps(result) and 'foreign' not in json.dumps(result)
    # JSON/text appear only inside SQL length/membership expressions, never standalone selected payloads.
    assert not any('SELECT reviews.text,' in value or 'SELECT review_analyses.input_snapshot,' in value for value in sql)
    assert result['complete_within_supported_scope'] and not result['lifecycle_graph_complete']
    assert result['declaration']['state'] == 'unknown'
    assert not result['policy']['enabled'] and not result['execution_eligible']
    with pytest.raises(HTTPException) as error:
        preview(db, identity='foreign')
    assert error.value.status_code == 404


def test_corrupt_large_analysis_is_unknown_not_partial(db):
    review(db)
    db.add(ReviewAnalysis(id='a', tenant_id='test', fingerprint='a', input_snapshot={'reviews': [{'id': 'r'}], 'raw': 'x' * 70000}, result_snapshot={}))
    db.commit()
    result = preview(db)
    assert result['state'] == 'insufficient' and result['counts'] is None and result['references'] == []
    assert 'analysis_shape_or_payload_unknown' in result['blockers']


def test_invalid_json_does_not_raise_or_transfer_source(db):
    review(db)
    db.add(ReviewAnalysis(id='a', tenant_id='test', fingerprint='a', input_snapshot={}, result_snapshot={}))
    db.commit()
    db.execute(text("UPDATE review_analyses SET input_snapshot = 'not valid JSON' WHERE id = 'a'"))
    db.commit()
    result = preview(db)
    assert result['state'] == 'insufficient' and result['counts'] is None
    assert 'analysis_shape_or_payload_unknown' in result['blockers']


def test_subgraph_without_idea_read_not_selected(db):
    review(db)
    db.add(ReviewAnalysis(id='a', tenant_id='test', fingerprint='a', input_snapshot={'reviews': [{'id': 'r'}]}, result_snapshot={}, created_at=NOW))
    db.commit()
    viewer = {'id': 'v', 'tenant_id': 'test', 'roles': ['viewer']}
    statements = []
    def observe(_, __, statement, *___):
        statements.append(statement)
    event.listen(db.bind, 'before_cursor_execute', observe)
    result = preview(db, user=viewer)
    event.remove(db.bind, 'before_cursor_execute', observe)
    assert 'related_idea_scope_not_authorized' in result['blockers']
    assert not any('FROM ideas' in sql or 'FROM review_idea_links' in sql for sql in statements)


def test_complete_source_byte_bound_and_zero_distinct(db):
    review(db)
    empty = preview(db)
    assert empty['counts']['review_analyses'] == 0
    db.add_all(ReviewAnalysis(id=f'a{n}', tenant_id='test', fingerprint=f'a{n}', input_snapshot={'reviews': [{'id': 'r'}], 'source': 'x' * 60000}, result_snapshot={}) for n in range(36))
    db.commit()
    capped = preview(db)
    assert capped['counts'] is None and capped['references'] == []
    assert 'analysis_source_bound_exceeded' in capped['blockers']


def test_conversation_immutable_copies_and_reference_limit(db):
    db.add(BuyerThread(id='t', tenant_id='test', sku_id='s', channel='WB', kind='question', source_id='opaque', source_ref='Test manual source', idempotency_key='k', request_hash='a' * 64, received_at=NOW, status='new', version=1, safety_flag=False, chain_hash='b' * 64, created_at=NOW))
    db.add(BuyerMessage(id='m', tenant_id='test', thread_id='t', direction='incoming', source_id='m', source_ref='Test source', text='PRIVATE', occurred_at=NOW, created_at=NOW))
    db.add(BuyerThreadEvent(id='e', tenant_id='test', thread_id='t', version=1, action='created', actor='private_actor', idempotency_key='e', request_hash='a' * 64, fingerprint='b' * 64, snapshot={'text': 'PRIVATE'}, created_at=NOW))
    db.commit()
    result = preview(db, resource='buyer_thread', identity='t')
    assert result['counts']['buyer_messages'] == 1 and result['counts']['buyer_thread_events'] == 1
    assert 'PRIVATE' not in json.dumps(result) and 'private_actor' not in json.dumps(result)
    db.add_all(BuyerMessage(id=f'm{n}', tenant_id='test', thread_id='t', direction='incoming', source_id=f'm{n}', source_ref='Test source', text='PRIVATE', occurred_at=NOW, created_at=NOW) for n in range(100))
    db.commit()
    result = preview(db, resource='buyer_thread', identity='t')
    assert result['counts'] is None and 'reference_bound_exceeded' in result['blockers']


def test_crm_graph_never_selects_amount_or_contact(db):
    db.add(Customer(id='c', tenant_id='test', name='PRIVATE', email='private@example.com', note='PRIVATE', created_at=NOW))
    db.add(Deal(id='d', tenant_id='test', customer_id='c', title='PRIVATE', amount=12345, owner_role='product_manager', expected_on=NOW.date(), created_at=NOW))
    db.add(CRMActivity(id='a', tenant_id='test', deal_id='d', kind='note', text='PRIVATE', actor='private', created_at=NOW))
    db.commit()
    statements = []
    def observe(_, __, statement, *___):
        statements.append(statement)
    event.listen(db.bind, 'before_cursor_execute', observe)
    result = preview(db, resource='crm_customer', identity='c', purpose='Manual test purpose', retention_days=30, authority_ref='Test declaration')
    event.remove(db.bind, 'before_cursor_execute', observe)
    assert not any('crm_deals.amount' in sql for sql in statements)
    assert result['counts']['crm_activities'] == 1
    assert result['declaration']['state'] == 'manually_declared_unverified'
    assert 'PRIVATE' not in json.dumps(result) and '12345' not in json.dumps(result)


def test_route_read_only_no_store_no_audit(db):
    review(db)
    app = FastAPI()
    app.include_router(domain.router)
    app.dependency_overrides[actor] = lambda: HEAD
    app.dependency_overrides[db_session] = lambda: db
    with TestClient(app) as client:
        result = client.post('/pii-lifecycle/preview', json={'resource': 'review', 'id': 'r'})
        assert result.status_code == 200 and result.headers['cache-control'] == 'no-store'
        assert client.delete('/pii-lifecycle/preview').status_code == 405
        assert client.post('/pii-lifecycle/preview', json={'resource': 'review', 'id': 'r', 'retention_days': True}).status_code == 422
    assert not db.new and not db.dirty and not db.deleted


def test_granted_crm_viewer_cannot_inventory_finance_task(db):
    from apps.api.services.access_policy import calculate
    viewer = {'id': 'v', 'tenant_id': 'test', 'roles': ['viewer']}
    viewer['_access_context'] = calculate(viewer, {'grants': ['crm.read'], 'brands': {'mode': 'all'}, 'categories': {'mode': 'all'}}, 1)
    db.add(Customer(id='c', tenant_id='test', name='PRIVATE', created_at=NOW))
    db.add(Deal(id='d', tenant_id='test', customer_id='c', title='PRIVATE', amount=1, owner_role='product_manager', expected_on=NOW.date(), created_at=NOW))
    db.add(CRMActivity(id='a', tenant_id='test', deal_id='d', kind='call', text='PRIVATE', actor='private', created_at=NOW))
    db.add(Task(id='financial-task', tenant_id='test', object_ref='a', source='crm_followup', role='finance', title='PRIVATE', due_at=NOW, created_at=NOW))
    db.commit()
    statements = []
    def observe(_, __, statement, *___):
        statements.append(statement)
    event.listen(db.bind, 'before_cursor_execute', observe)
    result = preview(db, resource='crm_customer', identity='c', user=viewer)
    event.remove(db.bind, 'before_cursor_execute', observe)
    assert result['counts']['tasks'] == 0
    assert 'financial-task' not in json.dumps(result)
    assert 'finance_task_scope_not_authorized_not_inspected' in result['unresolved_scopes']
    assert all('tasks.role !=' in sql for sql in statements if 'FROM tasks' in sql)


def test_native_analysis_membership_metadata_only(monkeypatch):
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.skip('Native TEST_DATABASE_URL not configured')
    admin = create_engine(url)
    schema = 'pii_preview_' + uuid4().hex
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine = create_engine(url, connect_args={'options': '-csearch_path=' + schema})
    try:
        Base.metadata.create_all(engine, tables=TABLES)
        monkeypatch.setattr(service, 'now', lambda: NOW)
        with Session(engine) as db:
            review(db)
            db.add(ReviewAnalysis(id='a', tenant_id='test', fingerprint='a', input_snapshot={'reviews': [{'id': 'r', 'text': 'PRIVATE'}]}, result_snapshot={}, created_at=NOW))
            db.commit()
            assert preview(db)['counts']['review_analyses'] == 1
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()
