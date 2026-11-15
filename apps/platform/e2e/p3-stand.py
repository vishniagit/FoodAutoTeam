"""P3 acceptance helpers, strictly restricted to the local stand database."""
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
assert (url.host, url.port, url.database) == ('127.0.0.1', 5441, 'slimteam_stand'), 'Stand database required'
os.environ.update(AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='')
connect = socket.socket.connect
def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('External network forbidden in P3 acceptance')
    return connect(self, address)
socket.socket.connect = local
engine = create_engine(url)

if sys.argv[1] == '--dry-run':
    from apps.api.mp_action_models import MPAction
    from apps.api.services.mp_action_worker import provider_session, step
    identity = sys.argv[2]
    with provider_session(engine, 'wb') as db:
        assert db is not None, 'Provider busy'
        active = list(db.scalars(select(MPAction).where(MPAction.provider == 'wb', MPAction.status.in_(('confirmed', 'running')))))
        assert len(active) == 1 and active[0].id == identity and active[0].subject == 'P3: тест сухого прогона', 'Only the P3 action may run'
        def forbidden(*args, **kwargs): raise AssertionError('No marketplace executor may be created')
        assert step(db, 'wb', executor_factory=forbidden) == 'dry_run_ok'
    print('dry_run_ok; external_requests=0')
elif sys.argv[1] == '--reconcile':
    from apps.api.local_account_models import LocalAccount
    from apps.api.services.platform_snapshots import current_actor
    from apps.api.services import platform_myday, platform_core, platform_sales, workspace_v2, tasks_v2, pnl
    prototype = json.loads((ROOT/'apps/platform/src/lab/fixtures/real/model.json').read_text())
    result = {'roles': [], 'prototype': {}}
    with Session(engine) as db:
        db.execute(text('SET TRANSACTION READ ONLY'))
        for role in ('head', 'manager', 'designer'):
            account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-'+role))
            user = current_actor(db, 'local:'+account.id, account.tenant_id)
            current = platform_myday.live_state(db, user, user['roles'][0])
            old_home = workspace_v2.day(db, user)
            old_queue = tasks_v2.queue(db, user, limit=1)
            old_mine = tasks_v2.queue(db, user, scope='mine', limit=1)
            assert current['task_counts'] == {'total': old_queue['total'], 'overdue': old_queue['buckets']['overdue']}
            assert current['tasks']['total'] == old_mine['total']
            result['roles'].append({'role': role, 'v3': current['task_counts'], 'old_queue_total': old_queue['total'],
                                    'old_queue_overdue': old_queue['buckets']['overdue'], 'mine': old_mine['total'], 'old_home_limited_items': len(old_home['tasks'])})
            if role == 'head':
                window = platform_core.period(prototype['sales']['since']+':'+prototype['sales']['until'])
                sales = platform_sales.overview(db, user, window, revenue_metric='revenue_operational')
                october = pnl.report(db, user, '2026-10')
                expected = prototype['sales']['total']['current']
                from apps.api.services import money_v2
                raw = money_v2.sales(db, user, window.since, window.until)['total']['current']
                actual = {k: sales['current'][k] for k in ('revenue', 'units', 'average_price')}
                before_tax = next(row for row in october['totals'] if row['key'] == 'before_tax')
                result['prototype'] = {'period': window.model_dump(mode='json'), 'expected': expected, 'actual': actual,
                                       'before_tax_expected': '1143283.67', 'before_tax_actual': before_tax['draft_amount'],
                                       'before_tax_complete': before_tax['complete'], 'current_stand_money_v2': raw}
        db.rollback()
    Path(sys.argv[2]).write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(result, ensure_ascii=False))
if sys.argv[1] == '--cleanup':
    from apps.api.local_account_models import LocalAccount
    from apps.api.models import Task, Audit
    from apps.api.platform_models import PlatformUserPrefs
    from apps.api.services.platform_snapshots import current_actor
    from apps.api.services import platform_tasks, platform
    from apps.api.domains.platform_v3.core_schemas import TaskPatch
    from apps.api.domains.platform_v3.schemas import Prefs
    titles = ['P3 проверка задачи из раздела', 'P3 задача со связанным товаром', 'P3 межпользовательское SSE', 'P3 задача из Ctrl+K']
    with Session(engine) as db:
        account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
        user = current_actor(db, 'local:'+account.id, account.tenant_id)
        created = select(Audit.detail['id'].as_string()).where(Audit.tenant_id == user['tenant_id'], Audit.actor == user['id'], Audit.action == 'task.created')
        rows = list(db.scalars(select(Task).where(Task.tenant_id == user['tenant_id'], Task.id.in_(created), Task.title.in_(titles), Task.status.in_(('open','in_progress','waiting')))))
        for task in rows: platform_tasks.patch(db, user, task.id, TaskPatch(version=task.version, status='cancelled'))
        db.commit()
        for role in ('head', 'manager', 'designer'):
            account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-'+role))
            user = current_actor(db, 'local:'+account.id, account.tenant_id)
            saved = db.get(PlatformUserPrefs, (user['tenant_id'], user['id']))
            if saved:
                prefs = Prefs.model_validate(saved.prefs)
                prefs.open_tabs = [tab for tab in prefs.open_tabs if not tab.title.startswith('P3 ')]
                from apps.api.domains.platform_v3.schemas import TaskPreferences
                prefs.tasks = TaskPreferences()
                platform.save_prefs(db, user, prefs)
    print('Cancelled P3 test tasks:', len(rows), '; P3 filters and tabs cleaned')
if sys.argv[1] == '--cold-day':
    from apps.api.local_account_models import LocalAccount
    from apps.api.platform_snapshot_models import PlatformReadSnapshot
    from apps.api.services import platform_snapshots, audit
    with Session(engine) as db:
        account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
        user = platform_snapshots.current_actor(db, 'local:'+account.id, account.tenant_id)
        pk, _ = platform_snapshots.identity(db, user, 'myday', {'role': 'head'})
        row = db.get(PlatformReadSnapshot, pk, with_for_update=True)
        if row:
            assert row.lease_token is None, 'Snapshot is being computed'
            db.delete(row)
            audit.log(db, user, 'platform.snapshot.invalidated', {'kind': 'myday', 'reason': 'P3 cold home acceptance'})
            db.commit()
    print('Only the stand-head myday cache cleared; monthly P&L retained')
engine.dispose()
