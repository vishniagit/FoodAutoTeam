"""P17 acceptance on the existing stand; no workers or external sockets."""
import json
import os
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
for line in Path('/home/vishnia/Foodautoteam-stand/stand.env').read_text().splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ[key] = value.strip().strip('"').strip("'")
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand'), 'Stand required'
os.environ.setdefault('PGOPTIONS', '-c lock_timeout=5000 -c statement_timeout=30000')
from apps.api.local_account_models import LocalAccount
from apps.api.marketplace_work_models import MarketplaceAccount
check_engine = create_engine(url)
with Session(check_engine) as check_db:
    check_db.execute(text('SET TRANSACTION READ ONLY'))
    stand_tenant = check_db.scalar(select(LocalAccount.tenant_id).where(LocalAccount.login == 'stand-head'))
    assert stand_tenant
    # stand.env deliberately omits production credentials. Stable account IDs
    # are public registry keys, sufficient to read the already stored facts.
    for provider, variable in [('wb', 'WB_ACCOUNT_ID'), ('ozon', 'OZON_ACCOUNT_ID'), ('ym', 'YANDEX_BUSINESS_ID')]:
        keys = list(check_db.scalars(select(MarketplaceAccount.account_key).where(
            MarketplaceAccount.tenant_id == stand_tenant, MarketplaceAccount.provider == provider)))
        assert len(keys) <= 1, 'Choose the stand account explicitly if more than one exists'
        if keys: os.environ.setdefault(variable, keys[0])
    check_db.rollback()
check_engine.dispose()
os.environ.setdefault('MARKETPLACE_TENANT_ID', stand_tenant)
bind_host = os.environ.get('P17_BIND_HOST', '127.0.0.1')
assert bind_host in ('127.0.0.1', '127.0.0.2')
os.environ.update(AUTO_MIGRATE='false', DEMO_MODE='false', PLATFORM_MODE='true', COOKIE_SECURE='false',
    WEB_ORIGIN=f'http://{bind_host}:13118', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='',
    TELEGRAM_REPORT_MENU_ENABLED='false')
original_connect = socket.socket.connect


def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '127.0.0.2', '::1'):
        raise AssertionError('P17 external network forbidden')
    return original_connect(self, address)


socket.socket.connect = local
if sys.argv[1] == '--serve':
    import uvicorn
    import threading
    import time
    server = uvicorn.Server(uvicorn.Config('apps.api.main:app', host=bind_host, port=13119, access_log=False, timeout_graceful_shutdown=5))
    def shutdown():
        while not Path('/tmp/codex-P17-work/stop-api').exists():
            time.sleep(.25)
        server.should_exit = True
    threading.Thread(target=shutdown, daemon=True).start()
    server.run()
elif sys.argv[1] == '--alembic-check':
    from alembic import command
    from alembic.config import Config
    engine = create_engine(url)
    with engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        config = Config(str(ROOT/'alembic.ini'))
        config.attributes['connection'] = connection
        command.check(config)
        connection.rollback()
    engine.dispose()
elif sys.argv[1] == '--reconcile':
    from apps.api.local_account_models import LocalAccount
    from apps.api.services.platform_snapshots import current_actor
    from apps.api.services import platform_sales_reports, platform_core, marketplace_work
    from apps.api.domains.marketplace_reports import linked
    from decimal import Decimal
    engine = create_engine(url)
    evidence = []
    with Session(engine) as db:
        db.execute(text('SET TRANSACTION READ ONLY'))
        account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
        user = current_actor(db, 'local:'+account.id, account.tenant_id)
        for month in ['2026-09', '2026-10']:
            window = platform_core.period(month)
            old = linked(db, user['tenant_id'], marketplace_work.read_reports(db, user['tenant_id'], window.since, window.until))
            for breakdown in ['sku', 'category', 'day']:
                new = platform_sales_reports.marketplaces(db, user, window, breakdown=breakdown)
                for source in old['sources']:
                    after = next(s for s in new['sources'] if s['provider'] == source['provider'])
                    before = source['report']
                    if before:
                        assert after['totals'] == before['totals']
                        for key in ['sales_amount', 'returns_amount', 'net_amount']:
                            assert sum(Decimal(r[key]) for r in after['rows']) == Decimal(before['totals'][key])
                    evidence.append(dict(period=month, breakdown=breakdown, provider=source['provider'],
                        legacy_totals=before['totals'] if before else None, platform_totals=after['totals'], reason=after['reason']))
        db.rollback()
    engine.dispose()
    Path(sys.argv[2]).write_text(json.dumps(dict(read_only=True, external_requests=0, checks=evidence), ensure_ascii=False, indent=2))
    print('September/October exact reconciliation saved; external_requests=0')
