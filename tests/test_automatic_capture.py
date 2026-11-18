from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
"""Standalone v59 proofs; no mounted worker, live data or real identities."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from dataclasses import asdict, replace
from decimal import Decimal
from importlib import import_module
import os
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text, event, MetaData
from sqlalchemy.orm import Session
from sqlalchemy.exc import DatabaseError
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from apps.api.models import Base, Task, SKU, Audit
from apps.api.calendar_models import BusinessCalendar
from apps.api.automatic_capture_models import CapturePolicy as Policy, CaptureConfiguration as Configuration, CaptureEvidence as Evidence
from apps.api.services import automatic_capture as service
from apps.api.domains import automatic_capture as domain
from apps.api.security import db_session, actor
from apps.api.monthly_adoption_models import MonthlySurveyEvidence
from apps.api.effort_models import TaskEffort
from apps.api.workspace_models import ContentCard, Idea, DesignProject, PurchaseOrder, Supplier, FinanceLine
from scripts.migration_templates.automatic_capture import install, remove

NOW = datetime(2026, 10, 1, 9, tzinfo=timezone.utc)
HEAD = {'id': 'synthetic-head', 'tenant_id': 'synthetic', 'roles': ['head']}
SOURCE_MODELS = (Task, TaskDependency, TaskMention, TaskTelegramDelivery, SKU, Audit, BusinessCalendar, MonthlySurveyEvidence, TaskEffort,
                 ContentCard, Idea, DesignProject, PurchaseOrder, Supplier, FinanceLine)


@pytest.fixture
def engine(tmp_path, monkeypatch):
    import_module('apps.api.main')  # Registers current source tables, no lifespan/live connection.
    result = create_engine('sqlite:///' + str(tmp_path / 'capture.db'))
    Base.metadata.create_all(result, tables=[model.__table__ for model in SOURCE_MODELS])
    with result.begin() as conn:
        install(conn)
    with Session(result) as db:
        db.add(BusinessCalendar(id='cal', tenant_id='synthetic', version=1, timezone='Europe/Moscow',
            workweek=[0, 1, 2, 3, 4], start_minute=540, end_minute=1080, overrides=[]))
        db.add(SKU(id='sku', tenant_id='synthetic', code='SYNTHETIC', name='Synthetic product', category='Test', price=10, cost=2, stock=0, status='draft'))
        db.commit()
    monkeypatch.setattr(service, 'now', lambda: NOW)
    yield result
    result.dispose()


def body(engine, role='buyer', **extra):
    with Session(engine) as db:
        calendar = service.calendar(db, 'synthetic')
    profile = service.profile(role)
    return service.Settings(**{**dict(version=0, kind='role_dashboard', profile_role=role, accepted_permissions=profile['permissions'],
        accepted_profile_hash=profile['profile_hash'], calendar_version=calendar['version'], calendar_hash=calendar['calendar_hash'],
        run_minute=0, source_note='Synthetic declared scope', idempotency_key=uuid4()), **extra})


def policy(engine, **extra):
    return service.save(engine, HEAD, body(engine, **extra))


def test_disabled_default_collects_no_domain_sources(engine, monkeypatch):
    row = policy(engine)
    monkeypatch.setattr(service, 'dashboard_source', lambda *_: pytest.fail('disabled policy collected sources'))
    assert service.capture_one(engine, row['id'], NOW) == {'state': 'disabled', 'captured': False}
    assert service.tick(engine, NOW)['attempted'] == 0
    with Session(engine) as db:
        assert db.scalar(select(Evidence.id)) is None


def test_period_dedup_survives_configuration_change_and_replay(engine):
    request = body(engine, enabled=True)
    created = service.save(engine, HEAD, request)
    assert service.save(engine, HEAD, request)['unchanged'] is True
    first = service.capture_one(engine, created['id'], NOW)
    changed = request.model_copy(update={'version': 1, 'source_note': 'Explicit corrected scope', 'idempotency_key': uuid4()})
    service.save(engine, HEAD, changed, created['id'])
    assert service.capture_one(engine, created['id'], NOW)['id'] == first['id']
    with Session(engine) as db:
        assert len(db.scalars(select(Evidence)).all()) == 1
        detail = service.evidence_exact(db, HEAD, first['id'])
        assert detail['policy_version'] == 1
        assert detail['snapshot']['personal_snapshot'] is False
        assert len(detail['snapshot']['source']['cards']) <= 6
        assert 'actions' not in detail['snapshot']['source']


def test_changed_original_uuid_body_and_stale_cas_rejected(engine):
    request = body(engine)
    created = service.save(engine, HEAD, request)
    with pytest.raises(HTTPException) as exc:
        service.save(engine, HEAD, request.model_copy(update={'source_note': 'Different manual source'}))
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException):
        service.save(engine, HEAD, request.model_copy(update={'idempotency_key': uuid4()}), created['id'])


@pytest.mark.parametrize('value', [True, 1.5, -1])
def test_strict_cas(engine, value):
    with pytest.raises(ValueError):
        service.Settings(**{**body(engine).model_dump(), 'version': value})


def test_profile_must_be_explicit_and_current(engine):
    request = body(engine)
    with pytest.raises(ValueError):
        service.Settings(**{**request.model_dump(), 'accepted_permissions': ['tasks.read']})
    with pytest.raises(ValueError):
        service.Settings(**{**request.model_dump(), 'accepted_profile_hash': 'a' * 64})


def test_saved_calendar_required_and_reconfirmation_blocks_collection(engine, monkeypatch):
    row = policy(engine, enabled=True)
    with Session(engine) as db:
        calendar = db.get(BusinessCalendar, 'cal')
        calendar.version = 2
        db.commit()
    monkeypatch.setattr(service, 'dashboard_source', lambda *_: pytest.fail('stale calendar collected sources'))
    assert service.capture_one(engine, row['id'], NOW)['state'] == 'calendar_reconfirmation_required'


def test_role_permission_changes_block_before_sources(engine, monkeypatch):
    row = policy(engine, enabled=True)
    changed = {**service.PERMISSIONS, 'buyer': service.PERMISSIONS['buyer'] | {'synthetic.new_permission'}}
    monkeypatch.setattr(service, 'PERMISSIONS', changed)
    monkeypatch.setattr(service, 'dashboard_source', lambda *_: pytest.fail('stale profile collected sources'))
    assert service.capture_one(engine, row['id'], NOW)['state'] == 'profile_reconfirmation_required'


def test_unknown_empty_cards_not_fake_zero_and_no_task_titles_query(engine):
    row = policy(engine, enabled=True)
    statements = []
    def listen(_, __, sql, *___):
        statements.append(sql.lower())
    event.listen(engine, 'before_cursor_execute', listen)
    try:
        captured = service.capture_one(engine, row['id'], NOW)
    finally:
        event.remove(engine, 'before_cursor_execute', listen)
    with Session(engine) as db:
        detail = service.evidence_exact(db, HEAD, captured['id'])
        assert detail['snapshot']['source']['cards'][0]['value'] is None
    assert not any('tasks.title' in sql or 'employees.' in sql for sql in statements)


def test_actual_task_zero_is_distinct_from_absent_source(engine):
    with Session(engine) as db:
        db.add(Task(id='task', tenant_id='synthetic', title='Private synthetic task title', role='buyer', status='done', type_code='test',
                    due_at=NOW, created_at=NOW, updated_at=NOW))
        db.commit()
    row = policy(engine, enabled=True)
    capture = service.capture_one(engine, row['id'], NOW)
    with Session(engine) as db:
        detail = service.evidence_exact(db, HEAD, capture['id'])
        assert detail['snapshot']['source']['cards'][0]['value'] == 0
        assert 'Private synthetic task title' not in service.canonical(detail)


def test_finance_acl_before_private_json_and_hash_sql(engine):
    row = policy(engine, role='finance', enabled=True)
    captured = service.capture_one(engine, row['id'], NOW)
    statements = []
    def listen(_, __, sql, *___):
        statements.append(sql.lower())
    event.listen(engine, 'before_cursor_execute', listen)
    try:
        with Session(engine) as db, pytest.raises(HTTPException) as exc:
            service.evidence_exact(db, {'id': 'other', 'tenant_id': 'synthetic', 'roles': ['buyer']}, captured['id'])
        assert exc.value.status_code == 403
    finally:
        event.remove(engine, 'before_cursor_execute', listen)
    assert not any('automatic_capture_evidence.snapshot' in sql or 'automatic_capture_evidence.source_hash' in sql for sql in statements)


def test_foreign_tenant_and_role_profiles_fail_closed(engine):
    row = policy(engine, enabled=True)
    with Session(engine) as db:
        with pytest.raises(HTTPException) as exc:
            service.own_policy(db, {**HEAD, 'tenant_id': 'foreign'}, row['id'])
        assert exc.value.status_code == 404
        with pytest.raises(HTTPException):
            service.own_policy(db, {**HEAD, 'roles': ['designer']}, row['id'])


def test_corrupt_current_configuration_binding_blocks(engine):
    row = policy(engine, enabled=True)
    with engine.begin() as conn:
        conn.execute(text('UPDATE automatic_capture_policies SET enabled=false'))
    # Disabled policy performs no source collection; current read exposes disagreement.
    with Session(engine) as db, pytest.raises(HTTPException):
        service.own_policy(db, HEAD, row['id'])


def test_audit_failure_rolls_back_capture_and_technical_attempt(engine, monkeypatch):
    row = policy(engine, enabled=True)
    def failed(*_):
        raise RuntimeError('Synthetic audit failure')
    monkeypatch.setattr(service, 'log', failed)
    with pytest.raises(RuntimeError):
        service.capture_one(engine, row['id'], NOW)
    with Session(engine) as db:
        assert db.scalar(select(Evidence.id)) is None
        assert db.get(Policy, row['id']).last_attempt_at is None


def test_one_poison_policy_does_not_suppress_other(engine, monkeypatch):
    bad = policy(engine, enabled=True)
    good = policy(engine, role='designer', enabled=True)
    original = service.dashboard_source
    def capture(db, user, instant):
        if user['roles'] == ['buyer']:
            raise RuntimeError('Synthetic poison')
        return original(db, user, instant)
    monkeypatch.setattr(service, 'dashboard_source', capture)
    assert service.tick(engine, NOW) == {'attempted': 2, 'captured': 1, 'failed': 1, 'external_writes': 0}
    with Session(engine) as db:
        assert db.get(Policy, bad['id']).last_attempt_at is not None
        assert db.scalar(select(Evidence.policy_id)) == good['id']


def monthly_body(engine):
    request = body(engine, role='head', enabled=True)
    return service.Settings(**{**request.model_dump(), 'kind': 'monthly_adoption', 'expected_roles': ['buyer'],
                               'role_scope_source': 'Synthetic company role declaration'})


def test_monthly_closed_business_month_unknown_surveys_and_no_backfill(engine):
    row = service.save(engine, HEAD, monthly_body(engine))
    captured = service.capture_one(engine, row['id'], NOW)
    with Session(engine) as db:
        detail = service.evidence_exact(db, HEAD, captured['id'])
        assert detail['business_period'] == '2026-09-01'
        assert detail['snapshot']['source']['frozen']['inputs']['norms'] == []
        assert detail['snapshot']['source']['frozen']['inputs']['surveys'] == []
        assert detail['snapshot']['source']['frozen']['inputs']['expected_roles'] == ['buyer']
        assert detail['snapshot']['company_accepted'] is False
    assert service.capture_one(engine, row['id'], datetime(2026, 11, 2, tzinfo=timezone.utc))['state'] == 'missed_monthly_run_no_backfill'


def test_local_business_day_and_run_minute(engine):
    row = policy(engine, enabled=True, run_minute=180)
    assert service.capture_one(engine, row['id'], datetime(2026, 10, 1, 9, tzinfo=timezone.utc))['captured'] is True
    later = service.capture_one(engine, row['id'], datetime(2026, 10, 1, 22, tzinfo=timezone.utc))
    assert later['state'] == 'not_due'  # Moscow next day 01:00, not configured 03:00.


def test_template_metadata_and_populated_downgrade_guards(engine):
    metadata = MetaData()
    for model in (Policy, Configuration, Evidence):
        model.__table__.to_metadata(metadata)
    def included(obj, name, kind, *_):
        table = name if kind == 'table' else getattr(getattr(obj, 'table', None), 'name', None)
        return table is None or table in metadata.tables
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn, opts={'include_object': included}), metadata) == []
    policy(engine)
    with pytest.raises(RuntimeError):
        with engine.begin() as conn:
            remove(conn)


def test_sql_evidence_guards_and_byte_cap(engine):
    row = policy(engine, enabled=True)
    service.capture_one(engine, row['id'], NOW)
    for table in ('automatic_capture_configurations', 'automatic_capture_evidence'):
        for sql in (f"UPDATE {table} SET snapshot='{{}}'", f'DELETE FROM {table}'):
            with pytest.raises(DatabaseError):
                with engine.begin() as conn:
                    conn.execute(text(sql))
    with pytest.raises(DatabaseError):
        with engine.begin() as conn:
            conn.execute(text("UPDATE automatic_capture_policies SET profile_role='designer'"))


def test_survey_corrections_verified_then_notes_removed_without_breaking_replay(engine):
    original = service.pure.SurveyEvidence('survey-one', 'synthetic-person', 'buyer', date(2026, 9, 1), 1, None,
        NOW, True, 4, Decimal('1.25'), 'Synthetic private source', note='Synthetic private free note')
    correction = replace(original, id='survey-two', revision=2, previous_hash=service.pure.evidence_hash(original),
                         usefulness=5, correction_reason='Synthetic private correction')
    with Session(engine) as db:
        for value in (original, correction):
            db.add(MonthlySurveyEvidence(id=value.id, tenant_id='synthetic', actor=value.actor_ref, role=value.role,
                business_month=value.business_month, timezone='Europe/Moscow', calendar_version=1, revision=value.revision,
                previous_hash=value.previous_hash, evidence_hash=service.pure.evidence_hash(value), request_hash='a'*64,
                idempotency_key=value.id, evidence=service.pure._primitive(asdict(value)), created_at=NOW))
        db.commit()
    row = service.save(engine, HEAD, monthly_body(engine))
    capture = service.capture_one(engine, row['id'], NOW)
    with Session(engine) as db:
        detail = service.evidence_exact(db, HEAD, capture['id'])
    encoded = service.canonical(detail)
    assert 'Synthetic private free note' not in encoded
    assert 'Synthetic private correction' not in encoded
    assert 'synthetic-person' not in encoded
    assert detail['snapshot']['source']['frozen']['result']['roles'][0]['respondents'] == 1
    assert detail['snapshot']['source']['frozen']['result']['roles'][0]['mean_usefulness'] == '5.00'


def test_oversized_survey_is_not_materialized_and_totals_unknown(engine):
    with Session(engine) as db:
        db.add(MonthlySurveyEvidence(id='oversized', tenant_id='synthetic', actor='synthetic', role='buyer',
            business_month=date(2026, 9, 1), timezone='Europe/Moscow', calendar_version=1, revision=1,
            previous_hash=None, evidence_hash='a'*64, request_hash='b'*64, idempotency_key='oversized',
            evidence={'private': 'x'*20000}, created_at=NOW))
        db.commit()
    row = service.save(engine, HEAD, monthly_body(engine))
    capture = service.capture_one(engine, row['id'], NOW)
    with Session(engine) as db:
        detail = service.evidence_exact(db, HEAD, capture['id'])
    frozen = detail['snapshot']['source']['frozen']
    assert frozen['result']['state'] == 'insufficient_data'
    assert frozen['result']['roles'][0]['respondents'] is None
    assert frozen['inputs']['surveys'] == []


def test_exact_replay_uses_frozen_sources_even_after_registered_state_changes(engine):
    row = service.save(engine, HEAD, monthly_body(engine))
    capture = service.capture_one(engine, row['id'], NOW)
    with Session(engine) as db:
        before = service.evidence_exact(db, HEAD, capture['id'])
        db.add(Task(id='new-task', tenant_id='synthetic', title='Later private title', role='head', status='done',
                    type_code='synthetic', due_at=NOW))
        db.commit()
    with Session(engine) as db:
        assert service.evidence_exact(db, HEAD, capture['id']) == before


def test_http_history_metadata_cursor_and_current_acl(engine):
    row = policy(engine, enabled=True)
    first = service.capture_one(engine, row['id'], NOW)
    service.capture_one(engine, row['id'], datetime(2026, 10, 2, 9, tzinfo=timezone.utc))
    app = FastAPI()
    app.state.engine = engine
    app.include_router(domain.router)
    user = dict(HEAD)
    app.dependency_overrides[actor] = lambda: user
    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[db_session] = session
    with TestClient(app) as client:
        url = '/automatic-capture/policies/' + row['id'] + '/history-page'
        page = client.get(url, params={'limit': 1})
        assert page.status_code == 200 and page.headers['cache-control'] == 'no-store'
        assert 'snapshot' not in page.json()['items'][0] and 'source_hash' not in page.json()['items'][0]
        second = client.get(url, params={'limit': 1, 'cursor': page.json()['next_cursor']})
        assert second.json()['items'][0]['id'] == first['id']
        user['roles'] = ['designer']
        assert client.get(url).status_code == 403


def test_finance_revocation_blocks_old_financial_profile_before_json(engine, monkeypatch):
    row = policy(engine, role='finance', enabled=True)
    capture = service.capture_one(engine, row['id'], NOW)
    changed = {**service.PERMISSIONS, 'finance': service.PERMISSIONS['finance'] - {'finance.read'}}
    monkeypatch.setattr(service, 'PERMISSIONS', changed)
    monkeypatch.setattr(service, 'permissions', lambda user: set().union(*(changed[r] for r in user['roles'])))
    with Session(engine) as db, pytest.raises(HTTPException) as exc:
        service.evidence_exact(db, {'id': 'synthetic-finance', 'tenant_id': 'synthetic', 'roles': ['finance']}, capture['id'])
    assert exc.value.status_code == 403


def test_financial_cards_exact_decimal_and_no_raw_rows_or_catalog_names(engine):
    with Session(engine) as db:
        for identity, article, amount in (('revenue', 'revenue', '10.13'), ('cost', 'cost', '-4.01')):
            db.add(FinanceLine(id=identity, tenant_id='synthetic', batch_id='synthetic-batch', source_id=identity,
                sku_id='sku', day=date(2026, 10, 1), channel='WB', account='Synthetic private cabinet label',
                article=article, amount=Decimal(amount), quantity=1, updated_at=NOW))
        db.commit()
    row = policy(engine, role='finance', enabled=True)
    capture = service.capture_one(engine, row['id'], NOW)
    with Session(engine) as db:
        snapshot = service.evidence_exact(db, HEAD, capture['id'])['snapshot']
    assert {c['code']: c['value'] for c in snapshot['source']['cards']}['profit'] == '6.12'
    assert 'Synthetic private cabinet label' not in service.canonical(snapshot)
    assert 'Synthetic product' not in service.canonical(snapshot)


def test_template_empty_roundtrip_does_not_create_or_drop_other_tables(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path / 'empty.db'))
    from sqlalchemy import inspect
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE existing_marker (id INTEGER PRIMARY KEY)'))
        install(conn)
        remove(conn)
        assert inspect(conn).get_table_names() == ['existing_marker']
        install(conn)
    engine.dispose()


def test_policy_audit_failure_rolls_back_configuration_chain(engine, monkeypatch):
    def fail(*_):
        raise RuntimeError('Synthetic configuration audit failure')
    monkeypatch.setattr(service, 'log', fail)
    with pytest.raises(RuntimeError):
        policy(engine)
    with Session(engine) as db:
        assert db.scalar(select(Policy.id)) is None
        assert db.scalar(select(Configuration.id)) is None


@pytest.mark.parametrize('mismatch', ['role', 'finance'])
def test_forged_historical_profile_classification_fails_closed(engine, mismatch):
    row = policy(engine, enabled=True)
    capture = service.capture_one(engine, row['id'], NOW)
    with Session(engine) as db:
        original = db.get(Evidence, capture['id'])
        snapshot = __import__('json').loads(service.canonical(original.snapshot))
        snapshot['business_period'] = '2026-10-03'
        if mismatch == 'role':
            snapshot['profile'] = service.profile('designer')
        else:
            snapshot['profile']['permissions'] = sorted(snapshot['profile']['permissions'] + ['finance.read'])
            snapshot['profile']['profile_hash'] = service.digest({'role': 'buyer', 'permissions': snapshot['profile']['permissions']})
        source_hash = service.digest({key: snapshot[key] for key in ('source', 'profile', 'calendar')})
        db.add(Evidence(id='forged', tenant_id='synthetic', policy_id=row['id'], kind='role_dashboard', profile_role='buyer',
                        requires_finance=False, business_period='2026-10-03', policy_version=1, source_hash=source_hash,
                        snapshot_hash=service.digest(snapshot), snapshot=snapshot, created_at=NOW))
        db.commit()
    with Session(engine) as db, pytest.raises(HTTPException) as exc:
        service.evidence_exact(db, {'id': 'synthetic-buyer', 'tenant_id': 'synthetic', 'roles': ['buyer']}, 'forged')
    assert exc.value.status_code == 409


def test_explicit_disabled_preview_does_not_capture_audit_or_advance_clock(engine):
    row = policy(engine)
    with Session(engine) as db:
        audit_ids = list(db.scalars(select(Audit.id)))
    result = service.preview(engine, HEAD, row['id'], NOW)
    assert result['manual_preview'] is True and result['immutable_capture'] is False
    assert result['enabled'] is False
    with Session(engine) as db:
        assert list(db.scalars(select(Audit.id))) == audit_ids
        assert db.scalar(select(Evidence.id)) is None
        assert db.get(Policy, row['id']).last_attempt_at is None


def test_preview_stale_calendar_never_selects_domain_sources(engine, monkeypatch):
    row = policy(engine)
    with Session(engine) as db:
        db.get(BusinessCalendar, 'cal').version = 2
        db.commit()
    monkeypatch.setattr(service, 'dashboard_source', lambda *_: pytest.fail('stale preview collected sources'))
    with pytest.raises(HTTPException) as exc:
        service.preview(engine, HEAD, row['id'], NOW)
    assert exc.value.status_code == 409


def test_configuration_history_exact_and_current_finance_acl(engine):
    row = policy(engine)
    with Session(engine) as db:
        evidence_id = db.scalar(select(Configuration.id))
        value = service.configuration_exact(db, HEAD, row['id'], evidence_id)
        assert value['immutable'] is True and value['version'] == 1
        with pytest.raises(HTTPException) as exc:
            service.configuration_exact(db, {**HEAD, 'roles': ['buyer']}, row['id'], evidence_id)
        assert exc.value.status_code == 403


def test_new_readonly_preview_and_configuration_history_http_contract(engine):
    row = policy(engine)
    app = FastAPI()
    app.state.engine = engine
    app.include_router(domain.router)
    user = dict(HEAD)
    app.dependency_overrides[actor] = lambda: user
    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[db_session] = session
    path = '/automatic-capture/policies/' + row['id']
    with TestClient(app) as client:
        metadata = client.get(path + '/configuration-history-page').json()
        assert len(metadata['items']) == 1 and 'configuration' not in metadata['items'][0]
        identity = metadata['items'][0]['id']
        detail = client.get(path + '/configuration-history/' + identity)
        assert detail.status_code == 200 and detail.json()['immutable'] is True
        assert detail.headers['cache-control'] == 'no-store'
        preview = client.post(path + '/preview')
        assert preview.status_code == 200 and preview.json()['manual_preview'] is True
        assert preview.json()['immutable_capture'] is False and preview.json()['enabled'] is False
        user['roles'] = ['buyer']
        assert client.get(path + '/configuration-history/' + identity).status_code == 403
        assert client.post(path + '/preview').status_code == 200  # Own role aggregate is readable.
    with Session(engine) as db:
        assert db.scalar(select(Evidence.id)) is None
        assert db.get(Policy, row['id']).last_attempt_at is None


@pytest.fixture
def native_engine(monkeypatch):
    raw = os.getenv('TEST_DATABASE_URL')
    if not raw:
        pytest.skip('Native TEST_DATABASE_URL not configured')
    import_module('apps.api.main')
    admin = create_engine(raw)
    schema = 'auto_capture_' + uuid4().hex
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA {schema}'))
    engine = create_engine(raw, connect_args={'options': '-csearch_path=' + schema})
    try:
        Base.metadata.create_all(engine, tables=[model.__table__ for model in SOURCE_MODELS])
        with engine.begin() as conn:
            install(conn)
        with Session(engine) as db:
            db.add(BusinessCalendar(id='cal', tenant_id='synthetic', version=1, timezone='Europe/Moscow', workweek=[0, 1, 2, 3, 4],
                                    start_minute=540, end_minute=1080, overrides=[]))
            db.commit()
        monkeypatch.setattr(service, 'now', lambda: NOW)
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin.dispose()


@pytest.mark.parametrize('kind', ['role_dashboard', 'monthly_adoption'])
def test_native_two_workers_capture_same_period_once(native_engine, kind):
    request = monthly_body(native_engine) if kind == 'monthly_adoption' else body(native_engine, enabled=True)
    row = service.save(native_engine, HEAD, request)
    barrier = Barrier(2)
    def work():
        barrier.wait(timeout=10)
        try:
            return service.capture_one(native_engine, row['id'], NOW)
        except HTTPException as error:
            assert error.status_code == 409
            return {'captured': False}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: work(), range(2)))
    assert sum(r['captured'] for r in results) == 1
    with Session(native_engine) as db:
        assert len(db.scalars(select(Evidence)).all()) == 1
    assert service.capture_one(native_engine, row['id'], NOW)['state'] == 'already_captured'


def test_native_sql_guards_and_audit_rollback(native_engine, monkeypatch):
    row = policy(native_engine, enabled=True)
    captured = service.capture_one(native_engine, row['id'], NOW)
    for sql in ("UPDATE automatic_capture_configurations SET snapshot='{}'", 'DELETE FROM automatic_capture_configurations',
                "UPDATE automatic_capture_evidence SET snapshot='{}'", 'DELETE FROM automatic_capture_evidence',
                "UPDATE automatic_capture_policies SET tenant_id='foreign'", 'DELETE FROM automatic_capture_policies'):
        with pytest.raises(DatabaseError):
            with native_engine.begin() as conn:
                conn.execute(text(sql))
    def failed(*_):
        raise RuntimeError('Synthetic audit rollback')
    monkeypatch.setattr(service, 'log', failed)
    with pytest.raises(RuntimeError):
        service.capture_one(native_engine, row['id'], datetime(2026, 10, 2, 9, tzinfo=timezone.utc))
    with Session(native_engine) as db:
        assert list(db.scalars(select(Evidence.id))) == [captured['id']]
