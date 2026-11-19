"""IR23: one real market research run with Codex web search over the shared stand's data, read-only.

Facts are built from the shared stand database (slimteam_stand on 127.0.0.1:5441) inside a read-only
transaction, for the stand's head, for a transient idea that is never written there. The run goes through
the real gateway (grounding, corrective retry) and the real Codex provider; the gateway's budget and
call records live in a throwaway SQLite file. The output JSON is what the IR23 stand imports (--import-run).

    .venv/bin/python tools/ui-check/ir23-real-run.py --out docs/platform/design/ir23-after/real-run-1.json \
        --title 'ПП-мармелад без сахара с коллагеном, 300 г' --category Мармелад
"""
import argparse
import asyncio
import json
import os
import sys
import time
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--title', required=True)
parser.add_argument('--concept', default='')
parser.add_argument('--category', default='')
parser.add_argument('--audience', default='')
parser.add_argument('--price', type=Decimal, default=Decimal(0))
parser.add_argument('--cost', type=Decimal, default=Decimal(0))
parser.add_argument('--login', default='stand-head')
parser.add_argument('--timeout', type=int, default=420)
parser.add_argument('--retries', type=int, default=1)
parser.add_argument('--work', type=Path, default=Path('/tmp/claude-ir23/real'))
args = parser.parse_args()

from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session, sessionmaker
from apps.api.models import Base
from apps.api.ai_models import AIRouteConfig
from apps.api.local_account_models import LocalAccount
from apps.api.security import permissions
from apps.api.connectors import codex_cli
from apps.api.services import ai_jobs, idea_market_research as market
from apps.api.services.ai_codex import CodexProvider
from apps.api.services.ai_gateway import Gateway, GatewayRequest

STAND = 'postgresql+psycopg://vishnia@127.0.0.1:5441/slimteam_stand'
stand = create_engine(STAND)


@event.listens_for(stand, 'connect')
def read_only(connection, _):
    with connection.cursor() as cursor:
        cursor.execute('SET default_transaction_read_only = on')
    connection.commit()


with Session(stand) as db:
    name, port = db.execute(text('select current_database(), inet_server_port()')).one()
    assert (name, port) == ('slimteam_stand', 5441), (name, port)
    account = db.scalar(select(LocalAccount).where(LocalAccount.login == args.login))
    user = {'id': 'local:' + account.id, 'tenant_id': account.tenant_id, 'roles': list(account.roles), 'demo': False}
    from apps.api.services.report_summary import fresh_user
    user = fresh_user(db, user)
    idea = SimpleNamespace(title=args.title, concept=args.concept or args.title, category=args.category, audience=args.audience,
                           price=args.price, cost=args.cost, fees_pct=Decimal(30), min_margin_pct=Decimal(20))
    facts = market.facts_for(db, user, idea, permissions(user))
    db.rollback()
stand.dispose()

prompt = market.prompt(facts)
allowed = ai_jobs.numbers_in(prompt)
print(f'prompt {len(prompt)} chars, {len(allowed)} numbers, finance={"finance.read" in permissions(user)}', flush=True)

args.work.mkdir(parents=True, exist_ok=True)
ledger = args.work / ('ledger-' + str(int(time.time())) + '.sqlite')
local = create_engine('sqlite:///' + str(ledger))
Base.metadata.create_all(local, tables=[t for name, t in Base.metadata.tables.items() if name.startswith('ai_') or name in ('notifications',)])
sessions = sessionmaker(bind=local)
with sessions() as db:
    db.add(AIRouteConfig(tenant_id='real', task_code=market.TASK, data_class='internal', provider='codex', model='codex', region='foreign',
                         enabled=True, timeout_seconds=args.timeout, retries=args.retries, version=1))
    db.commit()
    for scope, key in (('tenant', '*'), ('task', market.TASK), ('user', ai_jobs.user_key('real-run'))):
        ai_jobs.ensure_budget(db, 'real', scope, key)
    db.commit()

attempts = []
original = codex_cli.run


async def recorded(prompt_text, **kwargs):
    started = time.monotonic()
    try:
        text_out, usage, found = await original(prompt_text, **kwargs)
        attempts.append({'seconds': round(time.monotonic() - started, 1), 'pages': len(found), 'usage': usage,
                         'corrective': 'частично отклонён' in prompt_text, 'reply_chars': len(text_out)})
        (args.work / f'reply-{len(attempts)}.txt').write_text(text_out)
        (args.work / f'pages-{len(attempts)}.json').write_text(json.dumps(found, ensure_ascii=False))
        return text_out, usage, found
    except Exception as error:
        attempts.append({'seconds': round(time.monotonic() - started, 1), 'error': type(error).__name__})
        raise


codex_cli.run = recorded
request = GatewayRequest(task_code=market.TASK, data_class='internal', operation='complete', prompt_version='idea_market_research.v1',
                         input_text=prompt, estimated_cost=Decimal('0.01'), allowed_numbers=allowed, idempotency_key='real:' + str(int(time.time())))
started = time.monotonic()
outcome = asyncio.run(Gateway(sessions, {'codex': CodexProvider()}).invoke({'id': 'real-run', 'tenant_id': 'real'}, request, market.MarketReport))
elapsed = round(time.monotonic() - started, 1)
report = outcome.output.model_dump(mode='json') if outcome.output else None
if report: report['totals'] = market.totals(report)
result = {'idea': {'title': args.title, 'concept': idea.concept, 'category': args.category, 'audience': args.audience,
                   'price': float(args.price) or None, 'cost': float(args.cost) or None},
          'model': 'Codex · модель подписки по умолчанию (codex-cli)', 'elapsed_seconds': elapsed, 'attempts': attempts,
          'call': {k: outcome.call.get(k) for k in ('status', 'attempts', 'failure_code', 'latency_ms', 'tokens')},
          'facts': facts, 'finance_numbers': market.finance_numbers(facts), 'report': report}
args.out.parent.mkdir(parents=True, exist_ok=True)
args.out.write_text(json.dumps(result, ensure_ascii=False, indent=1))
print(json.dumps({k: result[k] for k in ('elapsed_seconds', 'attempts', 'call')}, ensure_ascii=False))
if report:
    print('competitors', len(report['competitors']), 'lines', len(report['economics']['lines']), 'pages', len(report['opened_pages']),
          'notes', len(report['notes']), 'decision', report['verdict']['decision'])
