"""Weekly sales report to Telegram.

  preview [--until D]             print the compact message without sending
  chats                           groups, topics and people that wrote to the bot (targets)
  send [--until D] [--final] [--force]

Cron runs `send` on Monday mornings several times. A run while the month's
sales are still loading waits for the next one; `--final` (the last run)
sends anyway with a warning in the message. A chat gets the report for a
week once (audit `telegram.weekly_report_sent`); `--force` sends again.
Settings: TELEGRAM_BOT_TOKEN, TELEGRAM_REPORT_CHAT_IDS (comma separated chat
ids, `chat:topic` for a topic of a forum group), optional TELEGRAM_API_URL,
tenant in MARKETPLACE_TENANT_ID. In a group the bot needs the right to post.
When the admin turns on the AI task «Комментарий к отчёту в Telegram», `send`
adds two or three sentences from Codex under the totals (figures checked against
the report); without it, or on any AI failure, the report goes out as before.
`preview --ai` shows the comment too.
"""
import argparse
import asyncio
import json
import os
import re
import sys
from datetime import date
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from apps.api.database import require_current_schema
from apps.api.models import Audit
from apps.api.services import telegram_report as tg
from apps.api.services import telegram_report_settings as configured_settings, telegram_report_delivery

ACTION = 'telegram.weekly_report_sent'


def settings():
    token = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
    if not re.fullmatch(r'\d+:[\w-]{20,}', token): raise SystemExit('TELEGRAM_BOT_TOKEN is missing or malformed')
    return token, os.environ.get('TELEGRAM_API_URL') or tg.API


def sent_chats(db, tenant, week):
    rows = db.scalars(select(Audit.detail).where(Audit.tenant_id == tenant, Audit.action == ACTION))
    return {str(d.get('chat_id')) for d in rows if d and d.get('week') == week}


def ai_comment(engine, tenant, week):
    from apps.api.services import ai_jobs
    from apps.api.services.ai_codex import CodexProvider
    try:
        result = asyncio.run(ai_jobs.system_draft(sessionmaker(bind=engine), {'codex': CodexProvider()}, tenant,
                                                  'weekly_comment', str(week), 'system:telegram-report'))
    except Exception as error:  # the report never waits on the comment
        print(json.dumps({'week': str(week), 'ai_comment': 'failed', 'error': type(error).__name__}), file=sys.stderr)
        return None
    return (result or {}).get('comment')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('operation', choices=('preview', 'chats', 'send'))
    parser.add_argument('--until', type=date.fromisoformat, help='last day (Sunday) of the week; last Sunday by default')
    parser.add_argument('--plain', action='store_true', help='compatibility flag: all previews use compact HTML')
    parser.add_argument('--final', action='store_true', help='send even if the sales are not fully loaded')
    parser.add_argument('--force', action='store_true', help='send again to chats that already got this week')
    parser.add_argument('--ai', action='store_true', help='preview: add the AI comment when the task is on')
    args = parser.parse_args()
    if args.operation == 'chats':
        from apps.api.services.telegram_report_bot import menu_enabled
        if menu_enabled():raise SystemExit('Интерактивное меню уже получает обновления; режим chats отключён, чтобы не конкурировать с меню')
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
        configured=configured_settings.latest(db,tenant)
        if configured is not None:
            if args.operation=='preview':
                options=configured_settings.options(configured)
                owner=configured_settings.owner_actor(db,configured)
                report=tg.report(db,tenant,args.until or configured_settings.until_for(options),settings=options,user=owner)
                print(tg.plain_html(report))
                return 0
            # Configured cron and the normal worker share durable claims. Force
            # can request the current window outside its slot, but never resends
            # an uncertain or already claimed delivery.
            db.close()
            result=telegram_report_delivery.run_configured(engine,tenant,until_override=args.until,manual=bool(args.force or args.until))
            print(json.dumps(result,ensure_ascii=False))
            return 1 if result.get('failed') or result.get('unknown') else 0
        report = tg.report(db, tenant, args.until)
        if args.operation == 'preview':
            if args.ai and (comment := ai_comment(engine, tenant, report['until'])): report['comment'] = comment
            print(tg.plain_html(report))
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
        if comment := ai_comment(engine, tenant, week): report['comment'] = comment
        failed = 0
        for chat in targets:
            try: method = tg.send(token, chat, report, base=base)
            except (tg.TelegramError, OSError) as error:
                failed += 1
                print(json.dumps({'week': week, 'chat_id': chat, 'status': 'failed', 'error': str(error)}, ensure_ascii=False))
                continue
            db.add(Audit(tenant_id=tenant, actor='system:telegram-report', action=ACTION,
                         detail={'week': week, 'chat_id': chat, 'method': method, 'complete': report['complete'],
                                 'ai_comment': bool(report.get('comment'))}))
            db.commit()
            print(json.dumps({'week': week, 'chat_id': chat, 'status': 'sent', 'method': method}))
        return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
