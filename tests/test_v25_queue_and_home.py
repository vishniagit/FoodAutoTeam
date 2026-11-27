"""V25: «Мой день» profit reason, ad spend of the week, the plain-words background queue and its bell notice."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_platform_api_core import client, engine, populated, offline, user  # noqa: F401

from apps.api.ai_job_models import AIJob
from apps.api.ai_table_models import AICellRun, AITable
from apps.api.main import app
from apps.api.models import now
from apps.api.opex_models import OpexEntry
from apps.api.report_models import FactSKUDay
from apps.api.security import actor
from apps.api.services import platform_jobs


def test_week_ad_spend_sums_marketplaces_and_journal(client, populated, engine):
    with Session(engine) as db:
        db.execute(update(FactSKUDay).where(FactSKUDay.provider == 'ozon', FactSKUDay.grain == 'offer').values(ads=Decimal('10.00')))
        db.add(OpexEntry(tenant_id='pa1', day=date(2026, 11, 12), amount=Decimal('1000'), category='Реклама', category_code='ads',
                         direction='out', created_by='person', counterparty='Блогер'))
        db.add(OpexEntry(tenant_id='pa1', day=date(2026, 11, 12), amount=Decimal('500'), category='Реклама', category_code='ads',
                         direction='out', created_by='person', planned=True))
        db.commit()
    spend = client.get('/v3/marketing/week').json()['spend']
    assert (spend['since'], spend['until']) == ('2026-11-07', '2026-11-13')
    sources = {s['key']: s for s in spend['sources']}
    assert Decimal(sources['wb']['amount']) == 25  # WB ads statistics
    assert Decimal(sources['ozon']['amount']) == 70  # Ozon finance charges, 7 days × 10
    assert Decimal(sources['journal']['amount']) == 1000  # planned payments are not spend
    assert Decimal(spend['total']) == 1095 and Decimal(spend['previous_total']) == 70
    assert Decimal(spend['change_pct']) == Decimal('1464.3')
    assert spend['drr'] is not None and spend['reason'] is None
    # Without money access the block explains instead of showing amounts.
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    hidden = client.get('/v3/marketing/week').json()['spend']
    assert hidden['total'] is None and hidden['sources'] == [] and 'Нет доступа' in hidden['reason']


def test_myday_profit_says_why_it_is_preliminary(client, populated):
    pnl = client.get('/v3/myday').json()['pnl']
    assert pnl['month'] == '2026-10'
    assert pnl['preliminary_reason'] and pnl['preliminary_reason'].startswith('Месяц не закрыт')


def _jobs(engine):
    with Session(engine) as db:
        db.add(AITable(id='table', tenant_id='pa1', name='Товары', owner='person'))
        for index in range(5):
            db.add(AICellRun(tenant_id='pa1', table_id='table', row_id=f'row{index}', column_id='col', batch_id='batch',
                             prompt_hash='h', snapshot={}, requested_by='person'))
        rows = [('summary', 'day_summary', 'day', '2026-11-13', 'running', None),
                ('table-job', 'table_ai_cell', 'table_batch', 'batch', 'queued', None),
                ('broken', 'report_summary', 'report', 'gone:1', 'failed', 'Traceback: KeyError foo'),
                ('stranger', 'day_summary', 'day', '2026-11-13', 'running', None)]
        for identity, code, kind, subject, status, error in rows:
            db.add(AIJob(id=identity, tenant_id='pa1', task_code=code, subject_type=kind, subject_id=subject,
                         requested_by='someone-else' if identity == 'stranger' else 'person', roles=['head'],
                         idempotency_key='k-' + identity, status=status, error=error,
                         lease_until=now() + timedelta(minutes=9) if status == 'running' else None,
                         finished_at=now() if status == 'failed' else None))
        db.commit()


def test_queue_names_each_job_and_counts_active_only(client, populated, engine):
    _jobs(engine)
    data = client.get('/v3/jobs').json()
    items = {i['id']: i for i in data['items']}
    assert 'stranger' not in items  # another person's job stays private
    assert items['summary']['label'] == 'ИИ пишет сводку дня' and items['summary']['status'] == 'running'
    assert items['summary']['started_at'] and items['summary']['href'] is None and items['summary']['page'] == '/home'
    assert items['table-job']['label'] == 'ИИ размечает 5 строк в таблице «Товары»'
    assert items['table-job']['page'] == '/tables/table'
    failed = items['broken']
    assert failed['status'] == 'failed' and 'Traceback' not in failed['error'] and 'попробуйте' in failed['error']
    assert failed['notice_id'] == platform_jobs.notice_id('broken')
    sync = items['catalog-job']
    assert sync['label'] == 'Загрузка каталога WB' and sync['status'] == 'done' and sync['href'] == '/products'
    assert data['active'] == 2
    assert [i['status'] for i in data['items']][:2] == ['running', 'queued']


def test_r24_jobs_market_research_table_refresh_and_1c_receipts(client, populated, engine):
    from apps.api.warehouse_stock_models import OnecStockAttempt
    from apps.api.workspace_models import Idea
    stamp = now().isoformat()
    with Session(engine) as db:
        db.add(Idea(id="idea", tenant_id="pa1", title="Протеиновые чипсы", concept="", price=Decimal(300), cost=Decimal(90),
                    fees_pct=Decimal(30), min_margin_pct=Decimal(20), components={}))
        db.add(AIJob(id='market', tenant_id='pa1', task_code='idea_market_research', subject_type='idea', subject_id='idea',
                     requested_by='person', roles=['head'], idempotency_key='k-market', status='running',
                     lease_until=now() + timedelta(minutes=20)))
        db.add(AITable(id='reviews-table', tenant_id='pa1', name='Отзывы · темы', owner='person',
                       binding={'target': 'source_sync', 'source': 'reviews', 'source_title': 'Отзывы', 'last_synced_at': stamp,
                                'last_result': {'added': 3, 'updated': 1}, 'last_error': None}))
        db.add(OnecStockAttempt(tenant_id='pa1', status=200, code='accepted', reason='Принято', row_count=42))
        db.add(OnecStockAttempt(tenant_id='pa1', status=422, code='bad_rows', reason='В файле нет колонки «Количество»'))
        db.commit()
    items = {(i['code'], i['status']): i for i in client.get('/v3/jobs').json()['items']}
    market = items[('idea_market_research', 'running')]
    assert market['label'] == 'ИИ исследует рынок для идеи «Протеиновые чипсы»'
    assert market['page'] == '/new-products?kind=idea&selected=idea' and market['started_at']
    refresh = items[('table.refresh', 'done')]
    assert refresh['href'] == '/tables/reviews-table' and '+3 строки' in refresh['result_title']
    assert items[('onec.stock', 'done')]['result_title'].endswith('42 строки')
    assert items[('onec.stock', 'failed')]['error'] == 'В файле нет колонки «Количество»'


def test_sync_labels_and_reasons():
    assert platform_jobs.sync_label('orders', 'ym') == ('Загрузка заказов Я.Маркета', '/sales')
    assert 'Интеграции' in platform_jobs.human_error('HTTP 401 Unauthorized', sync=True)
    assert 'частоту' in platform_jobs.human_error('429 Too Many Requests', sync=True)
    assert platform_jobs.human_error('Отчёт изменился после запроса ИИ-вывода') == 'Отчёт изменился после запроса ИИ-вывода'


def test_finished_job_rings_the_bell_of_its_owner_only(client, populated, engine):
    _jobs(engine)
    with Session(engine) as db:
        job = db.get(AIJob, 'summary')
        job.status, job.finished_at, job.lease_until = 'done', now(), None
        platform_jobs.notify(db, job)
        table = db.get(AIJob, 'table-job')
        table.status = 'done'
        assert platform_jobs.notify(db, table) is not None  # the table's last batch
        db.commit()
    inbox = client.get('/notifications/inbox?state=unread&category=events').json()['items']
    mine = {i['id']: i for i in inbox}
    notice = mine[platform_jobs.notice_id('summary')]
    assert notice['title'] == 'Сводка дня: готово' and notice['href'] == '/home'
    assert notice['action_label'] == 'Открыть результат' and notice['status_label'] == 'Готово'
    assert mine[platform_jobs.notice_id('table-job')]['href'] == '/tables/table'
    # The page that shows the result marks it read; the bell then stays quiet.
    read = client.post('/notifications/inbox/read', json={'items': [{'id': notice['id'], 'seen_event_count': 1}]})
    assert read.status_code == 200, read.text
    after = client.get('/notifications/inbox?state=unread').json()['items']
    assert notice['id'] not in {i['id'] for i in after}
    app.dependency_overrides[actor] = lambda: user('head', identity='someone-else')
    assert all(i['kind'] != 'ai.job' for i in client.get('/notifications/inbox?state=all').json()['items'])


def test_system_jobs_do_not_ring(engine):
    with Session(engine) as db:
        job = AIJob(id='system', tenant_id='pa1', task_code='day_summary', subject_type='day', subject_id='d', requested_by='person',
                    roles=[], idempotency_key='system:1', status='done')
        assert platform_jobs.notify(db, job) is None


def test_health_names_failing_marketplace_loads(client, populated, engine):
    from apps.api.marketplace_work_models import MarketplaceStream
    with Session(engine) as db:
        db.add(MarketplaceStream(tenant_id='pa1', account_id='ym', kind='orders', enabled=True, interval_minutes=120,
                                 error='HTTP 420 Enhance Your Calm'))
        db.add(MarketplaceStream(tenant_id='pa1', account_id='wb', kind='stocks', enabled=False, interval_minutes=60, error='old'))
        db.commit()
    rows = {r['provider']: r for r in client.get('/v3/health').json()['marketplaces']}
    assert rows['ym']['failing'] == ['заказов'] and rows['wb']['failing'] == []


def test_editor_thumbnails_saved_image_then_wb_then_ozon(client, populated, engine):
    """R25: the editor picker shows a real photo: saved image → WB card photo → Ozon photo → none."""
    from datetime import date as day
    from apps.api.models import Audit, SKU
    from apps.api.workspace_models import DesignAsset
    from apps.api.marketplace_work_models import MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplacePage as Page
    from apps.api.services.platform_editor import product_photos
    wb = 'https://basket-01.wbbasket.ru/vol1/part1/1/images/c246x328/1.webp'
    ozon = 'https://cdn1.ozone.ru/s3/multimedia-1/6000000001.jpg'
    with Session(engine) as db:
        for identity in ('saved', 'ozon-only', 'nothing'):
            db.add(SKU(id=identity, tenant_id='pa1', code=identity, name='Товар ' + identity, category='Еда', stock=1, price=1, cost=1, status='active'))
        db.add(Offer(id='o-saved', tenant_id='pa1', account_id='wb', external_sku='3', sku_id='saved', unit_factor=1, confirmed_by='person'))
        db.add(Offer(id='o-ozon', tenant_id='pa1', account_id='ozon', external_sku='77', sku_id='ozon-only', unit_factor=1, confirmed_by='person'))
        # Source pages are append-only: a newer catalog load replaces the fixture's one.
        db.add(Job(id='wb-cat', tenant_id='pa1', account_id='wb', stream_id='wb-catalog', kind='catalog', status='done',
                   since=day(2026, 11, 13), until=day(2026, 11, 13), next_attempt_at=now(), updated_at=now() + timedelta(minutes=5)))
        db.add(Page(tenant_id='pa1', job_id='wb-cat', number=1, request_cursor={}, next_cursor={}, payload_hash='h', payload=[{'nmID': 1, 'title': 'Карточка WB', 'photos': [{'c246x328': wb}]},
                        {'nmID': 3, 'title': 'С сохранённым', 'photos': [{'c246x328': wb}]},
                        {'nmID': 2, 'title': 'Чужой CDN', 'photos': [{'c246x328': 'https://evil.example/1.jpg'}]}]))
        db.add(Job(id='ozon-cat', tenant_id='pa1', account_id='ozon', stream_id='ozon-catalog', kind='catalog', status='done',
                   since=day(2026, 11, 13), until=day(2026, 11, 13), next_attempt_at=now()))
        db.add(Page(tenant_id='pa1', job_id='ozon-cat', number=1, request_cursor={}, next_cursor={}, payload_hash='h',
                    payload=[{'id': 5, 'sku': 77, 'offer_id': 'ozon-only', 'name': 'Ozon', 'primary_image': [ozon]},
                             {'id': 5, 'attributes': []}]))
        db.add(DesignAsset(id='asset', tenant_id='pa1', sku_id='saved', name='Фото', kind='image', rights='own', data=b'x',
                           width=1, height=1, sha256='0' * 64, creator='person'))
        db.add(Audit(tenant_id='pa1', actor='person', action='editor.image_saved', detail={'asset_id': 'asset'}))
        db.commit()
        photos = product_photos(db, 'pa1', ['sku', 'saved', 'ozon-only', 'nothing', 'empty'])
    assert photos['saved'] == '/api/v3/editor/assets/asset/image'  # a saved image wins over the WB photo
    assert photos['sku'] == wb and photos['ozon-only'] == ozon
    assert 'nothing' not in photos and 'empty' not in photos  # a foreign CDN never reaches the page


@pytest.mark.parametrize(('current', 'expected'), [
    ('2026-11-27T12:00:00+03:00', '12:24'),
    ('2026-11-27T23:50:00+03:00', '28.11.2026 в 00:14'),
])
def test_sync_job_waiting_for_the_request_limit_says_until_when(client, populated, engine, monkeypatch, current, expected):
    """Prod 26.11: WB reviews sat «В очереди · 20 мин» while waiting for the 12-minute feedbacks limit."""
    from apps.api.marketplace_work_models import MarketplaceJob as Job, MarketplaceStream as Stream
    at = datetime.fromisoformat(current).astimezone(timezone.utc)
    monkeypatch.setattr(platform_jobs, 'now', lambda: at)
    resume = at + timedelta(minutes=24)
    with Session(engine) as db:
        stream = db.scalar(select(Stream).where(Stream.tenant_id == 'pa1', Stream.account_id == 'wb', Stream.kind == 'questions'))
        if stream is None:
            stream = Stream(id='wb-questions-limit', tenant_id='pa1', account_id='wb', kind='questions', enabled=True, interval_minutes=60)
            db.add(stream)
        stream.next_request_at = resume
        db.add(Job(id='wb-rev-wait', tenant_id='pa1', account_id='wb', stream_id=stream.id, kind='reviews', status='queued',
                   since=date(2026, 11, 1), until=date(2026, 11, 26), next_attempt_at=at - timedelta(minutes=1)))
        db.commit()
    item = next(i for i in client.get('/v3/jobs').json()['items'] if i['id'] == 'wb-rev-wait')
    assert item['status'] == 'queued'
    assert item['note'] == f"Ждёт лимита запросов WB, продолжит в {expected}"
