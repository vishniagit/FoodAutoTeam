"""P11 own API and local checks; only the named stand database is allowed."""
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
os.environ.update(AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='', AUTO_MIGRATE='false',
                  WEB_ORIGIN='http://127.0.0.1:13116', COOKIE_SECURE='false', DEMO_ENABLED='false')
original_connect = socket.socket.connect

def local(self, address):
    if isinstance(address, tuple) and address[0] not in ('127.0.0.1', '::1'):
        raise AssertionError('P11 forbids external connections')
    return original_connect(self, address)

socket.socket.connect = local
if sys.argv[1] == '--serve':
    import uvicorn
    import threading
    import time
    stop = Path(os.environ.get('P11_STOP_FILE', '/tmp/codex-P11-work/stop-api'))
    assert str(stop).startswith('/tmp/codex-P11-')
    stop.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config('apps.api.main:app', host='127.0.0.1', port=13117,
        access_log=False, timeout_graceful_shutdown=2))
    def watch():
        while not stop.exists():
            time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=watch, daemon=True).start()
    server.run()
elif sys.argv[1] == '--alembic-check':
    from sqlalchemy import create_engine, text
    from alembic import command
    from alembic.config import Config
    engine = create_engine(url)
    with engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        config = Config(str(ROOT / 'alembic.ini'))
        config.attributes['connection'] = connection
        command.check(config)
        connection.rollback()
    engine.dispose()
elif sys.argv[1] == '--dry-run':
    from sqlalchemy import create_engine, select
    from apps.api.mp_action_models import MPAction
    from apps.api.services.mp_action_worker import provider_session, step
    engine = create_engine(url)
    identity, provider = sys.argv[2:4]
    with provider_session(engine, provider) as db:
        assert db is not None, 'Provider busy'
        active = list(db.scalars(select(MPAction).where(MPAction.provider == provider, MPAction.status.in_(('confirmed', 'running')))))
        assert len(active) == 1 and active[0].id == identity and active[0].payload['text'].startswith('P11:'), 'Only the P11 action may run'
        def forbidden(*args, **kwargs):
            raise AssertionError('No marketplace executor may be created')
        assert step(db, provider, executor_factory=forbidden) == 'dry_run_ok'
    engine.dispose()
    print('dry_run_ok; external_requests=0')
elif sys.argv[1] == '--reconcile':
    from sqlalchemy import create_engine, select, text
    from sqlalchemy.orm import Session
    from apps.api.main import app  # register models, do not run lifespan
    from apps.api.local_account_models import LocalAccount
    from apps.api.services.platform_snapshots import current_actor
    from apps.api.services import platform_feedback, reviews_v2, questions_v2
    engine = create_engine(url)
    with Session(engine) as db:
        db.execute(text('SET TRANSACTION READ ONLY'))
        account = db.scalar(select(LocalAccount).where(LocalAccount.login == 'stand-head'))
        user = current_actor(db, 'local:' + account.id, account.tenant_id)
        results = {'read_only': db.scalar(text('SHOW transaction_read_only')), 'external_requests': 0, 'providers': [],
            'deadline_filter_counts': {str(flag): len(platform_feedback.listing(db, user, overdue=flag)['items']) for flag in (True, False)}}
        for provider in ('wb', 'ozon', 'ym'):
            counts = {}
            for kind in ('review', 'question'):
                cursor, count = None, 0
                while True:
                    page = platform_feedback.listing(db, user, provider=provider, kind=kind, unanswered=True, limit=100, cursor=cursor)
                    count += len(page['items'])
                    cursor = page['next_cursor']
                    if not cursor:
                        break
                counts[kind] = count
            legacy_reviews = reviews_v2.overview(db, user, provider_filter=provider)['summary']['open']
            # Legacy questions support WB/Ozon only; filter the same service's items.
            legacy_questions = questions_v2.overview(db, user)
            channel = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'ЯМ'}[provider]
            waiting = legacy_questions.get('waiting', [])
            old_questions = sum(i['channel'] == channel for i in waiting)
            results['providers'].append(dict(provider=provider, feedback=counts, legacy_reviews=legacy_reviews,
                legacy_questions=old_questions if provider != 'ym' else None,
                review_match=counts['review'] == legacy_reviews,
                question_match=counts['question'] == old_questions if provider != 'ym' else None))
        Path(sys.argv[2]).write_text(json.dumps(results, ensure_ascii=False, indent=2) + '\n')
        db.rollback()
    engine.dispose()
    print('Reconciliation saved; read-only; external_requests=0')
