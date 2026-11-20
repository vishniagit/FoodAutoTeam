"""Local DD2b acceptance fixture. Source records and all logins are synthetic."""
from contextlib import asynccontextmanager
from datetime import date, timedelta
import os
from pathlib import Path
import socket
import sys

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root), str(root / 'tests')]
directory = Path(sys.argv[1]).resolve()
if directory.parent != Path('/tmp') or not directory.name.startswith('codex-DD2b-'):
    raise SystemExit('Provide /tmp/codex-DD2b-*')
directory.mkdir(exist_ok=True)
host = os.getenv('DD2B_HOST', '127.0.0.1')
if host not in ('127.0.0.1', '127.0.0.2'):
    raise SystemExit('The stand requires a loopback address')

url = 'sqlite:///' + str(directory / 'stand.sqlite')
os.environ.update(DATABASE_URL=url, PLATFORM_MODE='true', AUTO_MIGRATE='false', DEMO_MODE='false',
                  LOCAL_AUTH_ENABLED='true', COOKIE_SECURE='false', WEB_ORIGIN=f'http://{host}:13244',
                  AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AI_PROVIDER='none',
                  MARKETPLACE_TENANT_ID='pa1', MARKETPLACE_REPORTS_DB=str(directory / 'legacy.sqlite'),
                  MARKETPLACE_REPORTS_DATABASE_URL=url, TELEGRAM_REPORT_MENU_ENABLED='false')
for name in ('WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID', 'YANDEX_API_TOKEN'):
    os.environ.pop(name, None)


def forbidden(*args, **kwargs):
    raise RuntimeError('The DD2b fixture has no outbound network')


socket.socket.connect = forbidden
socket.create_connection = forbidden

import uvicorn
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from apps.api.ai_table_models import AITableColumn, AITableView
from apps.api.automation_models import Automation, AutomationRun
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact, MarketplaceJob, MarketplaceStream
from apps.api.models import SKU, Task, now
from apps.api.mp_action_models import MPAction
from apps.api.platform_models import PlatformUserPrefs
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.report_models import FactSKUDay
from apps.api.services import insights_v3, platform_snapshots
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.workspace_models import Employee, Review
from test_platform_api_core import populated
from test_platform_v3_explain_dd2b import seed_tables

engine = create_engine(url, connect_args={'check_same_thread': False})
migrate(engine)
populated.__wrapped__(engine)
seed_tables(engine)
today = now()
since, until = date(2026, 10, 1), date(2026, 10, 31)
long_title = 'Мармелад фруктовый без сахара с лимоном и апельсином для большой подарочной коробки'
identities = [('head', 'Руководитель', 'head'), ('manager', 'Менеджер', 'marketplace_manager'),
              ('designer', 'Дизайнер', 'designer')]

with Session(engine) as db, db.begin():
    db.get(SKU, 'sku').name = long_title
    db.execute(update(FactSKUDay).where(FactSKUDay.tenant_id == 'pa1', FactSKUDay.grain == 'offer',
        FactSKUDay.provider == 'wb', FactSKUDay.day.between(since, until))
        .values(revenue=23, revenue_operational=23, units=1, profit_known=-5))
    for suffix, name, role in identities:
        identity = 'dd2b-' + suffix
        db.add(LocalAccount(id=identity, tenant_id='pa1', login=identity, roles=[role],
                            active=True, password_hash=hash_password('DD2b-local-fixture')))
        db.add(Employee(id=identity, tenant_id='pa1', subject='local:' + identity, name=name, roles=[role]))
        db.add(PlatformUserPrefs(tenant_id='pa1', subject='local:' + identity,
            prefs={'theme': 'light', 'reduced_motion': True, 'onboarding': {'dismissed': True}}))
        db.add(Task(tenant_id='pa1', title='Проверить публикацию · ' + long_title,
                    source='manual', role=role, status='open', assignee_id=identity,
                    due_at=today - timedelta(days=3)))
    group_column = db.scalar(select(AITableColumn).where(AITableColumn.table_id == 'dd2b-table', AITableColumn.key == 'group'))
    group_column.type = 'select'
    group_column.config = {'choices': ['А', 'Б']}
    for name, kind in (('А. Сетка', 'grid'), ('Б. Канбан', 'kanban'), ('В. Галерея', 'gallery')):
        db.add(AITableView(id=f'dd2b-{kind}', tenant_id='pa1', table_id='dd2b-table', name=name, kind=kind,
                          group_by='group' if kind != 'gallery' else None, layout={'summary': 'sum'}))
    db.execute(update(MPAction).where(MPAction.tenant_id == 'pa1', MPAction.kind == 'price_update')
        .values(kind='price', status='verify_failed', error='Изменение не подтверждено чтением'))
    db.add(MPAction(id='dd2b-card', tenant_id='pa1', provider='wb', kind='card_update', subject='1',
                    payload={'factory': {'sku_id': 'sku', 'form': {'title': long_title}}}, status='failed',
                    error='Карточка не прошла проверку материала', preview={}, created_by='local:dd2b-head'))
    for r in db.scalars(select(Review).where(Review.tenant_id == 'pa1')):
        r.channel = 'WB'
        r.status = 'new'
        r.created_at = today - timedelta(days=9)
    for kind, error in (('sales', None), ('reviews', None), ('catalog', 'Источник недоступен')):
        db.add(MarketplaceStream(id=f'dd2b-{kind}', tenant_id='pa1', account_id='wb', kind=kind,
                                 enabled=True, interval_minutes=60, error=error, last_success_at=today-timedelta(days=6)))
    db.add(MarketplaceJob(id='dd2b-failed-run', tenant_id='pa1', account_id='wb', stream_id='dd2b-catalog',
                          kind='catalog', status='failed', since=since, until=until, next_attempt_at=today))
    db.add(Automation(id='dd2b-auto', tenant_id='pa1', name='Проверка публикации карточки', trigger='task.created',
                      conditions=[], actions=[], active=True, run_count=1, created_by='local:dd2b-head'))
    db.add_all(AutomationRun(tenant_id='pa1', automation_id='dd2b-auto', event_key=key, status=status, detail={})
               for key, status in (('good', 'done'), ('bad', 'failed')))
    # Sustained price steps with two weeks of comparable sales on either side.
    start = until - timedelta(days=90)
    for offset in range(91):
        week = offset // 7
        price, units = (100, 21) if week < 5 else (125, 10) if week < 9 else (150, 8)
        db.add(MarketplaceFact(tenant_id='pa1', account_id='wb', kind='sales', source_id=f'dd2b-sale-{offset}', external_sku='1',
            day=start+timedelta(days=offset), category='sale', amount=price*units, quantity=units,
            raw={'priceWithDisc': price, 'finishedPrice': price-10}, payload_hash='dd2b', job_id='dd2b-sales-run'))
    db.add(MarketplaceJob(id='dd2b-sales-run', tenant_id='pa1', account_id='wb', stream_id='dd2b-sales',
                          kind='sales', status='done', since=start, until=until, next_attempt_at=today))

for suffix, _, role in identities:
    with Session(engine) as db:
        who = platform_snapshots.current_actor(db, 'local:dd2b-' + suffix, 'pa1')
        params = insights_v3.parameters(db, who)
    snapshots = [
        ('insights', params),
        ('insight_analyses', {k: params[k] for k in ('since', 'until', 'provider')} | {'threshold': 90}),
    ]
    if role != 'designer':
        snapshots.extend([
            ('sales_prices', {'since': str(since), 'until': str(until), 'provider': 'all'}),
            ('sales_prices', {'since': '2026-09-01', 'until': str(until), 'provider': 'all'}),
        ])
    for kind, arguments in snapshots:
        key = platform_snapshots.enqueue(engine, who, kind, arguments)
        platform_snapshots.refresh(engine, key)
        with Session(engine) as db:
            if db.get(PlatformReadSnapshot, key).payload is None:
                raise RuntimeError(f'Could not prepare {kind} for {suffix}')


@asynccontextmanager
async def lifespan(api):
    api.state.engine = engine
    api.state.request_limiter = RequestLimiter(config_from_env({}))
    api.state.request_metrics = RequestMetrics()
    try:
        yield
    finally:
        engine.dispose()


app.router.lifespan_context = lifespan
if '--seed-only' not in sys.argv:
    uvicorn.run(app, host=host, port=13245, log_level='warning', access_log=False)
