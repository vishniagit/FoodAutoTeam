"""P5 local stand runner and read-only reconciliation; external sockets denied."""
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
from sqlalchemy.engine import make_url
url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand'), 'Stand database required'
bind_host = os.environ.get('P5_BIND_HOST', '127.0.0.1')
assert bind_host in ('127.0.0.1', '127.0.0.2')
os.environ.update(AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AUTO_MIGRATE='false',
                  WEB_ORIGIN=f'http://{bind_host}:13112', COOKIE_SECURE='false')
original_connect = socket.socket.connect

def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '127.0.0.2', '::1'):
        raise AssertionError('External network forbidden in P5 acceptance')
    return original_connect(self, address)

socket.socket.connect = local
if sys.argv[1] == '--serve':
    import uvicorn
    uvicorn.run('apps.api.main:app', host=bind_host, port=13113, access_log=False)
elif sys.argv[1] == '--alembic-check':
    from sqlalchemy import create_engine, text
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
elif sys.argv[1] == '--dry-run':
    from sqlalchemy import create_engine, select
    from apps.api.mp_action_models import MPAction
    from apps.api.services.mp_action_worker import provider_session, step
    engine = create_engine(url)
    identity = sys.argv[2]
    with provider_session(engine, 'wb') as db:
        assert db is not None, 'Provider busy'
        active = list(db.scalars(select(MPAction).where(MPAction.provider == 'wb', MPAction.status.in_(('confirmed', 'running')))))
        assert len(active) == 1 and active[0].id == identity and active[0].subject.startswith('P5:'), 'Only the P5 action may run'
        def forbidden(*args, **kwargs): raise AssertionError('No marketplace executor may be created')
        assert step(db, 'wb', executor_factory=forbidden) == 'dry_run_ok'
    engine.dispose()
    print('dry_run_ok; external_requests=0')
elif sys.argv[1] == '--reconcile':
    import json
    from decimal import Decimal
    from sqlalchemy import create_engine, select, text
    from sqlalchemy.orm import Session
    from apps.api.local_account_models import LocalAccount
    from apps.api.services.platform_snapshots import current_actor
    from apps.api.services import platform_sales_ui, platform_core, money_v2, reports_v3
    engine = create_engine(url)
    with Session(engine) as db:
        db.execute(text('SET TRANSACTION READ ONLY'))
        account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
        user = current_actor(db, 'local:'+account.id, account.tenant_id)
        window = platform_core.period('2026-10')
        sales = platform_sales_ui.overview(db, user, window)
        financial = money_v2.finance(db, user, window.since, window.until)
        legacy = money_v2.sales(db, user, window.since, window.until)
        query = reports_v3.query(db, user, metrics=['revenue', 'revenue_operational', 'units'], dimensions=['provider'], period=window)
        expected = {'wb': '4585541.29', 'ozon': '4562870.71', 'ym': '357443.01'}
        by_report = {r['dimensions']['provider']: r['metrics'] for r in query['rows']}
        by_finance = {r['provider']: r for r in financial['providers']}
        by_operational = {r['provider']: r['current'] for r in legacy['providers']}
        results = {'period': window.model_dump(mode='json'), 'read_only': db.scalar(text('SHOW transaction_read_only')), 'providers': []}
        for row in sales['providers']:
            provider = row['provider']
            revenue, units = row['current']['revenue']['value'], row['current']['units']['value']
            reported = by_report[provider]
            assert Decimal(revenue) == Decimal(reported['revenue']['value']) == Decimal(by_finance[provider]['revenue']) == Decimal(expected[provider])
            assert Decimal(units) == Decimal(reported['units']['value']) == Decimal(by_operational[provider]['units'])
            results['providers'].append(dict(provider=provider, expected_revenue=expected[provider], overview_revenue=revenue,
                reports_revenue=reported['revenue']['value'], money_v2_finance_revenue=by_finance[provider]['revenue'],
                money_v2_sales_net=by_operational[provider]['net'], overview_units=units, reports_units=reported['units']['value'],
                money_v2_sales_units=by_operational[provider]['units'],
                accrual_minus_operational=str(Decimal(revenue)-Decimal(by_operational[provider]['net']))))
        results.update(total_revenue=financial['total']['revenue'], total_units=legacy['total']['current']['units'],
            explanation='overview и reports/query используют финансовую выручку money_v2.finance; money_v2.sales.net — оперативные продажи минус возвраты, другая метрика.', external_requests=0)
        Path(sys.argv[2]).write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str)+'\n')
        print('Read-only reconciliation saved; external requests = 0')
        db.rollback()
    engine.dispose()
