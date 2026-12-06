"""Finance input adapters; posting, dated costs and source matching stay in core."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid5
import base64
import binascii

from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import select, func

from ..models import now, SKU
from ..opex_models import CashMonthlyPlan, CashImport
from ..calculation_models import ProductCostVersion
from ..calculation_schemas import CalculationCostInput
from . import cash_ledger, cash_import, pnl, calculation_center as calculations
from .operations import claim
from .audit import log


def decode_file(content):
    try:
        data = base64.b64decode(content, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(422, 'Некорректный файл') from None
    if not data or len(data) > 5 * 1024 * 1024:
        raise HTTPException(422, 'Размер файла — от 1 байта до 5 МиБ')
    return data


def import_preview(db, user, body):
    try:
        parsed = cash_import.read_statement(decode_file(body.content), body.filename,
                                            cash_import.digest({'filename': body.filename}))
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(422, str(exc)) from None
    # X14 normalization can name an active custom article by its stable key.
    # Keep the established statement parser and posting validation unchanged.
    from . import cash_categories
    custom = {r.code: r for r in db.scalars(select(cash_categories.CashCategory).where(
        cash_categories.CashCategory.tenant_id == user['tenant_id'], cash_categories.CashCategory.active.is_(True)))}
    for operation in parsed['operations']:
        key = operation.get('source', {}).get('label')
        if operation['kind'] != 'unclassified' or key not in custom: continue
        category = cash_categories.spec(db, user['tenant_id'], key)
        if category['kind'] == 'salary': cash_ledger.payroll_required(db, user)
        if cash_categories.allows_direction(category, operation['direction']):
            operation.update(category_code=key, category=category['name'], kind=category['kind'],
                             review=bool(operation.get('issues')) or not operation.get('period'))
    cash_ledger.ledger_lock(db, user['tenant_id'])
    row = cash_ledger.save_preview(db, user, body.filename, parsed)
    return import_detail(db, user, row.id)


def import_detail(db, user, identity):
    row = db.scalar(select(CashImport).where(CashImport.tenant_id == user['tenant_id'], CashImport.id == identity))
    if row is None or row.snapshot.get('bank_statement'):
        raise HTTPException(404, 'Импорт не найден')
    result = cash_ledger.preview_summary(db, user, row)
    # Bank evidence can contain payroll even when its article is unclassified.
    # Preserve the core's separate personal grant before exposing source rows.
    if cash_ledger.can_payroll(db, user):
        result['rows'] = row.snapshot['operations']
    else:
        result['rows'] = []
    result['created_at'] = row.created_at
    return result


def plans(db, user, months):
    values = months.split(',')
    if not 1 <= len(values) <= 12 or len(set(values)) != len(values):
        raise HTTPException(422, 'Выберите от 1 до 12 разных месяцев')
    windows = [pnl.month_dates(m) for m in sorted(values)]
    payroll = cash_ledger.can_payroll(db, user)
    query = select(CashMonthlyPlan).where(CashMonthlyPlan.tenant_id == user['tenant_id'],
                                         CashMonthlyPlan.period.in_([w[0] for w in windows]))
    if not payroll:
        query = query.where(CashMonthlyPlan.kind != 'salary', CashMonthlyPlan.category_code != 'salary')
    plan_rows = list(db.scalars(query.order_by(CashMonthlyPlan.period, CashMonthlyPlan.id)))
    from ..opex_models import OpexEntry as Entry
    entries = list(db.scalars(cash_ledger.visible_query(db, user).where(
        Entry.day >= windows[0][0], Entry.day <= windows[-1][1])))
    matrix = []
    for start, end in windows:
        kinds = {r.kind for r in plan_rows if r.period == start} | {r.kind for r in entries if start <= r.day <= end and r.direction == 'out'}
        for kind in sorted(kinds):
            if kind=='transfer':continue
            pp = [r for r in plan_rows if r.period == start and r.kind == kind]
            actual = [r for r in entries if start <= r.day <= end and r.kind == kind and not r.planned and not r.review and r.direction == 'out']
            matrix.append({'month': str(start)[:7], 'kind': kind,
                           'plan': pnl.money(sum((r.amount for r in pp), Decimal(0))) if pp else None,
                           'actual': pnl.money(sum((r.amount for r in actual), Decimal(0))) if actual else None})
    weeks = defaultdict(list)
    for r in entries:
        if str(r.day)[:7] in values:
            monday = r.day - timedelta(days=r.day.weekday())
            weeks[str(monday)].append(cash_ledger.present(r))
    flows, forecast = cash_ledger.marketplace_cashflow(db, user, windows[0][0], windows[-1][1])
    return {'items': [{'id': r.id, 'version': r.version, 'month': str(r.period)[:7], 'amount': pnl.money(r.amount),
                       'category_code': r.category_code, 'category': r.category if payroll or r.kind != 'unclassified' else 'Без статьи',
                       'kind': r.kind} for r in plan_rows], 'matrix': matrix,
            'weeks': [{'since': week, 'items': items} for week, items in sorted(weeks.items())],
            'payroll_access': payroll, 'basis': 'payment_day',
            'cashflow': flows, 'forecast': forecast}


def save_plan(db, user, identity, body):
    from .cash_categories import spec
    cash_ledger.ledger_lock(db, user['tenant_id'])
    start, _ = pnl.month_dates(body.month)
    from .pnl_period_lock import assert_month_open
    assert_month_open(db, user['tenant_id'], start)
    category = spec(db, user['tenant_id'], body.category_code)
    if not category or not category['active'] or category['direction'] not in ('out', 'both'):
        raise HTTPException(422, 'Выберите действующую статью расхода')
    if category['kind'] == 'salary':
        cash_ledger.payroll_required(db, user)
    row = db.scalar(select(CashMonthlyPlan).where(CashMonthlyPlan.tenant_id == user['tenant_id'], CashMonthlyPlan.id == str(identity)).with_for_update())
    if row:
        assert_month_open(db, user['tenant_id'], row.period)
        if row.kind == 'salary' or row.category_code == 'salary':
            cash_ledger.payroll_required(db, user)
            # Plans have no private revision table like cash entries. Keep a
            # payroll row inside its grant boundary after an amount/date edit.
            if category['kind'] != 'salary':
                raise HTTPException(422, 'Зарплатную строку нельзя перевести в общедоступную статью')
        if body.version == 0:
            if row.version == 1 and (row.period, row.category_code, row.amount) == (start, body.category_code, body.amount):
                return {'id': row.id, 'version': row.version, 'unchanged': True}
            raise HTTPException(409, 'Ключ плана уже использован')
        claim(db, row, body.version)
        row.source = {**row.source, 'manual_override': True}
    else:
        if body.version:
            raise HTTPException(409, 'Строка плана изменилась — обновите')
        row = CashMonthlyPlan(id=str(identity), tenant_id=user['tenant_id'], source_key=cash_import.digest({'manual_plan': str(identity)}),
                              source={'manual': True}, issues=[])
        db.add(row)
    row.period, row.category_code, row.category, row.kind, row.amount = start, body.category_code, category['name'], category['kind'], body.amount
    db.flush()
    log(db, user, 'cash.monthly_plan_saved', {'id': row.id, 'version': row.version})
    return {'id': row.id, 'version': row.version, 'unchanged': False}


def cost_history(db, user, identity):
    calculations.product(db, user, identity)
    return {'items': [calculations.cost_dict(r) for r in db.scalars(select(ProductCostVersion).where(
        ProductCostVersion.tenant_id == user['tenant_id'], ProductCostVersion.sku_id == identity)
        .order_by(ProductCostVersion.version.desc()))]}


def cost_file_preview(db, user, body):
    MAX_RATIO = 250
    from zipfile import ZipFile, BadZipFile
    data = decode_file(body.content)
    try:
        with ZipFile(BytesIO(data)) as archive:
            parts = archive.infolist()
            if len(parts) > 200 or sum(p.file_size for p in parts) > 20 * 1024 * 1024 or any(p.file_size > max(p.compress_size, 1) * MAX_RATIO for p in parts):
                raise ValueError('Слишком большой распакованный файл')
        book = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
        sheet = book.active
        rows = list(sheet.iter_rows(max_row=1002, max_col=4, values_only=True))
        book.close()
        if len(rows) > 1001:
            raise ValueError('Не более 1000 SKU за одну загрузку')
        if not rows or tuple(rows[0][:2]) != ('SKU', 'Себестоимость'):
            raise ValueError('Первые колонки: SKU, Себестоимость. Суммы — числа, без формул')
    except (ValueError, KeyError, BadZipFile, OSError) as exc:
        raise HTTPException(422, str(exc)) from None
    codes = [str(r[0]).strip() for r in rows[1:] if r[0] is not None]
    skus = {r.code: r for r in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.code.in_(codes)))}
    versions = dict(db.execute(select(ProductCostVersion.sku_id, func.max(ProductCostVersion.version)).where(
        ProductCostVersion.tenant_id == user['tenant_id'], ProductCostVersion.sku_id.in_([r.id for r in skus.values()]))
        .group_by(ProductCostVersion.sku_id)).all())
    items = []
    for index, row in enumerate(rows[1:], 2):
        if all(v is None for v in row):
            continue
        code = str(row[0] or '').strip()
        sku = skus.get(code)
        error = 'SKU не найден' if sku is None else 'SKU повторяется в файле' if codes.count(code) > 1 else None
        try:
            value = Decimal(str(row[1]).replace(',', '.'))
            if not value.is_finite() or not 0 < value <= 1000000000 or value.as_tuple().exponent < -6:
                raise ValueError()
        except (ValueError, ArithmeticError):
            value, error = None, 'Нужна положительная стоимость с точностью до 6 знаков'
        items.append({'line': index, 'code': code, 'sku_id': sku.id if sku else None, 'before': pnl.money(sku.cost) if sku else None,
                      'amount': str(value) if value is not None else None, 'expected_version': versions.get(sku.id, 0) if sku else 0,
                      'error': error})
    return {'items': items, 'preview_hash': cash_import.digest(items)}


def apply_cost_file(db, user, body):
    from ..calculation_models import CalculationRecord
    fingerprint = calculations.digest({'actor': user['id'], 'body': body.model_dump(mode='json')})
    receipt = db.scalar(select(CalculationRecord).where(CalculationRecord.tenant_id == user['tenant_id'],
        CalculationRecord.request_key == str(body.request_key)))
    if receipt:
        if receipt.kind != 'cost_confirmation' or receipt.request_hash != fingerprint:
            raise HTTPException(409, 'Ключ запроса уже использован')
        return receipt.snapshot
    preview = cost_file_preview(db, user, body)
    if preview['preview_hash'] != body.preview_hash:
        raise HTTPException(409, 'Себестоимость изменилась — повторите предпросмотр')
    if not preview['items'] or any(r['error'] for r in preview['items']):
        raise HTTPException(422, 'Исправьте ошибки файла перед применением')
    results = []
    for r in sorted(preview['items'], key=lambda r: r['sku_id']):
        payload = CalculationCostInput(expected_version=r['expected_version'], effective_on=body.effective_on, state='confirmed',
            unit='ед. каталога', source_ref=body.note, request_key=uuid5(body.request_key, r['sku_id']),
            lines=[{'label': 'Себестоимость из файла', 'kind': 'product', 'quantity': '1', 'unit_price': r['amount'],
                    'unit': 'ед. каталога', 'source_ref': body.note}])
        results.append(calculations.save_cost(db, user, r['sku_id'], payload))
    result = {'items': results}
    db.add(CalculationRecord(tenant_id=user['tenant_id'], sku_id=None, kind='cost_confirmation',
        request_key=str(body.request_key), request_hash=fingerprint, fingerprint=calculations.digest(result),
        snapshot=result, created_by=user['id']))
    db.flush()
    return result


def workbook(db, user, title, headings, rows, money_columns, conditions, *, filename, filters, table_view=False):
    from . import xlsx_export as xl
    book = xl.workbook()
    columns = list(range(1, len(headings) + 1))
    available, defaults = None, None
    if table_view:
        headings = list(headings)
        if filters['kind'] == 'unit':
            for index, name in {5: 'Стоимость единицы', 6: 'Расходы на единицу', 7: 'Прибыль на единицу'}.items(): headings[index] = name
            available = [2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
            defaults = [2, 3, 4, 5, 6, 7, 11]
            rows = [[xl.human(value) if i == 3 else value for i, value in enumerate(row)] for row in rows]
        elif filters['kind'] == 'expenses':
            headings[0], headings[3], headings[5] = 'Дата', 'Статья расходов', 'Комментарий и основание'
            available, defaults = columns, [1, 3, 4, 5, 6]
        elif filters['kind'] == 'calendar':
            headings[1] = 'Название'
            available, defaults = columns, columns
            rows = [[row[0], xl.human(row[1]), *row[2:]] for row in rows]
    from .platform_table_export import columns as displayed
    table_id = {'pnl': 'finance.pnl.1', 'structure': 'finance.readouts.1', 'unit': 'finance.readouts.3',
                'expenses': 'finance.expenses.1', 'calendar': 'finance.calendar.2'}.get(filters.get('kind'))
    if table_id:
        names = dict(enumerate(headings, 1))
        aliases = {i: {'Дата платежа': ['Дата'], 'Статья': ['Статья расходов'],
                       'Комментарий': ['Комментарий и основание'], 'Себестоимость': ['Стоимость единицы'],
                       'Расходы': ['Расходы на единицу'], 'Прибыль': ['Прибыль на единицу']}.get(label, []) for i, label in names.items()}
        columns = displayed(db, user, table_id, columns, names, aliases=aliases, known=set(available) if available else None, default_visible=defaults)
        rows = [[row[i - 1] for i in columns] for row in rows]
    kinds = {i: 'money' for i in money_columns}
    kinds.update({i: 'percent' for i, heading in enumerate(headings, 1) if '%' in heading})
    xl.sheet(book, title, rows, columns, dict(enumerate(headings, 1)), kinds=kinds)
    return xl.finish(db, user, book, filename, conditions, action='platform.finance.exported', filters=filters)


def invalidate(db, user):
    """Discard old financial payloads in the same transaction as the audited write.

    Next read rebuilds through the regular snapshot ACL/lease path, even on a
    stand without a worker. All access variants are invalidated together.
    """
    from sqlalchemy import update, null
    from ..platform_snapshot_models import PlatformReadSnapshot as Snapshot
    db.execute(update(Snapshot).where(Snapshot.tenant_id == user['tenant_id'],
        Snapshot.kind.in_(('pnl_month', 'product_economics', 'expense_structure')))
        .values(payload=null(), computed_at=None, requested_at=now(), lease_token=None, lease_until=None))
