"""Synthetic ST stand. The owner workbook is copied only into the disposable test directory."""
from datetime import timedelta
from io import BytesIO
import os
from pathlib import Path
import socket
import sys

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
ROOT = Path(os.environ['TMPDIR']).resolve()
if ROOT.parent != Path('/tmp') or not ROOT.name.startswith('codex-ST-'):
    raise SystemExit('Стенд ST требует отдельный каталог /tmp/codex-ST-*')
TENANT = 'st-stand'
os.environ.update(DATABASE_URL=f'sqlite:///{ROOT}/stand.sqlite', WEB_ORIGIN='http://127.0.0.1:13286',
                  PLATFORM_MODE='true', DEMO_MODE='false', LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false',
                  AI_PROVIDER='none', TELEGRAM_REPORT_MENU_ENABLED='false', AUTOPILOT_LIVE_WRITES='false',
                  AUTOPILOT_LIVE_KINDS='', MARKETPLACE_TENANT_ID=TENANT,
                  PLATFORM_PRODUCT_SNAPSHOT_WORKER_ENABLED='false')


def offline(*_args, **_kwargs):
    raise AssertionError('Исходящие подключения на стенде ST заблокированы')


socket.socket.connect = offline
socket.create_connection = offline

from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceFact, MarketplaceOffer
from apps.api.models import SKU, Task, now
from apps.api.platform_models import PlatformUserPrefs
from apps.api.report_models import BITS, FactSKUDay
from apps.api.services import catalog_matrix_workbook, sku_lifecycle
from apps.api.services.local_auth import hash_password
from apps.api.workspace_models import BundleComponent, Employee


def seed(db):
    for login, role in (('st-head', 'head'), ('st-manager', 'marketplace_manager')):
        subject = f'local:{login}'
        db.add(LocalAccount(id=login, tenant_id=TENANT, login=login, roles=[role],
                            password_hash=hash_password('st-local-fixture-only')))
        db.add(Employee(tenant_id=TENANT, subject=subject, name='Пользователь стенда ST', roles=[role]))
        db.add(PlatformUserPrefs(tenant_id=TENANT, subject=subject, prefs={
            'onboarding': {'dismissed': True},
            'help_progress': {key + '-v1': 'skipped' for key in ('settings', 'shell', 'products', 'sales', 'supply')},
        }))
    providers = ('wb', 'ozon', 'ym')
    for provider in providers:
        db.add(MarketplaceAccount(id=provider, tenant_id=TENANT, provider=provider,
                                  account_key='st-synthetic', label=provider.upper(), secret_ref='fixture'))
    for i in range(161):
        db.add(SKU(id=f'st-sku-{i}', tenant_id=TENANT, code=f'ST-{i:04d}', name=f'Товар стенда {i:03d}',
                   category='Учебный каталог', is_component=i >= 140,
                   status='active', stock=0 if i == 0 else 100, price=125, cost=40))
    for i in range(249):
        provider = providers[i % 3]
        db.add(MarketplaceOffer(id=f'st-offer-{i}', account_id=provider, tenant_id=TENANT,
                                external_sku=str(80000+i), article=f'ST-MP-{i}', sku_id=f'st-sku-{i % 140}',
                                name=f'Карточка стенда {i:03d}', unit_factor=1, confirmed_by='fixture'))
    for i in range(129):
        db.add(BundleComponent(tenant_id=TENANT, bundle_id=f'st-sku-{i+1}', component_id=f'st-sku-{140+i % 21}', quantity=1))
    day = sku_lifecycle.today() - timedelta(days=1)
    for offset in range(65):
        for provider in providers:
            db.add(FactSKUDay(tenant_id=TENANT, account_id=provider, provider=provider, sku_id='st-sku-1',
                              grain='offer', offer='80001', day=day-timedelta(days=offset), units=4,
                              revenue=501, revenue_operational=501,
                              complete_mask=BITS['units'] | BITS['revenue'] | BITS['revenue_operational']))
    db.add(FactSKUDay(tenant_id=TENANT, account_id='wb', provider='wb', sku_id='st-sku-0',
                      grain='offer', offer='80000', day=day-timedelta(days=15), units=1, complete_mask=BITS['units']))
    for provider, external, kind, category, quantity in (
        ('wb', '80001', 'sales', 'sale', 20), ('ozon', '80001', 'stocks', 'return_to_seller_stock_count', 7),
    ):
        db.add(MarketplaceFact(tenant_id=TENANT, account_id=provider, kind=kind, category=category,
                               source_id=f'st-{kind}', external_sku=external, day=day, amount=200, quantity=quantity,
                               warehouse='Склад стенда', raw={}, payload_hash='st', job_id='fixture'))
    for i in range(7):
        db.add(Task(id=f'st-task-{i}', tenant_id=TENANT, source='manual', role='marketplace_manager',
                    status='open', due_at=now()-timedelta(days=2), title=f'Задача стенда {i+1}'))
    db.commit()


def prepare():
    if (ROOT / 'stand.sqlite').exists():
        raise SystemExit('Нужен новый каталог стенда')
    engine = create_engine(os.environ['DATABASE_URL'])
    migrate(engine)
    with Session(engine) as db:
        seed(db)
    engine.dispose()
    original = REPO / '.st-data' / 'matrix-sanitized.xlsx'
    if original.is_file():
        book = load_workbook(BytesIO(original.read_bytes()), keep_links=False)
        expected = catalog_matrix_workbook.header(catalog_matrix_workbook.MAIN['code'])
        required = {catalog_matrix_workbook.header(label) for key, label in catalog_matrix_workbook.MAIN.items() if key != 'sku_id'}
        for sheet in book:
            for row in sheet.iter_rows(max_row=30):
                if required <= {catalog_matrix_workbook.header(cell.value) for cell in row}:
                    next(cell for cell in row if catalog_matrix_workbook.header(cell.value) == expected).value = 'Наш артикул'
                    book.save(ROOT / 'st-renamed.xlsx')
                    return
        raise ValueError('В образце отсутствует основной лист матрицы')
    content = catalog_matrix_workbook.workbook_format({'headers': {'main': {'code': {'export': 'Наш артикул'}}}})
    (ROOT / 'st-renamed.xlsx').write_bytes(catalog_matrix_workbook.write_book(
        [{'sku_id': 'st-sku-0', 'code': 'ST-0000', 'name': 'Товар стенда 000'}], [], [], settings=content))


if __name__ == '__main__':
    if sys.argv[1:] == ['--prepare']:
        prepare()
    elif sys.argv[1:] == ['--warm'] and (ROOT / 'stand.sqlite').is_file():
        from apps.api.services.platform_snapshots import tick
        engine = create_engine(os.environ['DATABASE_URL'])
        try:
            result = tick(engine)
            print(result)
            if result['failed']:
                raise SystemExit(1)
        finally:
            engine.dispose()
    elif sys.argv[1:] == ['--serve'] and (ROOT / 'stand.sqlite').is_file():
        import uvicorn
        from apps.api.main import app
        uvicorn.run(app, host='127.0.0.1', port=13287, access_log=False, timeout_graceful_shutdown=3)
    else:
        raise SystemExit('Сначала --prepare, затем --serve')
