"""Isolated browser stand for MX2; owner's input files are read in place."""
from collections import Counter
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import socket
import sys

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
ROOT = Path(os.environ['TMPDIR']).resolve()
if ROOT.parent != Path('/tmp') or not ROOT.name.startswith('codex-MX2-'):
    raise SystemExit('Стенд требует рабочий каталог /tmp/codex-MX2-*')
TENANT = 'mx2-stand'
os.environ.update(DATABASE_URL=f'sqlite:///{ROOT}/stand.sqlite', WEB_ORIGIN='http://127.0.0.1:13282',
                  PLATFORM_MODE='true', DEMO_MODE='false', LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false',
                  AI_PROVIDER='none', TELEGRAM_REPORT_MENU_ENABLED='false', AUTOPILOT_LIVE_WRITES='false',
                  AUTOPILOT_LIVE_KINDS='', MARKETPLACE_TENANT_ID=TENANT,
                  PLATFORM_PRODUCT_SNAPSHOT_WORKER_ENABLED='false')


def offline(*_args, **_kwargs):
    raise AssertionError('Стенд MX2 не принимает исходящие подключения')


socket.socket.connect = offline
socket.create_connection = offline

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.marketplace_analytics_models import MarketplaceAnalyticsSnapshot
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceFact, MarketplaceJob, MarketplaceOffer, MarketplaceStream
from apps.api.models import SKU, now
from apps.api.mp_action_models import MPAction
from apps.api.platform_models import PlatformUserPrefs
from apps.api.report_models import FactSKUDay, SavedReport
from apps.api.services import catalog_matrix, sku_lifecycle
from apps.api.services.catalog_matrix_workbook import write_book
from apps.api.services.local_auth import hash_password
from apps.api.services.marketplace_work import account_key
from apps.api.warehouse_stock_models import FulfillmentDecision
from apps.api.workspace_models import BundleComponent, Employee, ProductLink
from apps.api.workspace_v2_models import WorkspaceProductDetail

PRODUCT = 'Название из матрицы'
CARD = 'Заголовок WB'


def source_data():
    raw = (REPO / '.mx2-data' / 'prod-catalog-shape.json').read_text()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        corrected, count = re.subn(r'(?<!\\)\\\\(?=")', lambda _: '\\', raw)
        if count != 10:
            raise
        data = json.loads(corrected)
        if {key: len(value) for key, value in data.items()} != {
            'skus': 161, 'offers': 249, 'bundles': 129, 'ff_links': 28, 'ff_decisions': 68,
        }:
            raise ValueError('Не совпадает контрольное количество строк снимка') from None
        print('Исправлены 10 экранирований кавычек в памяти', flush=True)
        return data


def seed(db):
    data = source_data()
    for row in data['skus']:
        fields = {**row, 'ean': row['ean'] or None, 'category': row['category'] or ''}
        db.add(SKU(tenant_id=TENANT, **fields, cost=0, price=0, stock=0,
                   status_reason='season' if row['status'] == 'paused' else None))
    for provider in ('wb', 'ozon', 'ym'):
        db.add(MarketplaceAccount(tenant_id=TENANT, id='mx2-' + provider, provider=provider,
                                  account_key=account_key(provider), label=provider, secret_ref='local-test'))
    for entry in data['offers']:
        offer = {**entry}
        provider = offer.pop('provider')
        db.add(MarketplaceOffer(tenant_id=TENANT, account_id='mx2-' + provider, **offer,
                                confirmed_by='fixture' if offer['sku_id'] else None))
    for entry in data['bundles']:
        db.add(BundleComponent(tenant_id=TENANT, **entry))
    bundles = {entry['bundle_id'] for entry in data['bundles']} | {
        entry['proposal']['sku_id'] for entry in data['ff_decisions'] if entry['kind'] == 'kit' and entry['proposal'].get('sku_id')}
    for identity in bundles:
        db.add(WorkspaceProductDetail(tenant_id=TENANT, sku_id=identity, is_bundle=True))
    for entry in data['ff_links']:
        db.add(ProductLink(tenant_id=TENANT, system='onec', account='stock:'+entry['external_id'], confirmed_by='fixture', **entry))
    for entry in data['ff_decisions']:
        db.add(FulfillmentDecision(tenant_id=TENANT, confidence='high', source='fixture', decided_by='fixture', **entry))
    for name, role in [('head', 'head'), ('manager', 'marketplace_manager')]:
        login = 'mx2-' + name
        subject = 'local:' + login
        db.add(LocalAccount(id=login, tenant_id=TENANT, login=login, roles=[role],
                            password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])))
        db.add(Employee(tenant_id=TENANT, subject=subject, name='Тестовый сотрудник ' + name, roles=[role]))
        db.add(PlatformUserPrefs(tenant_id=TENANT, subject=subject, prefs={'onboarding': {'dismissed': True}}))
    seed_activity(db)
    db.commit()


def seed_activity(db):
    day = sku_lifecycle.today() - timedelta(days=1)
    for identity, status, name, stock in (
        ('mx2-item', 'active', PRODUCT, 1),
        ('mx2-bundle', 'active', 'Проверочный набор MX2', 5),
        ('mx2-history', 'active', 'Проверка истории MX2', 1),
    ):
        db.add(SKU(tenant_id=TENANT, id=identity, code=identity.upper(), name=name,
                   status=status, category='Проверка MX2', stock=stock, price=200, cost=50))
    db.add(BundleComponent(tenant_id=TENANT, bundle_id='mx2-bundle', component_id='mx2-item', quantity=1))
    db.add(WorkspaceProductDetail(tenant_id=TENANT, sku_id='mx2-bundle', is_bundle=True))
    for external, identity, name in [('990091', 'mx2-item', CARD), ('990092', None, 'Несвязанная карточка WB'),
                                      ('990093', 'mx2-history', 'Заголовок для проверки истории')]:
        db.add(MarketplaceOffer(tenant_id=TENANT, id='offer-'+external, account_id='mx2-wb', external_sku=external,
                                article='MX2-'+external, name=name, sku_id=identity, packaging='product',
                                unit_factor=1 if identity else None, confirmed_by='fixture' if identity else None))
        for kind, category, quantity, amount in [('sales', 'sale', 30, 6000), ('orders', 'order', 35, 7000),
                ('stocks', 'quantity', 1, None), ('reviews', 'review', 4, None), ('prices', 'price', None, 200)]:
            source = kind+'-'+external
            db.add(MarketplaceFact(tenant_id=TENANT, id=source, account_id='mx2-wb', kind=kind, source_id=source,
                                   external_sku=external, day=day, category=category, quantity=quantity, amount=amount,
                                   raw={'productName': name, 'text': 'Синтетический отзыв MX2'}, payload_hash=source, job_id='mx2-'+kind))
        source = 'funnel-' + external
        db.add(MarketplaceFact(tenant_id=TENANT, id=source, account_id='mx2-wb', kind='funnel', source_id=source,
                               external_sku=external, day=day, category='product', payload_hash=source, job_id='mx2-funnel',
                               raw={'product': {'title': name},
                                    'selected': {'period': {'start': str(day - timedelta(days=6)), 'end': str(day)},
                                                 'openCount': 100, 'cartCount': 55, 'orderCount': 35},
                                    'past': {'period': {'start': str(day - timedelta(days=13)), 'end': str(day - timedelta(days=7))},
                                             'openCount': 90, 'cartCount': 50, 'orderCount': 30}}))
        db.add(MPAction(tenant_id=TENANT, id='action-'+external, provider='wb', kind='review_reply', subject=name,
                        payload={'source_id': 'reviews-'+external, 'text': 'Тестовый ответ', 'account_id': 'mx2-wb',
                                 'autopilot': {'rule_id': 'mx2-fixture'}},
                        preview={'product': {'name': name}}, status='draft', created_by='local:mx2-head'))
        db.add(FactSKUDay(tenant_id=TENANT, account_id='mx2-wb', provider='wb', sku_id=identity,
                          grain='offer', offer=external, day=day, units=30, revenue=6000))
    for kind in ('sales', 'orders', 'stocks', 'prices', 'reviews'):
        db.add(MarketplaceJob(tenant_id=TENANT, id='mx2-'+kind, kind=kind, account_id='mx2-wb',
                              stream_id='mx2-'+kind, since=day-timedelta(days=365), until=day,
                              status='done', next_attempt_at=now()))
        db.add(MarketplaceStream(tenant_id=TENANT, id='mx2-'+kind, account_id='mx2-wb', kind=kind,
                                 interval_minutes=60, enabled=True, last_success_at=now()))
    db.add(MarketplaceAnalyticsSnapshot(tenant_id=TENANT, provider='wb', view='dashboard', snapshot_date=day,
          computed_at=now(), params_version=1, rows=[dict(row_key='mx2-item', sku_id='mx2-item', name=CARD, nmID='990091')],
          summary={'sections': {'top': [dict(row_key='mx2-item', sku_id='mx2-item', name=CARD, nmID='990091')]}}))
    db.add(SavedReport(tenant_id=TENANT, id='mx2-report', owner='local:mx2-head', name='Продажи по товарам MX2',
                       query={'metrics': ['units'], 'dimensions': ['sku'], 'period': {'since': str(day), 'until': str(day)}}))


def prepare():
    if ROOT.joinpath('stand.sqlite').exists():
        raise SystemExit('Стенд уже создан')
    engine = create_engine(os.environ['DATABASE_URL'])
    migrate(engine)
    with Session(engine) as db:
        seed(db)
        parsed = catalog_matrix.parse((REPO / '.mx2-data' / 'matrix-sanitized.xlsx').read_bytes())
        result = catalog_matrix.diff(db, {'tenant_id': TENANT, 'roles': ['head'], 'id': 'local:mx2-head'}, parsed)
        status = Counter((row['status_change']['target_status'], row['can_apply'])
                         for row in result['items'] if row['status_change'])
        print('Доступность статусов (действие, можно применить):', dict(status), flush=True)
    engine.dispose()
    ROOT.joinpath('archive.xlsx').write_bytes(write_book(
        [dict(code='MX2-ITEM', sku_id='mx2-item', status='Выведен', name=PRODUCT)], [], []))


if __name__ == '__main__':
    if sys.argv[1:] == ['--prepare']:
        prepare()
    elif sys.argv[1:] == ['--serve'] and ROOT.joinpath('stand.sqlite').is_file():
        import uvicorn
        from apps.api.main import app
        uvicorn.run(app, host='127.0.0.1', port=13283, access_log=False, timeout_graceful_shutdown=3)
    else:
        raise SystemExit('Сначала --prepare, затем --serve')
