"""Reproduce H13 acceptance on an owned SQLite copy; never writes to the source.

copy requires DATABASE_URL naming a stand PostgreSQL database. serve only opens
an existing /tmp/codex-H13-* SQLite file, disables outbound HTTP and refreshes
insights snapshots locally. No marketplace worker or real AI provider runs.
"""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def owned(value):
    path = Path(value).resolve()
    if path.parent == Path('/tmp') or not str(path).startswith('/tmp/codex-H13-'):
        raise ValueError('Нужен файл внутри /tmp/codex-H13-*')
    return path


def copy(destination):
    from sqlalchemy import create_engine, select
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import Session
    from apps.api.main import app  # noqa: F401  # Register the domain models.
    from apps.api.database import migrate
    from apps.api.models import SKU
    from apps.api.report_models import FactSKUDay
    from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer, MarketplaceSnapshot, MarketplaceFact, MarketplaceJob
    from apps.api.workspace_v2_models import WorkspaceProductDetail
    from apps.api.local_account_models import LocalAccount
    from apps.api.workspace_models import Employee
    from apps.api.services.local_auth import hash_password
    source_url = make_url(os.environ['DATABASE_URL'])
    if source_url.get_backend_name() != 'postgresql' or 'stand' not in (source_url.database or ''):
        raise ValueError('Источник должен быть отдельной PostgreSQL-базой стенда')
    if destination.exists():
        raise ValueError('Файл уже существует; перезапись запрещена')
    destination.parent.mkdir(parents=True, exist_ok=True)
    source = create_engine(source_url)
    target = create_engine('sqlite:///'+str(destination))
    try:
        migrate(target)
        models = [SKU, WorkspaceProductDetail, MarketplaceAccount, MarketplaceOffer, FactSKUDay, MarketplaceSnapshot, MarketplaceFact, MarketplaceJob]
        counts = {}
        with source.connect() as src, target.begin() as dst:
            src.exec_driver_sql('SET TRANSACTION READ ONLY')
            for model in models:
                table = model.__table__
                query = select(table).where(table.c.tenant_id == 'demo')
                if model is MarketplaceFact:
                    query = query.where(table.c.kind.in_(('stocks', 'prices', 'price_benchmarks', 'reviews', 'ads', 'funnel')))
                batch, count = [], 0
                for row in src.execute(query).mappings():
                    batch.append(dict(row)); count += 1
                    if len(batch) == 500:
                        dst.execute(table.insert(), batch); batch = []
                if batch:
                    dst.execute(table.insert(), batch)
                counts[table.name] = count
            src.rollback()
        with Session(target) as db:
            for short, role in [('head', 'head'), ('manager', 'marketplace_manager'), ('designer', 'designer')]:
                db.add(LocalAccount(id='h13-'+short, tenant_id='demo', login='stand-'+short, roles=[role],
                    password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"]), active=True))
                db.add(Employee(tenant_id='demo', subject='local:h13-'+short, name='Проверка H13 '+short, roles=[role], active=True))
            codes = dict(db.execute(select(SKU.id, SKU.code)).all())
            for row in db.scalars(select(WorkspaceProductDetail)):
                photo = ROOT/'apps/platform/src/lab/fixtures/real/photos'/(codes.get(row.sku_id, '')+'.webp')
                row.photo_url = '/src/lab/fixtures/real/photos/'+photo.name if photo.is_file() else None
            db.commit()
        print(json.dumps(counts, ensure_ascii=False))
    finally:
        source.dispose(); target.dispose()


def serve(database, port, stop_file):
    if not database.is_file():
        raise ValueError('Сначала создайте отдельную копию стенда')
    os.environ.update(DATABASE_URL='sqlite:///'+str(database), DEMO_ENABLED='false', AUTH_DEMO_ENABLED='false',
        COOKIE_SECURE='false', WEB_ORIGIN='http://127.0.0.1:13176')
    import httpx
    def forbidden(*args, **kwargs):
        raise RuntimeError('Внешний HTTP запрещён в H13 preview')
    async def async_forbidden(*args, **kwargs):
        forbidden()
    httpx.Client.send = forbidden
    httpx.AsyncClient.send = async_forbidden
    import uvicorn
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from apps.api.main import app
    from apps.api.platform_snapshot_models import PlatformReadSnapshot as Snapshot
    from apps.api.services import platform_snapshots as snapshots
    original = app.router.lifespan_context
    async def pump():
        while True:
            with Session(app.state.engine) as db:
                pending = [(r.tenant_id, r.kind, r.key) for r in db.scalars(select(Snapshot).where(
                    Snapshot.kind == 'insights', Snapshot.requested_at.is_not(None)))]
            for pk in pending:
                try:
                    await asyncio.to_thread(snapshots.refresh, app.state.engine, pk)
                except Exception as error:
                    print('H13 snapshot failed:', type(error).__name__, flush=True)
            if stop_file and stop_file.exists():
                server.should_exit = True
                return
            await asyncio.sleep(.3)
    @asynccontextmanager
    async def lifespan(app):
        async with original(app):
            task = asyncio.create_task(pump())
            try:
                yield
            finally:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
    app.router.lifespan_context = lifespan
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning', access_log=False))
    server.run()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('copy')
    create.add_argument('--output', type=owned, required=True)
    preview = commands.add_parser('serve')
    preview.add_argument('--database', type=owned, required=True)
    preview.add_argument('--port', type=int, choices=[13177], default=13177)
    preview.add_argument('--stop-file', type=owned)
    args = parser.parse_args()
    if args.command == 'copy':
        copy(args.output)
    else:
        serve(args.database, args.port, args.stop_file)


if __name__ == '__main__':
    main()
