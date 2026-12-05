"""CSV and JSON adapters over the platform's authorized read projections."""
import csv
import io
import json
import re
from decimal import Decimal

from fastapi import HTTPException, Response
from fastapi.encoders import jsonable_encoder

from ..report_models import SavedReport
from ..report_schemas import Query
from ..security import permissions
from . import ai_tables, platform_core, platform_exports, platform_tasks, pnl, reports_v3, stock_v2, xlsx_export as xl
from .ai_table_import import export_rows
from .audit import log
from .external_tokens import DATASETS, SCOPES


def select_fields(rows, keys):
    return [[row.get(key) for key in keys] for row in rows]


def sales(db, user, period, provider):
    from .product_names import catalog_names

    window = platform_core.period(period, db, user)
    metrics = ['units', 'orders', 'returns', 'revenue_operational']
    rows, _ = platform_core.aggregate(db, user, window, dimensions=('day', 'sku', 'provider'),
                                      provider=provider, metrics=metrics)
    # The existing aggregation also emits provider-only coverage rows.
    rows = [row for row in rows if row['dimensions']['sku'] is not None]
    xl.check_rows(len(rows))
    names = catalog_names(db, user['tenant_id'], (row['dimensions']['sku'] for row in rows))
    values = []
    for row in sorted(rows, key=lambda row: tuple(str(row['dimensions'][k]) for k in ('day', 'sku', 'provider'))):
        info = row['dimensions']
        cells = [row['metrics'][metric] for metric in metrics]
        values.append([info['day'], info['sku'], names.get(info['sku']), info['provider'],
                       *(cell['value'] for cell in cells), *(cell.get('reason') for cell in cells)])
    return ['day', 'sku_id', 'sku', 'provider', *metrics, *(key + '_reason' for key in metrics)], values


def stock(db, user, provider):
    keys = ['id', 'code', 'name', 'provider', 'available', 'snapshot_on', 'quantity_complete', 'stale']
    return keys, select_fields(stock_v2.overview(db, user, provider)['products'], keys)


def finance_months(months):
    values = months.split(',')
    if not 1 <= len(values) <= 12 or len(set(values)) != len(values):
        raise HTTPException(422, 'Выберите от 1 до 12 разных месяцев')
    for month in values:
        pnl.month_dates(month)
    return sorted(values)


def finance(db, user, months):
    keys = ['code', 'label', 'amount', 'sign', 'complete', 'reason']
    rows = [[month, *row] for month in finance_months(months)
            for row in select_fields(pnl.report(db, user, month)['rows'], keys)]
    return ['month', *keys], rows


def tasks(db, user):
    keys = ['id', 'title', 'role', 'assignee_id', 'status', 'priority', 'source', 'due_at']
    query = platform_tasks.listing_query(db, user, status='all')
    items = list(db.scalars(query.limit(xl.MAX_ROWS + 1)))
    xl.check_rows(len(items))
    items.sort(key=lambda task: (task.created_at, task.id))
    return keys, [[getattr(task, key) for key in keys] for task in items]


def table(db, user, identity):
    columns, rows = export_rows(db, user, ai_tables.table(db, user, identity))
    values = []
    for row in rows:
        cells = [row['cells'].get(col.key) for col in columns]
        values.append([format(Decimal(value) / 100, 'f') if col.type == 'money' and value is not None else value
                       for col, value in zip(columns, cells)])
    return [col.title for col in columns], values


def report(db, user, identity):
    doc = reports_v3.document(db, user, SavedReport, identity)
    book = xl.workbook()
    platform_exports.report_sheet(book, db, user, Query.model_validate(doc.query), doc.name, f'report.{doc.id}.table')
    headings, *rows = book.worksheets[0].values
    return headings, rows


def csv_cell(value):
    if value is None:
        return ''
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    # Sheets and desktop spreadsheets can interpret a CSV cell as a formula.
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
        if not re.fullmatch(r'-[0-9]+(?:\.[0-9]+)?', value):
            return "'" + value
    return value


def render(db, user, dataset, fmt, *, period, provider, months, identity, head=False):
    if dataset not in DATASETS:
        raise HTTPException(404, 'Набор данных не найден')
    if SCOPES[DATASETS[dataset]] not in permissions(user):
        raise HTTPException(403, 'Недостаточно прав на набор данных')
    platform_core.authorize(user, SCOPES[DATASETS[dataset]])
    if dataset in {'table', 'report'} and not identity:
        raise HTTPException(422, 'Укажите идентификатор сохранённой таблицы или отчёта')
    media_type = 'text/csv' if fmt == 'csv' else 'application/json'
    headers = {'Content-Disposition': f'attachment; filename="{dataset}.{fmt}"',
               'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'}
    if head:
        if dataset == 'sales':
            platform_core.period(period, db, user)
        elif dataset == 'pnl' and months:
            finance_months(months)
        elif dataset == 'table':
            ai_tables.table(db, user, identity)
        elif dataset == 'report':
            reports_v3.document(db, user, SavedReport, identity)
        response = Response(media_type=media_type, headers=headers)
        # A HEAD response may omit an unknown representation length.
        del response.headers['Content-Length']
        return response

    columns, rows = {
        'sales': lambda: sales(db, user, period, provider),
        'stock': lambda: stock(db, user, provider),
        'pnl': lambda: finance(db, user, months or platform_core.period('30d', db, user).until.strftime('%Y-%m')),
        'tasks': lambda: tasks(db, user),
        'table': lambda: table(db, user, identity),
        'report': lambda: report(db, user, identity),
    }[dataset]()
    xl.check_rows(len(rows))
    rows = jsonable_encoder(rows, custom_encoder={Decimal: str})
    if fmt == 'csv':
        output = io.StringIO(newline='')
        writer = csv.writer(output)
        writer.writerow([csv_cell(col) for col in columns])
        writer.writerows([csv_cell(cell) for cell in row] for row in rows)
        content = output.getvalue().encode('utf-8')
    else:
        content = json.dumps({'columns': list(columns), 'rows': rows,
                              'reason': None if rows else 'Нет данных в источнике за выбранный период'},
                             ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(content) > xl.MAX_BYTES:
        raise HTTPException(422, 'Выгрузка превышает 5 МиБ. Сократите период.')
    detail = {'dataset': dataset, 'format': fmt, 'rows': len(rows)}
    if '_read_token_id' in user:
        detail['token_id'] = user['_read_token_id']
    log(db, user, 'external_data.exported', detail)
    db.commit()
    return Response(content, media_type=media_type, headers=headers)
