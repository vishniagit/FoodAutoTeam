"""Сверить расчёт «Аналитики площадок» с Team View в режиме чтения."""
import argparse
from collections import Counter
from datetime import date
import os
from pathlib import Path
import sys

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apps.api.marketplace_work_models import MarketplaceAccount
from apps.api.services.finance_sources_download import SourceDownloadError
from apps.api.services.marketplace_analytics_data import load_offers
from apps.api.services.marketplace_analytics_reconciliation import owner_loader, read_book, reconcile
from apps.api.services.marketplace_analytics_rules import PARAMS, PARAMS_VERSION
from apps.api.services.marketplace_analytics_worker import calculate_views


def check(engine, tenant, provider, day, tables, blocks):
    with Session(engine, autoflush=False) as db:
        db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        accounts = {row.id: row for row in db.scalars(select(MarketplaceAccount).where(
            MarketplaceAccount.tenant_id == tenant, MarketplaceAccount.provider == provider))}
        if not accounts:
            raise LookupError('Для указанной команды нет кабинета этой площадки.')
        offers = load_offers(db, tenant, list(accounts))
        views, _ = calculate_views(db, tenant, provider, accounts, offers, day, replay_stock=True)
        return reconcile(provider, views, tables, blocks)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider', choices=PARAMS, required=True)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--date', type=date.fromisoformat, help='Дата снимка ГГГГ-ММ-ДД. По умолчанию берётся из xlsx.')
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--xlsx', type=Path)
    source.add_argument('--sheet-id', help='Скачать xlsx из Google Sheets.')
    args = parser.parse_args(argv)

    try:
        url = make_url(os.environ.get('DATABASE_URL', ''))
    except ArgumentError:
        parser.error('Укажите PostgreSQL DATABASE_URL в окружении.')
    if url.get_backend_name() != 'postgresql':
        parser.error('Требуется PostgreSQL DATABASE_URL.')

    try:
        if args.xlsx is not None:
            day, tables, blocks = read_book(args.xlsx, args.provider)
        else:
            day, tables, blocks = owner_loader(args.sheet_id, args.provider, temp_prefix='codex-A16b-sheet-', temp_dir='/tmp')
    except SourceDownloadError as exc:
        parser.error(f'Не удалось скачать xlsx из Google Sheets ({exc.code}).')
    except (ValueError, LookupError, StopIteration, OSError):
        parser.error('Не удалось прочитать xlsx указанной площадки.')
    if args.date is not None and args.date != day:
        parser.error(f'В xlsx дата {day}, запрошена дата {args.date}.')

    engine = create_engine(url, connect_args={'options': '-c default_transaction_read_only=on'})
    try:
        result = check(engine, args.tenant, args.provider, day, tables, blocks)
    except LookupError as exc:
        parser.error(str(exc))
    except SQLAlchemyError:
        parser.error('Не удалось выполнить запросы в режиме чтения.')
    finally:
        engine.dispose()

    print(f'{args.provider.upper()} | {day} | параметры v{PARAMS_VERSION}')
    print('Лист\tБлок\tКолонка\tСовпало\tСравнено')
    for column in result['columns']:
        print(*(column[key] for key in ('sheet', 'block', 'column', 'matched', 'checked')), sep='\t')
    print('Лист\tБлок\tГде отсутствует\tСтрок')
    missing = Counter((row['sheet'], row['block'], row['missing_in']) for row in result['missing'])
    for (sheet, block, side), count in sorted(missing.items()):
        print(sheet, block, {'sheet': 'xlsx', 'platform': 'платформа'}[side], count, sep='\t')


if __name__ == '__main__':
    main()
