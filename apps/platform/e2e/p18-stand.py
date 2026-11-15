"""Local stand acceptance. All mutations live in one rolled-back transaction.

No migrations, worker, Telegram transport or Codex execution. Other database
connections are read-only; HTTP requests serialize savepoints on the private
connection so core commits exercise real SQL without publishing queue jobs.
"""
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import socket
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
WORK = Path(os.environ.get('TMPDIR', '/tmp/codex-P18-work'))
assert str(WORK).startswith('/tmp/codex-P18-')
WORK.mkdir(exist_ok=True)
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")

from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand'), 'Stand database required'
os.environ.update(AUTO_MIGRATE='false', DEMO_MODE='false', PLATFORM_MODE='true', COOKIE_SECURE='false',
                  WEB_ORIGIN='http://127.0.0.1:13120', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
                  MP_CATALOG_SYNC_ENABLED='false', TELEGRAM_REPORT_MENU_ENABLED='false')
connect = socket.socket.connect


def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('P18 forbids external connections')
    return connect(self, address)


socket.socket.connect = local
if sys.argv[1] == '--serve':
    import uvicorn
    from apps.api.main import app
    from apps.api.security import db_session
    from apps.api.local_account_models import LocalAccount
    from apps.api.workspace_models import Employee, Supplier, PurchaseOrder
    from apps.api.models import SKU
    from datetime import date
    original = app.router.lifespan_context
    mutex = threading.Lock()

    @asynccontextmanager
    async def lifespan(application):
        async with original(application):
            engine = application.state.engine
            with engine.connect() as connection:
                transaction = connection.begin()
                connection.info['p18_private_transaction'] = True

                @event.listens_for(engine, 'begin')
                def read_only(other):
                    if not other.info.get('p18_private_transaction'):
                        other.exec_driver_sql('SET TRANSACTION READ ONLY')

                def isolated_session():
                    with mutex:
                        with Session(bind=connection, join_transaction_mode='create_savepoint') as db:
                            yield db

                # A temporary admin with the head's password hash, rolled back
                # with the fixture. No account secret is printed or rehashed.
                with Session(bind=connection, join_transaction_mode='create_savepoint') as db:
                    head = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
                    assert head is not None
                    # Metadata only: the stand has no marketplace credentials.
                    os.environ['MARKETPLACE_TENANT_ID'] = head.tenant_id
                    admin = LocalAccount(tenant_id=head.tenant_id, login='stand-p18-admin', roles=['admin'], password_hash=head.password_hash)
                    db.add(admin)
                    db.flush()
                    db.add(Employee(tenant_id=head.tenant_id, name='Администратор P18 (проверка)', subject='local:'+admin.id, roles=['admin']))
                    supplier = Supplier(tenant_id=head.tenant_id, name='Поставщик P18 для поиска', country='Россия', language='Русский', lead_days=7, moq=1, pack_size=1)
                    product = SKU(tenant_id=head.tenant_id, code='991818002', name='Партия P18 для поиска', category='Тестовая категория', stock=3, price=20, cost=10, status='active')
                    db.add_all([supplier, product])
                    db.flush()
                    db.add(PurchaseOrder(tenant_id=head.tenant_id, supplier_id=supplier.id, sku_id=product.id, quantity=2, unit_cost=10, expected_on=date.today()))
                    db.commit()
                application.dependency_overrides[db_session] = isolated_session
                try:
                    yield
                finally:
                    application.dependency_overrides.pop(db_session, None)
                    transaction.rollback()
                    connection.info.pop('p18_private_transaction', None)
                    print('P18 stand transaction rolled back', flush=True)

    app.router.lifespan_context = lifespan
    stop = WORK/'stop-api'
    stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13121, access_log=False, timeout_graceful_shutdown=3))

    def watch():
        while not stop.exists():
            time.sleep(.2)
        server.should_exit = True

    threading.Thread(target=watch, daemon=True).start()
    server.run()
else:
    engine = create_engine(url)
    with engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        if sys.argv[1] == '--alembic-check':
            from alembic import command
            from alembic.config import Config
            configuration = Config(str(ROOT/'alembic.ini'))
            configuration.attributes['connection'] = connection
            command.check(configuration)
        elif sys.argv[1] == '--inventory':
            names = ('marketplace_sync_streams', 'marketplace_sync_jobs', 'stream_definitions', 'stream_reprocess_requests',
                     'knowledge_documents', 'knowledge_versions', 'prompt_families', 'prompt_versions', 'ai_budgets',
                     'warehouse_stock_snapshots', 'warehouse_stock_rows', 'queue_deliveries')
            tables = set(inspect(connection).get_table_names())
            result = {}
            for table in names:
                if table not in tables:
                    continue
                result[table] = {'rows': connection.scalar(text(f'SELECT count(*) FROM "{table}"'))}
                columns = {column['name'] for column in inspect(connection).get_columns(table)}
                if 'created_at' in columns:
                    result[table]['recent_60_days'] = connection.scalar(text(f'SELECT count(*) FROM "{table}" WHERE created_at >= CURRENT_TIMESTAMP - interval \'60 days\''))
            (WORK/'inventory.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif sys.argv[1] == '--verify-cleanup':
            from sqlalchemy import func
            from apps.api.local_account_models import LocalAccount
            from apps.api.models import SKU, Task
            from apps.api.knowledge_models import KnowledgeDocument
            from apps.api.prompt_models import PromptFamily
            from apps.api.stream_models import StreamDefinition
            from apps.api.workspace_models import Supplier
            from apps.api.ai_models import AIBudget
            from apps.api.warehouse_stock_models import WarehouseStockSnapshot
            checks = [
                (LocalAccount, LocalAccount.login == 'stand-p18-admin'),
                (SKU, SKU.code.in_(('991818001', '991818002'))),
                (Task, Task.title == 'Задача P18 из поиска'),
                (KnowledgeDocument, KnowledgeDocument.code == 'p18_browser_article'),
                (PromptFamily, PromptFamily.code == 'p18_browser_prompt'),
                (StreamDefinition, StreamDefinition.name == 'Источник P18 для проверки'),
                (Supplier, Supplier.name == 'Поставщик P18 для поиска'),
                (AIBudget, AIBudget.scope_key == 'p18_budget'),
                (WarehouseStockSnapshot, WarehouseStockSnapshot.filename == 'p18-onec.txt'),
            ]
            remaining = {model.__tablename__: connection.scalar(select(func.count()).select_from(model).where(condition))
                         for model, condition in checks}
            assert not any(remaining.values()), 'P18 fixtures were not rolled back'
            (WORK/'cleanup.json').write_text(json.dumps({'read_only': True, 'remaining': remaining}, indent=2)+'\n')
            print('All P18 browser fixtures absent after rollback (read-only verification)')
        connection.rollback()
    engine.dispose()
