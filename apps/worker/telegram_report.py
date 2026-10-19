"""Weekly sales report to Telegram.

  preview [--until D] [--plain]   print the message without sending
  chats                           groups, topics and people that wrote to the bot (targets)
  send [--until D] [--final] [--force]

Cron runs `send` on Monday mornings several times. A run while the week's
sales are still loading waits for the next one; `--final` (the last run)
sends anyway with a warning in the message. A chat gets the report for a
week once (audit `telegram.weekly_report_sent`); `--force` sends again.
Settings: TELEGRAM_BOT_TOKEN, TELEGRAM_REPORT_CHAT_IDS (comma separated chat
ids, `chat:topic` for a topic of a forum group), optional TELEGRAM_API_URL,
tenant in MARKETPLACE_TENANT_ID. In a group the bot needs the right to post.
"""
import argparse
import json
import os
import re
import sys
from datetime import date
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.database import require_current_schema
from apps.api.models import Audit
from apps.api.services import telegram_report as tg

ACTION = 'telegram.weekly_report_sent'


def settings():
    token = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
    if not re.fullmatch(r'\d+:[\w-]{20,}', token): raise SystemExit('TELEGRAM_BOT_TOKEN is missing or malformed')
    return token, os.environ.get('TELEGRAM_API_URL') or tg.API


def sent_chats(db, tenant, week):
    rows = db.scalars(select(Audit.detail).where(Audit.tenant_id == tenant, Audit.action == ACTION))
    return {str(d.get('chat_id')) for d in rows if d and d.get('week') == week}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('operation', choices=('preview', 'chats', 'send'))
    parser.add_argument('--until', type=date.fromisoformat, help='last day (Sunday) of the week; last Sunday by default')
    parser.add_argument('--plain', action='store_true', help='preview the plain fallback instead of the rich message')
    parser.add_argument('--final', action='store_true', help='send even if the sales are not fully loaded')
    parser.add_argument('--force', action='store_true', help='send again to chats that already got this week')
    args = parser.parse_args()
    if args.operation == 'chats':
        token, base = settings()
        print(json.dumps(tg.chats(token, base=base), ensure_ascii=False, indent=1))
        return 0
    tenant = os.environ.get('MARKETPLACE_TENANT_ID') or sys.exit('MARKETPLACE_TENANT_ID is required')
    engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True)
    # The report only reads sales, so a migration pending elsewhere (a feature
    # being built) must not silence Monday's report; a missing table still fails loudly.
    try: require_current_schema(engine)
    except RuntimeError as error: print(json.dumps({'warning': str(error)}, ensure_ascii=False), file=sys.stderr)
    with Session(engine) as db:
        report = tg.report(db, tenant, args.until)
        if args.operation == 'preview':
            print(tg.plain_html(report) if args.plain else tg.rich_html(report))
            return 0
        token, base = settings()
        targets = [c.strip() for c in os.environ.get('TELEGRAM_REPORT_CHAT_IDS', '').split(',') if c.strip()]
        if not targets: sys.exit('TELEGRAM_REPORT_CHAT_IDS is empty: run `chats` after writing to the bot')
        week = report['until']
        if not args.force: targets = [c for c in targets if c not in sent_chats(db, tenant, week)]
        if not targets:
            print(json.dumps({'week': week, 'status': 'already_sent'}))
            return 0
        if not report['complete'] and not (args.final or args.force):
            print(json.dumps({'week': week, 'status': 'waiting_for_sales'}))
            return 0
        failed = 0
        for chat in targets:
            try: method = tg.send(token, chat, report, base=base)
            except (tg.TelegramError, OSError) as error:
                failed += 1
                print(json.dumps({'week': week, 'chat_id': chat, 'status': 'failed', 'error': str(error)}, ensure_ascii=False))
                continue
            db.add(Audit(tenant_id=tenant, actor='system:telegram-report', action=ACTION,
                         detail={'week': week, 'chat_id': chat, 'method': method, 'complete': report['complete']}))
            db.commit()
            print(json.dumps({'week': week, 'chat_id': chat, 'status': 'sent', 'method': method}))
        return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
