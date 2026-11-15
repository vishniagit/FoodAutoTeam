"""P13b stand only. External sockets and automatic migrations are disabled."""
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
from sqlalchemy.engine import make_url
url = make_url(os.environ['DATABASE_URL'])
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand'), 'Stand database required'
bind_host = os.environ.get('P13B_BIND_HOST', '127.0.0.1')
assert bind_host in ('127.0.0.1', '127.0.0.2')
os.environ.update(AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AUTO_MIGRATE='false',
                  DEMO_MODE='false', WEB_ORIGIN=f'http://{bind_host}:13116', COOKIE_SECURE='false')
connect = socket.socket.connect


def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '127.0.0.2', '::1'):
        raise AssertionError('External network forbidden in P13b acceptance')
    return connect(self, address)


socket.socket.connect = local
if sys.argv[1] == '--serve':
    import uvicorn
    import threading
    import time
    stop = Path('/tmp/codex-P13b-work/stop-api')
    stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config('apps.api.main:app', host=bind_host, port=13117,
        access_log=False, timeout_graceful_shutdown=2))
    def watch():
        while not stop.exists():
            time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    server.run()
else:
    from sqlalchemy import create_engine, inspect, text
    engine = create_engine(url)
    with engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        if sys.argv[1] == '--alembic-check':
            from alembic import command
            from alembic.config import Config
            config = Config(str(ROOT/'alembic.ini'))
            config.attributes['connection'] = connection
            command.check(config)
        elif sys.argv[1] == '--reconcile':
            from sqlalchemy.orm import Session
            from apps.api.main import app
            from apps.api.local_account_models import LocalAccount
            from apps.api.services.platform_snapshots import current_actor
            from apps.api.services.platform_team import people
            from apps.api.domains.employees_page import projection, present
            from apps.api.services.recurring_v2 import today
            from apps.api.services.task_visibility import query_visible_tasks
            from apps.api.models import Task
            from sqlalchemy import select
            checks = []
            with Session(bind=connection) as db:
                for login in ('stand-head', 'stand-manager', 'stand-designer'):
                    account = db.scalar(select(LocalAccount).where(LocalAccount.login == login))
                    user = current_actor(db, 'local:'+account.id, account.tenant_id)
                    current = people(db, user, today())
                    legacy = present(db.execute(projection(user)).all(), db, user)
                    old = {p['id']: p for p in legacy}
                    for person in current['items']:
                        assert {key: person[key] for key in ('name', 'roles', 'active', 'open_tasks')} == {
                            key: old[person['id']][key] for key in ('name', 'roles', 'active', 'open_tasks')}
                    opened = list(db.scalars(query_visible_tasks(user).where(Task.status.not_in(('done', 'cancelled')))))
                    assert current['open_tasks'] == len(opened)
                    checks.append({'login': login, 'people': len(current['items']), 'active': sum(p['active'] for p in current['items']),
                                   'visible_open_tasks': len(opened), 'directory_equal': True})
            Path(sys.argv[2]).write_text(json.dumps({'read_only': True, 'checks': checks}, ensure_ascii=False, indent=2)+'\n')
            print('Legacy employee directory and task counts match /v3/team for three roles (read-only)')
        elif sys.argv[1] == '--inventory':
            tables = inspect(connection).get_table_names()
            report = {}
            for table in tables:
                if not any(word in table for word in ('employee', 'effort', 'time_norm', 'process', 'knowledge', 'onboard', 'group_chat', 'discussion', 'digest')):
                    continue
                columns = {c['name'] for c in inspect(connection).get_columns(table)}
                if 'tenant_id' not in columns:
                    continue
                quoted = engine.dialect.identifier_preparer.quote(table)
                report[table] = {'rows': connection.scalar(text(f'SELECT count(*) FROM {quoted} WHERE tenant_id = :tenant'), {'tenant': 'demo'})}
                if 'created_at' in columns:
                    report[table]['recent_60_days'] = connection.scalar(text(
                        f"SELECT count(*) FROM {quoted} WHERE tenant_id = :tenant AND created_at >= CURRENT_TIMESTAMP - interval '60 days'"), {'tenant': 'demo'})
            Path(sys.argv[2]).write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
            print(json.dumps(report, ensure_ascii=False, indent=2))
        connection.rollback()
    engine.dispose()
