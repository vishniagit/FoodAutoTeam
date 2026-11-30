"""Offline acceptance for payment identity, data maturity and WB daily history."""
import asyncio
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.connectors import marketplace_work as connector
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplaceStream as Stream
from apps.api.models import Audit
from apps.api.report_models import FactSKUDay
from apps.api.security import actor
from apps.api.services import anomalies, calc_settings, marketplace_work as work, product_pulse, sales_settlement, stream_health, wb_funnel_days, yandex_analytics
from apps.api.services.yandex_payments import LABELS
from test_platform_api_core import client, engine, offline, populated, user  # noqa: F401

ROOT = Path(__file__).resolve().parent
TODAY = date(2026, 11, 14)
AT = datetime(2026, 11, 14, 20, 50, tzinfo=timezone.utc)


def test_yandex_payments_replay_and_labels(engine):
    entry = dict(transactionDate='13.11.2026 18:27', bankOrderDate='14.11.2026', bankOrderId=235,
                 transactionId=None, shopSku='A', orderId=10, partnerId=24, bankSum=50, transactionSum=-2.5,
                 transactionType='Amount withheld', transactionSource='Payment for Market services',
                 paymentStatus='Will be withheld from buyer payments')
    with Session(engine) as db:
        account = Account(id='ym', tenant_id='pa1', provider='ym', account_key='primary', label='Яндекс Маркет', secret_ref='fixture')
        db.add(account)
        first = Job(id='pay1', tenant_id='pa1', account_id='ym', kind='payments', since=TODAY-timedelta(days=29), until=TODAY)
        yandex_analytics.capture(db, first, account, [{'_sheet': 'report_available'}, entry, dict(entry), {**entry, 'transactionId': 12}])
        db.commit()
        assert first.result['operations'] == 3 and first.result['available_reports'] == 1
        translated = {**entry, **{field: names[entry[field]] for field, names in LABELS.items()}}
        replay = Job(id='pay2', tenant_id='pa1', account_id='ym', kind='payments', since=first.since+timedelta(days=1), until=TODAY+timedelta(days=1))
        yandex_analytics.capture(db, replay, account, [translated, dict(translated)])
        db.commit()
        facts = list(db.scalars(select(Fact).order_by(Fact.source_id)))
        assert [f.source_id.rsplit(':', 1)[-1] for f in facts] == ['12', '1', '2']
        assert {f.category for f in facts} == {'Удержание'}
        assert {f.day for f in facts} == {date(2026, 11, 13)}
        assert sum(f.amount for f in facts) == Decimal('-7.50')


def test_market_payment_sample_and_overlapping_windows(engine):
    sample = ROOT.parent / '.mp-data/ym_payments_sample.json'
    if not sample.is_file():
        pytest.skip('Образец приёмки предоставляется отдельно от репозитория')
    rows = json.loads(sample.read_text())
    with Session(engine) as db:
        account = Account(id='ym', tenant_id='pa1', provider='ym', account_key='primary', label='Яндекс Маркет', secret_ref='fixture')
        db.add(account)
        for offset, entries in [(0, rows), (0, list(reversed(rows))), (1, rows)]:
            job = Job(id='payments', tenant_id='pa1', account_id='ym', kind='payments',
                      since=date(2026, 10, 3)+timedelta(days=offset), until=date(2026, 11, 1)+timedelta(days=offset))
            yandex_analytics.capture(db, job, account, entries)
            db.commit()
            assert job.result['available_reports'] == 1 and job.result['operations'] == 37
        facts = list(db.scalars(select(Fact).where(Fact.kind == 'payments')))
    assert len(facts) == 37 and all(f.revision == 1 for f in facts)
    expected, actual = defaultdict(Decimal), defaultdict(Decimal)
    for row in rows[1:]:
        assert all(row[field] in LABELS[field] for field in LABELS)
        expected[LABELS['transactionType'][row['transactionType']]] += Decimal(str(row['transactionSum']))
    for fact in facts:
        actual[fact.category] += fact.amount
    assert actual == expected


def test_wb_funnel_batches_and_replaces_day(client, engine, populated, monkeypatch):
    monkeypatch.setattr(product_pulse, 'today', lambda: TODAY)
    rows = json.loads((ROOT / 'fixtures/mp2_wb_funnel_days.json').read_text())
    start, end = TODAY-timedelta(days=7), TODAY-timedelta(days=1)
    request = AsyncMock(side_effect=[rows, []])
    token_modes = [True, False]
    monkeypatch.setattr(connector, 'basic_wb_token', lambda: token_modes.pop(0))
    assert connector.request_interval('wb', 'funnel_days') == 1801
    assert connector.request_interval('wb', 'funnel_days') == 21
    assert connector.WB_FUNNEL_DAYS.path == '/api/analytics/v3/sales-funnel/products/history'
    ids = list(range(1, 22))
    upstream = type('Client', (), {'request': staticmethod(request)})()
    empty = {'ids': [], 'offset': 0}
    assert asyncio.run(connector.fetch_page('wb', 'funnel_days', start, end, empty, client=upstream)) == ([], empty, True)
    request.assert_not_awaited()
    first, checkpoint, done = asyncio.run(connector.fetch_page('wb', 'funnel_days', start, end, {'ids': ids}, client=upstream))
    assert not done and checkpoint == {'ids': ids, 'offset': 20}
    assert request.call_args.args[1] == {'selectedPeriod': {'start': str(start), 'end': str(end)}, 'nmIds': ids[:20],
                                         'skipDeletedNm': True, 'aggregationLevel': 'day'}
    assert asyncio.run(connector.fetch_page('wb', 'funnel_days', start, end, checkpoint, client=upstream))[2]
    assert request.call_args.args[1]['nmIds'] == [21]
    with Session(engine) as db:
        job = Job(id='funnel-job', tenant_id='pa1', account_id='wb', kind='funnel_days', since=start, until=end)
        assert wb_funnel_days.prepare(db, job, TODAY)['ids'] == [1]
        wb_funnel_days.capture(db, job, first)
        db.commit()
        first[0]['history'][1].update(orderCount=6, orderSum=1200)
        wb_funnel_days.capture(db, job, first)
        db.commit()
        facts = list(db.scalars(select(Fact).where(Fact.kind == 'funnel_day').order_by(Fact.day)))
        assert [(f.source_id, f.quantity, f.amount) for f in facts] == [('1:2026-11-12', 8, 1600), ('1:2026-11-13', 6, 1200)]
    response = client.get('/v3/sales/funnel?aggregation=day&provider=wb')
    assert response.status_code == 200, response.text
    assert len(response.json()['daily']) == 2
    assert response.json()['daily'][0]['metrics']['openCount']['value'] == '100'
    pulse = client.get('/v3/products/sku/pulse')
    assert pulse.status_code == 200, pulse.text
    last = next(row for row in pulse.json()['daily'] if row['provider'] == 'wb' and row['day'] == str(end))
    assert last['metrics']['funnel_orders'] == '6' and last['provisional']
    assert client.get('/v3/sales/funnel?aggregation=day&period=2026-10').json()['daily'] == []
    client.app.dependency_overrides[actor] = lambda: user('designer')
    assert client.get('/v3/sales/funnel?aggregation=day').status_code == 403


def test_stream_badges_match_and_wait_is_neutral_until_two_intervals(client, engine, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'pa1')
    monkeypatch.setattr(stream_health, 'now', lambda: AT)
    monkeypatch.setattr(stream_health, 'basic_wb_token', lambda: True)
    monkeypatch.setattr(work, 'configured', lambda provider: provider == 'wb')
    monkeypatch.setattr(work, 'account_key', lambda provider: 'primary')
    retry = AT+timedelta(minutes=24)
    with Session(engine) as db:
        db.add(Account(id='wb', tenant_id='pa1', provider='wb', account_key='primary', label='WB', secret_ref='fixture'))
        db.add_all([
            Stream(id='finance', tenant_id='pa1', account_id='wb', kind='finance', enabled=True, interval_minutes=1440,
                   last_success_at=AT-timedelta(days=1), next_request_at=retry),
            Stream(id='payments', tenant_id='pa1', account_id='wb', kind='payments', enabled=False, interval_minutes=1440),
            Stream(id='catalog', tenant_id='pa1', account_id='wb', kind='catalog', enabled=False, interval_minutes=1440),
        ])
        db.add(Job(tenant_id='pa1', account_id='wb', stream_id='finance', kind='finance', status='retry', since=TODAY,
                   until=TODAY, next_attempt_at=retry, result={'failure_kind': 'rate_limit'}, error='Площадка ограничила запросы'))
        db.commit()
    for path, rows in [('/v3/settings/integrations', lambda data: data['streams']),
                       ('/v3/settings/streams', lambda data: data['accounts'][0]['streams'])]:
        response = client.get(path)
        assert response.status_code == 200, response.text
        streams = {row['kind']: row for row in rows(response.json())}
        finance = streams['finance']
        # A regular wait within two intervals of the last success: the stream works.
        assert finance['state'] == 'ok' and finance['error'] is None and not finance['stale']
        assert '2 запроса в сутки' in finance['reason']
        assert streams['payments']['state'] == 'unsupported' and 'финансового отчёта' in streams['payments']['reason']
        assert streams['catalog']['state'] == 'unchecked'
    assert stream_health.local_retry(retry, AT) == '15.11.2026 в 00:14'
    with Session(engine) as db:
        db.get(Stream, 'finance').last_success_at = AT-timedelta(days=2, seconds=1)
        db.commit()
    finance = next(r for r in client.get('/v3/settings/integrations').json()['streams'] if r['kind'] == 'finance')
    assert finance['state'] == 'rate_limit' and finance['stale']


def test_wb_daily_stream_schedules_only_after_enabling_and_publishes_atomically(engine, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'pa1')
    monkeypatch.setattr(work, 'configured', lambda provider: provider == 'wb')
    monkeypatch.setattr(work.legacy, 'today', lambda: TODAY)
    rows = json.loads((ROOT / 'fixtures/mp2_wb_funnel_days.json').read_text())
    with Session(engine) as db:
        wb = next(a for a in work.ensure_accounts(db, 'pa1') if a.provider == 'wb')
        stream = db.scalar(select(Stream).where(Stream.account_id == wb.id, Stream.kind == 'funnel_days'))
        assert not stream.enabled and stream.interval_minutes == 1440
        db.add_all([Offer(tenant_id='pa1', account_id=wb.id, external_sku='1'),
                    Fact(tenant_id='pa1', account_id=wb.id, external_sku='1', kind='stocks', category='quantity',
                         source_id='on-hand', day=TODAY, quantity=1, raw={}, payload_hash='h', job_id='stock')])
        db.commit()
        assert work.claim_job(engine) is None
        stream.enabled = True
        db.commit()
    lease = work.claim_job(engine)
    assert lease and lease['kind'] == 'funnel_days' and lease['checkpoint']['ids'] == [1]
    assert (lease['since'], lease['until']) == (TODAY-timedelta(days=7), TODAY-timedelta(days=1))
    fetch = AsyncMock(return_value=(rows, {'ids': [1], 'offset': 1}, True))
    monkeypatch.setattr(work, 'fetch_page', fetch)
    assert asyncio.run(work.process_one(engine, lease))
    with Session(engine) as db:
        assert db.get(Job, lease['id']).status == 'done'
        assert len(list(db.scalars(select(Fact).where(Fact.kind == 'funnel_day')))) == 2
        event = db.scalar(select(Audit).where(Audit.action == 'marketplace.capture_applied'))
        assert event.detail['facts'] == 2 and event.detail['job_id'] == lease['id']


def test_incomplete_days_keep_values_and_hide_sales_anomalies(client, engine, populated, monkeypatch):
    monkeypatch.setattr(sales_settlement, 'today', lambda: TODAY)
    monkeypatch.setattr(anomalies, 'today', lambda: TODAY)
    target = TODAY-timedelta(days=1)
    with Session(engine) as db:
        rows = db.scalars(select(FactSKUDay).where(FactSKUDay.provider == 'wb', FactSKUDay.sku_id == 'sku'))
        for row in rows:
            row.units = 0 if row.day == target else 8+row.day.day%2
        db.commit()
    query = f'/v3/sales/overview?provider=wb&period={target}:{target}'
    point = client.get(query).json()['daily'][0]
    assert point['provisional'] and Decimal(point['metrics']['units']['value']) == 0
    with Session(engine) as db:
        assert not [row for row in anomalies.calculate(db, user())['items'] if row['day'] == str(target)]
        calc_settings.update(db, user(), 0, {'sync.settle_days': 0})
    complete = client.get(query).json()['daily'][0]
    assert not complete['provisional'] and complete['metrics']['units']['value'] == point['metrics']['units']['value']
    with Session(engine) as db:
        assert any(row['day'] == str(target) and row['kind'] == 'sales' for row in anomalies.calculate(db, user())['items'])


def test_cron_enable_keeps_opt_in_and_person_disabled_streams_off(engine, monkeypatch):
    from apps.worker import marketplace_cron
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'pa1')
    monkeypatch.setattr(marketplace_cron, 'configured', lambda provider: provider == 'wb')
    monkeypatch.setattr(work, 'account_key', lambda provider: 'primary')
    with Session(engine) as db:
        work.ensure_accounts(db, 'pa1')
        streams = {s.kind: s for s in db.scalars(select(Stream).where(Stream.tenant_id == 'pa1'))
                   if db.get(Account, s.account_id).provider == 'wb'}
        streams['catalog'].enabled, streams['catalog'].version = False, 3
        db.commit()
    marketplace_cron.enable_schedules(engine)
    with Session(engine) as db:
        state = {s.kind: s.enabled for s in db.scalars(select(Stream).where(Stream.tenant_id == 'pa1'))
                 if db.get(Account, s.account_id).provider == 'wb'}
    assert state['search_queries'] is False and state['catalog'] is False and state['orders'] is True
