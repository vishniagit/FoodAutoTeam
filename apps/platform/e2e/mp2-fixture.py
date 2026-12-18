"""Disposable MP2 browser stand with synthetic captures and no outgoing connections."""
import json
import os
import socket
import sys
from datetime import timedelta
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
ROOT = Path(os.environ['TMPDIR']).resolve()
if ROOT.parent != Path('/tmp') or not ROOT.name.startswith('codex-MP2-') or (ROOT / 'stand.sqlite').exists():
    raise SystemExit('Стенду MP2 требуется новый каталог /tmp/codex-MP2-*')
TENANT = 'mp2-stand'
os.environ.update(DATABASE_URL=f'sqlite:///{ROOT}/stand.sqlite', WEB_ORIGIN='http://127.0.0.1:13290',
                  MARKETPLACE_TENANT_ID=TENANT, PLATFORM_MODE='true', DEMO_MODE='false', LOCAL_AUTH_ENABLED='true',
                  COOKIE_SECURE='false', AI_PROVIDER='none', TELEGRAM_REPORT_MENU_ENABLED='false',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', WB_API_TOKEN='fixture.eyJhY2MiOjF9.fixture',
                  OZON_CLIENT_ID='fixture', OZON_API_KEY='fixture', OZON_PERFORMANCE_CLIENT_ID='',
                  OZON_PERFORMANCE_CLIENT_SECRET='', YANDEX_API_TOKEN='fixture', YANDEX_BUSINESS_ID='123')


def offline(*args, **kwargs):
    raise AssertionError('Стенд MP2 не выполняет запросы к внешним сервисам')


socket.socket.connect = offline
socket.socket.connect_ex = offline
socket.create_connection = offline

import uvicorn
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from apps.api.database import migrate
from apps.api.finance_source_models import FinancialLinkedSource
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplaceStream as Stream
from apps.api.models import SKU, now
from apps.api.platform_models import PlatformUserPrefs
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.report_models import BITS, FACT_METRICS, FactSKUDay
from apps.api.services import insight_analyses, insights_v3, marketplace_work as work, platform_snapshots, wb_funnel_days, yandex_analytics
from apps.api.services.local_auth import hash_password
from apps.api.warehouse_stock_models import WarehouseStockSnapshot
from apps.api.workspace_models import Employee


def seed(db):
    author = 'local:mp2-head'
    sections = ('shell', 'home', 'settings', 'sales', 'products', 'finance', 'insights')
    db.add_all([LocalAccount(id='mp2-head', tenant_id=TENANT, login='mp2-head', roles=['head'],
                             password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])),
                Employee(tenant_id=TENANT, subject=author, name='Руководитель стенда', roles=['head']),
                PlatformUserPrefs(tenant_id=TENANT, subject=author, prefs={'onboarding': {'dismissed': True},
                    'help_progress': {f'{name}-v{version}': 'skipped' for name in sections for version in (1, 2, 3)}}),
                SKU(id='mp2-product', tenant_id=TENANT, code='MP2-1', name='Учебный товар', category='Снеки',
                    status='active', price=200, cost=60, stock=12)])
    at, today = now(), work.legacy.today()
    close = today-timedelta(days=1)
    accounts = {row.provider: row for row in work.ensure_accounts(db, TENANT)}
    # The live topology from the brief, with one paced retry and stale 1C.
    common = {'catalog', 'orders', 'sales', 'stocks', 'prices', 'promos', 'finance'}
    enabled = {'wb': common | {'reviews', 'questions', 'ads', 'funnel'}, 'ozon': common,
               'ym': common | {'reviews', 'questions', 'ads', 'payments'}}
    streams = {}
    for stream, account in db.execute(select(Stream, Account).join(Account, Account.id == Stream.account_id)):
        streams[account.provider, stream.kind] = stream
        if stream.kind in enabled[account.provider] or stream.enabled:
            stream.enabled = True
            stream.last_success_at = at-timedelta(minutes=18)
            stream.next_run_at = stream.last_success_at+timedelta(minutes=stream.interval_minutes)
    finance = streams['wb', 'finance']
    finance.last_success_at = at-timedelta(hours=25)
    finance.next_request_at = retry = at+timedelta(minutes=44)
    db.add(Job(id='mp2-wb-quota', tenant_id=TENANT, account_id=finance.account_id, stream_id=finance.id, kind='finance',
               since=today-timedelta(days=29), until=today, status='retry', next_attempt_at=retry,
               error='Площадка ограничила запросы', result={'failure_kind': 'rate_limit'}))
    for provider, account in accounts.items():
        db.add(Offer(tenant_id=TENANT, account_id=account.id, sku_id='mp2-product', external_sku='1',
                     article='MP2-1', name='Учебная карточка', unit_factor=1, confirmed_by=author))
        for kind, category, quantity, amount in [('stocks', 'quantity', 12, None), ('sales', 'sale', 9, 1800),
                                                  ('orders', 'ordered', 9, None), ('finance', 'unclassified', None, None)]:
            db.add(Fact(tenant_id=TENANT, account_id=account.id, kind=kind, source_id=kind, external_sku='1',
                        day=close-timedelta(days=3 if kind == 'finance' else 0), category=category,
                        quantity=quantity, amount=amount, raw={}, payload_hash='fixture', job_id='fixture'))
        for i in range(65):
            day = close-timedelta(days=i)
            units = (3 if i == 0 else 8+i%3) * (2 if provider == 'wb' else 1)
            for grain, sku, fact in [('provider', None, ''), ('offer', 'mp2-product', '1')]:
                values = dict.fromkeys(FACT_METRICS, 0)
                if grain == 'offer':
                    values.update(units=units, orders=units+2, orders_units=units+2,
                                  revenue_operational=units*200, revenue=units*200, profit_known=units*110)
                db.add(FactSKUDay(tenant_id=TENANT, account_id=account.id, provider=provider, day=day, sku_id=sku,
                                  offer=fact, grain=grain, complete_mask=sum(BITS.values()), **values))
    rows = json.loads((REPO / 'tests/fixtures/mp2_wb_funnel_days.json').read_text())
    for i, row in enumerate(rows[0]['history']):
        row['date'] = str(close-timedelta(days=len(rows[0]['history'])-i-1))
    job = Job(id='fixture-daily', tenant_id=TENANT, account_id=accounts['wb'].id, kind='funnel_days',
              since=close-timedelta(days=6), until=close)
    wb_funnel_days.capture(db, job, rows)
    db.add(Fact(tenant_id=TENANT, account_id=accounts['wb'].id, kind='funnel', category='funnel', source_id='week',
                external_sku='1', day=close, quantity=75, amount=15000, job_id='fixture', payload_hash='fixture',
                raw={'selected': {'period': {'start': str(close-timedelta(days=6)), 'end': str(close)},
                                  'openCount': 800, 'cartCount': 120, 'orderCount': 75, 'buyoutCount': 42}, 'past': {}}))
    job = Job(id='fixture-payment', tenant_id=TENANT, account_id=accounts['ym'].id, kind='payments',
              since=close-timedelta(days=29), until=close)
    yandex_analytics.capture(db, job, accounts['ym'], [{'_sheet': 'report_available'}, {
        'transactionId': None, 'transactionDate': close.strftime('%d.%m.%Y')+' 18:27', 'bankOrderDate': close.strftime('%d.%m.%Y'),
        'bankOrderId': 235, 'bankSum': 400, 'transactionSum': -125, 'transactionType': 'Amount withheld',
        'transactionSource': 'Payment for Market services', 'paymentStatus': 'Will be withheld from buyer payments'}])
    db.add_all([WarehouseStockSnapshot(tenant_id=TENANT, as_of=today-timedelta(days=4), source='api', payload_hash='fixture',
                                      row_count=1, total=12, author=author, created_at=at-timedelta(days=4)),
                FinancialLinkedSource(tenant_id=TENANT, name='Учёт расходов', url='https://docs.google.com/spreadsheets/d/fixture',
                                      document_id='fixture', owner_subject=author, owner_roles=['head'],
                                      configuration={'private': False}, enabled=True,
                                      initial_accepted_at=at-timedelta(days=3), last_success_at=at-timedelta(hours=4),
                                      next_run_at=at+timedelta(hours=20))])
    db.commit()


def warm_home(engine):
    for read in (insights_v3.read, insight_analyses.read):
        with Session(engine) as db:
            user = platform_snapshots.current_actor(db, 'local:mp2-head', TENANT)
            try:
                read(db, user)
            except HTTPException as error:
                if error.status_code != 503:
                    raise
    with Session(engine) as db:
        keys = [(row.tenant_id, row.kind, row.key) for row in db.scalars(select(PlatformReadSnapshot))]
    for key in keys:
        if not platform_snapshots.refresh(engine, key):
            raise RuntimeError(f'Не удалось подготовить снимок {key[1]}')


if __name__ == '__main__':
    engine = create_engine(os.environ['DATABASE_URL'])
    migrate(engine)
    with Session(engine) as db:
        seed(db)
    warm_home(engine)
    engine.dispose()
    uvicorn.run(app, host='127.0.0.1', port=13291, access_log=False, timeout_graceful_shutdown=3)
