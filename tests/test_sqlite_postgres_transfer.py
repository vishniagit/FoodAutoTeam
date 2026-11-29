"""Actual data transfer, rollback and report-store proof in owned databases."""
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text

from apps.api.database import migrate
from apps.api.models import SKU, Audit, Task
from scripts.migrate_sqlite_to_postgres import execute
from tests.postgres_urls import disposable_postgres_url


@pytest.fixture
def candidate():
    raw = os.getenv('TEST_DATABASE_URL')
    if not raw: pytest.skip('Owned native PostgreSQL required')
    url = disposable_postgres_url(raw, transfer=True)
    name = 'slimteam_candidate_' + uuid4().hex
    admin = create_engine(url.set(database='postgres'), isolation_level='AUTOCOMMIT')
    with admin.connect() as db:
        db.execute(text('CREATE DATABASE "' + name + '"'))
    target = url.set(database=name)
    try: yield target
    finally:
        with admin.connect() as db:
            # Only this random, newly created database is ever removed.
            db.execute(text('DROP DATABASE "' + name + '" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'source.db'
    engine = create_engine('sqlite:///' + str(path))
    migrate(engine)
    with engine.begin() as db:
        db.execute(SKU.__table__.insert(), {'id': 'sku', 'tenant_id': 'one', 'code': 'Товар', 'name': 'Рис',
            'category': 'food', 'stock': 4, 'price': '1234.56', 'cost': '12.01', 'channels': [True, None, {'источник': 'данные'}]})
        db.execute(Audit.__table__.insert(), {'id': 'audit', 'tenant_id': 'one', 'actor': 'employee', 'action': 'checked',
            'detail': {'amount': '1234.56', 'nullable': None, 'source': 'https://example.com/путь'}})
        # Both JSON null and SQL NULL occur in the existing schema.
        db.execute(text("INSERT INTO oidc_sessions (token_hash,public_id,subject,tenant_id,roles,expires_at) VALUES ('token','public','subject','one','null','2030-01-01 00:00:00.000000')"))
    engine.dispose()
    return path


def test_full_transfer_preserves_values_and_immutable_history(candidate, source, tmp_path, monkeypatch):
    before = hashlib.sha256(source.read_bytes()).digest()
    report = execute(source, None, candidate, tmp_path / 'report.json')
    assert report['verified'] and report['tables']['skus']['rows'] == 1 and report['schema_drift'] == 0
    assert hashlib.sha256(source.read_bytes()).digest() == before
    engine = create_engine(candidate)
    try:
        with engine.connect() as db:
            row = db.execute(select(SKU.__table__)).mappings().one()
            assert str(row['price']) == '1234.56' and row['channels'][2]['источник'] == 'данные'
            assert db.scalar(text('SELECT roles::text FROM oidc_sessions')) == 'null'
        with pytest.raises(Exception, match='append-only'):
            with engine.begin() as db: db.execute(text("UPDATE audit SET action='rewritten'"))
        # Run the real reports service against this PostgreSQL schema. No
        # marketplace/network calls occur, and each tenant retains its scope.
        monkeypatch.setenv('MARKETPLACE_REPORTS_DATABASE_URL', candidate.render_as_string(hide_password=False))
        monkeypatch.setenv('WB_API_TOKEN', 'synthetic-test-account')
        from apps.api.services import marketplace_reports as reports
        from datetime import date
        day = date(2026, 10, 10)
        reports.save_report('one', 'wb', day, day, {'products': [{'sku': 's'}], 'total': '1234.56'})
        reports.save_report('one', 'wb', day, day, {'products': [{'sku': 's'}], 'total': '1234.57'})
        reports.save_product_names('one', 'wb', {'s': {'name': 'Рис', 'article': 'A'}})
        reports.set_cooldown('one', 'wb', 120)
        result = reports.read_reports('one', day, day)['sources'][0]
        assert result['report']['total'] == '1234.57' and result['report']['products'][0]['name'] == 'Рис'
        assert result['next_retry_at'] and reports.latest_report_period('one') == {'since': str(day), 'until': str(day)}
        assert reports.read_reports('other', day, day)['sources'][0]['report'] is None
    finally: engine.dispose()


def test_transfer_rolls_back_every_table_on_late_constraint_failure(candidate, source, tmp_path):
    sqlite = create_engine('sqlite:///' + str(source))
    with sqlite.begin() as db:
        db.execute(Task.__table__.insert(), {'id': 'invalid', 'tenant_id': 'one', 'title': 'x' * 201, 'role': 'buyer',
            'due_at': __import__('datetime').datetime(2030, 1, 1)})
    sqlite.dispose()
    with pytest.raises(Exception): execute(source, None, candidate, tmp_path / 'report.json')
    assert not (tmp_path / 'report.json').exists()
    engine = create_engine(candidate)
    try:
        with engine.connect() as db:
            assert db.scalar(text('SELECT count(*) FROM skus')) == db.scalar(text('SELECT count(*) FROM audit')) == 0
    finally: engine.dispose()


def test_transfer_refuses_business_database_and_existing_report(source, tmp_path):
    with pytest.raises(ValueError, match='candidate'):
        execute(source, None, 'postgresql+psycopg://localhost/slimteam', tmp_path / 'report.json')
    report = tmp_path / 'report.json'; report.write_text('{}')
    with pytest.raises(ValueError, match='new report'):
        execute(source, None, 'postgresql+psycopg://localhost/slimteam_candidate_test', report)
    assert report.read_text() == '{}'


@pytest.mark.parametrize('raw', [
    'postgresql+psycopg://nightly@/slimteam?host=/run/postgresql&port=5491',
    'postgresql+psycopg://nightly@/postgres?host=/run/postgresql&port=5491',
    'postgresql+psycopg://nightly@/postgres?host=/run/postgresql&port=5491&options=-csearch_path=public',
    'postgresql+psycopg://foodautoteam_test:synthetic@192.0.2.1:5491/postgres',
])
def test_disposable_database_fixture_rejects_unowned_addresses(raw, tmp_path, monkeypatch):
    monkeypatch.setenv('NIGHTLY_TEST_CLUSTER_DIR', str(tmp_path))
    with pytest.raises(ValueError):
        disposable_postgres_url(raw)


def test_weekly_signal_grouping_uses_same_period_on_postgresql(candidate):
    from datetime import date, timedelta
    from decimal import Decimal
    from sqlalchemy.orm import Session
    from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer, MarketplaceFact, MarketplaceJob
    from apps.api.services.workspace_signals import weekly_changes
    engine = create_engine(candidate)
    migrate(engine)
    today = date(2026, 10, 19)
    # WB has two provisional days after the last settled day.
    last_closed = today - timedelta(days=3)
    try:
        with Session(engine) as db:
            sku = SKU(tenant_id='test', code='A', name='Рис', category='food', stock=1, price=1, cost=1, channels=[])
            account = MarketplaceAccount(tenant_id='test', provider='wb', account_key='synthetic', label='WB', secret_ref='none')
            db.add_all([sku, account]); db.flush()
            db.add(MarketplaceOffer(tenant_id='test', account_id=account.id, external_sku='external',
                                    sku_id=sku.id, unit_factor=2, confirmed_by='operator'))
            db.add(MarketplaceJob(id='job', tenant_id='test', account_id=account.id, stream_id='synthetic', kind='sales',
                since=last_closed-timedelta(days=27), until=last_closed, status='done', next_attempt_at=__import__('datetime').datetime(2026, 10, 19)))
            for days, quantity in ((27, 30), (7, 30), (6, 5), (0, 4)):
                db.add(MarketplaceFact(tenant_id='test', account_id=account.id, kind='sales', source_id=str(days),
                    external_sku='external', day=last_closed-timedelta(days=days), category='sale', quantity=quantity, amount=1, raw={}, payload_hash='0' * 64, job_id='job'))
            db.flush()
            result = weekly_changes(db, 'test', [sku], today)[sku.id]
            # The previous 21 days become a weekly average; the latest seven
            # days remain a total, and both preserve the package factor.
            assert result['before'] == Decimal(40) and result['after'] == 18
            assert result['channels'] == [('wb', Decimal(40), 18)]
            assert (result['since'], result['until']) == (last_closed-timedelta(days=6), last_closed)
    finally: engine.dispose()
