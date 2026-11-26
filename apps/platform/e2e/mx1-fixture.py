"""Isolated MX acceptance stand. Reads the owner's inputs in place."""
from io import BytesIO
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
if ROOT.parent != Path('/tmp') or not ROOT.name.startswith('codex-MX-'):
    raise SystemExit('Нужен новый каталог /tmp/codex-MX-*')
TENANT = 'mx-stand'
os.environ.update(DATABASE_URL=f'sqlite:///{ROOT}/stand.sqlite', WEB_ORIGIN='http://127.0.0.1:13280',
                  PLATFORM_MODE='true', DEMO_MODE='false', LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false',
                  AI_PROVIDER='none', TELEGRAM_REPORT_MENU_ENABLED='false', AUTOPILOT_LIVE_WRITES='false',
                  AUTOPILOT_LIVE_KINDS='', MARKETPLACE_TENANT_ID=TENANT,
                  PLATFORM_PRODUCT_SNAPSHOT_WORKER_ENABLED='false')


def offline(*_args, **_kwargs):
    raise AssertionError('Стенд MX не принимает исходящие подключения')


socket.socket.connect = offline
socket.create_connection = offline

from datetime import date

from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.calculation_models import ProductCostVersion
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer
from apps.api.models import Audit, SKU
from apps.api.platform_models import PlatformUserPrefs
from apps.api.services.catalog_matrix_workbook import write_book
from apps.api.services.local_auth import hash_password
from apps.api.unit_sync_models import UnitArticleLink
from apps.api.warehouse_stock_models import FulfillmentDecision
from apps.api.workspace_models import BundleComponent, Employee, ProductLink
from apps.api.workspace_v2_models import WorkspaceProductDetail


def source_data():
    path = REPO / '.mx1-data' / 'prod-catalog-shape.json'
    raw = path.read_text()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        corrected, count = re.subn(r'(?<!\\)\\\\(?=")', r'\\', raw)
        if count != 10:
            raise
        data = json.loads(corrected)
        if {key: len(value) for key, value in data.items()} != {
            'skus': 133, 'offers': 249, 'bundles': 88, 'ff_links': 28, 'ff_decisions': 68,
        }:
            raise ValueError('Не совпадает контрольное количество строк снимка') from None
        print('Снимок прочитан после локальной нормализации 10 экранирований кавычек', flush=True)
        return data


def seed(db):
    data = source_data()
    for source in data['skus']:
        identity, code, name, is_component, status, ean, category = (source[k] for k in
            ('id', 'code', 'name', 'is_component', 'status', 'ean', 'category'))
        db.add(SKU(tenant_id=TENANT, id=identity, code=code, name=name, category=category or '',
                   ean=ean or None, is_component=is_component, status=status, cost=0, price=0, stock=0))
    for provider in ('wb', 'ozon', 'ym'):
        db.add(MarketplaceAccount(tenant_id=TENANT, id='mx-' + provider, provider=provider,
            account_key='mx-' + provider, label=provider, secret_ref='local-test'))
    for entry in data['offers']:
        offer = {**entry}
        provider = offer.pop('provider')
        if offer['sku_id']:
            offer['confirmed_by'] = 'fixture'
        db.add(MarketplaceOffer(tenant_id=TENANT, account_id='mx-' + provider, **offer))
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
    # The sanitized snapshot has no audit or financial rows. Use synthetic
    # evidence for persistence checks, without pretending it is production.
    for index, sku in enumerate(data['skus'][:8], 1):
        db.add(Audit(tenant_id=TENANT, actor='mx-fixture', action='catalog.updated', detail={
            'id': sku['id'], 'changes': {'code': {'before': f'MX-AUDIT-{index}', 'after': sku['code']}}}))
    db.add(SKU(tenant_id=TENANT, id='mx-fixed-set', code='MX-OLD-SET', name='Проверочный набор', category='Еда',
               stock=0, price=0, cost=12, status='active'))
    for provider, external, identity in [('wb', '990001', 'mx-fixed-set'), ('ozon', '990002', None)]:
        db.add(MarketplaceOffer(tenant_id=TENANT, id='mx-card-' + provider, account_id='mx-' + provider,
            external_sku=external, name='Проверочный набор', article='MX-TEST', sku_id=identity, packaging='product',
            unit_factor=1 if identity else None))
    db.add(ProductLink(tenant_id=TENANT, sku_id='mx-fixed-set', system='onec', account='stock:MX-FF',
                       external_id='MX-FF', unit_factor=1, status='confirmed', confirmed_by='fixture'))
    db.add(UnitArticleLink(tenant_id=TENANT, internal_key='fixture-unit', name='Проверочное сопоставление',
                          sku_id='mx-fixed-set', status='confirmed_human', evidence={}))
    db.add(ProductCostVersion(tenant_id=TENANT, sku_id='mx-fixed-set', version=1, effective_on=date(2026, 11, 26),
            state='approved', unit='шт', unit_cost=12, source_ref='fixture', lines=[], snapshot={},
            request_key='fixture', request_hash='fixture', created_by='fixture'))
    for name, role in [('head', 'head'), ('manager', 'marketplace_manager')]:
        login = 'mx-' + name
        subject = 'local:' + login
        db.add(LocalAccount(id=login, tenant_id=TENANT, login=login, roles=[role], password_hash=hash_password('mx-local-fixture-only')))
        db.add(Employee(tenant_id=TENANT, subject=subject, name='Тестовый сотрудник ' + name, roles=[role]))
        db.add(PlatformUserPrefs(tenant_id=TENANT, subject=subject, prefs={'onboarding': {'dismissed': True},
            'help_progress': {f'{screen}-v1': 'skipped' for screen in ('shell', 'home', 'products', 'settings', 'supply')}}))
    db.commit()


if __name__ == '__main__':
    action = sys.argv[1:] or ['--prepare']
    if action == ['--prepare']:
        if ROOT.joinpath('stand.sqlite').exists():
            raise SystemExit('Стенд уже создан')
        engine = create_engine(os.environ['DATABASE_URL'])
        migrate(engine)
        with Session(engine) as db:
            seed(db)
        engine.dispose()
        acceptance = write_book(
            [{'code': 'MX-SET', 'kind': 'Комплектация', 'name': 'Проверочный набор', 'wb_sku': '990001', 'ozon_sku': '990002'},
             {'code': 'MX-PIECE', 'kind': 'Единица', 'name': 'Проверочный компонент'}],
            [('MX-SET', [('Проверочный компонент', 'MX-PIECE', 2)], [None, None])], [])
        ROOT.joinpath('acceptance.xlsx').write_bytes(acceptance)
        book = load_workbook(BytesIO(acceptance))
        book.active['B1'] = 'Другой заголовок'
        book.save(ROOT / 'missing-columns.xlsx')
        book = load_workbook(BytesIO(acceptance))
        book.remove(book.active)
        book.save(ROOT / 'wrong-sheet.xlsx')
        book = load_workbook(BytesIO(acceptance))
        book.active['G2'] = '=1+1'
        book.save(ROOT / 'formula.xlsx')
        book = load_workbook(BytesIO(acceptance))
        book.active.insert_rows(1, 2)
        book.active['A1'] = 'Пояснение перед заголовком'
        book.save(ROOT / 'extra-rows.xlsx')
    elif action == ['--serve'] and ROOT.joinpath('stand.sqlite').is_file():
        import uvicorn
        uvicorn.run(app, host='127.0.0.1', port=13281, access_log=False, timeout_graceful_shutdown=3)
    else:
        raise SystemExit('Сначала --prepare, затем --serve')
