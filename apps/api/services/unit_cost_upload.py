"""Unit economics workbook → confirmed dated COGS, as one reviewed upload.

The sheet is found by its header (a code column and a «Себестоимость» column),
so a corrected copy of the team workbook or a two-column CSV both work. Rows
become calculation evidence and confirmed cost versions through the same CAS,
audit and catalog publication as the manual group confirmation.
"""
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from uuid import uuid5
from fastapi import HTTPException
from sqlalchemy import func, select
from ..models import SKU
from ..calculation_models import CalculationSourceRow as Row, CalculationRecord as Record
from ..calculation_schemas import BulkCostInput
from ..marketplace_work_models import MarketplaceFact as Fact
from . import calculation_center as center
from .calculation_import import canonical, decimal_value

HEADER_ROWS = 10
CODE = re.compile(r'^(код\s*sku.*|код\s*товара|код|артикул|sku|code)$')
COST = re.compile(r'^(себестоимость.*|себес.*|cost)$')
NAME = re.compile(r'^(наименование|название|товар|name)$')
STATUS = re.compile(r'^(статус|status)$')
PREFERRED = 'юнит прогноз вбозон'
GROUP = 100


def header_key(value):
    return re.sub(r'\s+', ' ', str(value or '').replace('\xa0', ' ')).strip().casefold()


def detect(book):
    """Every sheet with a code and a cost header, with its usable rows."""
    sheets = []
    for sheet in book['sheets']:
        for row in sheet['rows'][:HEADER_ROWS]:
            columns = {}
            for cell in row['cells']:
                key, column = header_key(cell.get('v')), re.sub(r'\d', '', cell['cell'])
                for field, pattern in (('code', CODE), ('cost', COST), ('name', NAME), ('status', STATUS)):
                    if field not in columns and pattern.match(key): columns[field] = column
            if 'code' not in columns or 'cost' not in columns: continue
            rows = []
            for data in sheet['rows']:
                if data['r'] <= row['r']: continue
                cells = {re.sub(r'\d', '', c['cell']): c.get('v') for c in data['cells']}
                code = canonical(cells.get(columns['code']))
                if not code or not re.fullmatch(r'[0-9A-Za-zА-Яа-я._-]{3,64}', code): continue
                raw_cost = cells.get(columns['cost'])
                rows.append({'line': data['r'], 'code': code, 'name': str(cells.get(columns.get('name')) or '')[:500],
                             'status': str(cells.get(columns.get('status')) or '')[:100], 'cost': decimal_value(raw_cost),
                             'source_cost': None if raw_cost is None else str(raw_cost)[:40]})
            if rows: sheets.append({'name': sheet['name'], 'header_line': row['r'], 'columns': columns, 'rows': rows})
            break
    if not sheets: raise ValueError('Не найден лист с колонками «Код SKU» и «Себестоимость»')
    sheets.sort(key=lambda s: (s['name'].strip().casefold() != PREFERRED, -len(s['rows'])))
    return sheets


def history_start(db, tenant, today):
    first = db.scalar(select(func.min(Fact.day)).where(Fact.tenant_id == tenant, Fact.kind.in_(('sales', 'finance'))))
    return min(first, today) if first else today


def money6(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number <= 0 or number > 1000000000: return None
        return number.quantize(Decimal('0.000001'))
    except (InvalidOperation, ValueError): return None


def preview(db, user, body):
    center.allowed(user, 'finance.write'); center.whole_workspace(user)
    today = center.business_today(db, user['tenant_id'])
    effective = body.effective_on or history_start(db, user['tenant_id'], today)
    if effective > today: raise HTTPException(422, 'Будущую стоимость сохраняйте как план')
    skus = {s.code.casefold(): s for s in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']).limit(center.CAP + 1))}
    if len(skus) > center.CAP: raise HTTPException(422, 'Каталог превышает предел сопоставления')
    histories = {}
    for row in center.costs_for(db, user['tenant_id'], [s.id for s in skus.values()]): histories.setdefault(row.sku_id, []).append(row)
    costs = Counter((row.code, money6(row.cost)) for row in body.rows)
    codes = Counter(row.code for row in body.rows)
    items, seen = [], set()
    for row in body.rows:
        sku, value = skus.get(row.code.casefold()), money6(row.cost)
        history = histories.get(sku.id, []) if sku else []
        current = center.dated_cost(history, effective)
        later = [r for r in history if r.state == 'confirmed' and r.effective_on > effective]
        item = {'line': row.line, 'code': row.code, 'name': row.name, 'cost': None if value is None else format(value, 'f'),
                'sku_id': sku.id if sku else None, 'sku_name': sku.name if sku else None, 'sku_status': sku.status if sku else None,
                'expected_version': max((r.version for r in history), default=0),
                'current': center.math.amount(current.unit_cost, 6) if current else None,
                'later': [{'effective_on': r.effective_on.isoformat(), 'cost': center.math.amount(r.unit_cost, 6)} for r in later],
                'unit': next((r.unit for r in reversed(history) if r.state == 'confirmed'), 'шт')}
        if value is None: item['state'] = 'invalid'
        elif sku is None: item['state'] = 'unmatched'
        elif codes[row.code] > 1 and len([1 for key in costs if key[0] == row.code]) > 1: item['state'] = 'conflict'
        elif row.code in seen: item['state'] = 'repeat'
        elif current is None: item['state'] = 'new'
        elif current.unit_cost == value: item['state'] = 'same'
        else: item['state'] = 'changed'
        if value is not None and sku is not None: seen.add(row.code)
        items.append(item)
    states = Counter(item['state'] for item in items)
    return {'effective_on': effective.isoformat(), 'history_start': history_start(db, user['tenant_id'], today).isoformat(),
            'today': today.isoformat(), 'items': items, 'summary': dict(states),
            'fingerprint': center.digest({'sheet': body.sheet, 'rows': [r.model_dump(mode='json') for r in body.rows], 'effective_on': effective})}


def apply(db, user, body):
    receipt = db.scalar(select(Record).where(Record.tenant_id == user['tenant_id'], Record.request_key == str(body.request_key)))
    if receipt:
        if receipt.kind != 'unit_cost_upload' or receipt.request_hash != center.digest(body.model_dump(mode='json')):
            raise HTTPException(409, 'Ключ запроса уже использован с другими параметрами')
        return {**receipt.snapshot, 'unchanged': True}
    report = preview(db, user, body)
    if report['fingerprint'] != body.fingerprint:
        raise HTTPException(409, 'Себестоимость или файл изменились после проверки. Проверьте предпросмотр ещё раз')
    selected = set(body.codes)
    chosen = [item for item in report['items'] if item['code'] in selected and item['state'] in ('new', 'changed')]
    if len({item['code'] for item in chosen}) != len(selected):
        raise HTTPException(422, 'Можно применить только новые или изменённые строки с найденным товаром')
    effective = report['effective_on']
    rows = [{'sheet': body.sheet[:200], 'source_line': item['line'], 'kind': 'cost', 'code': item['code'], 'name': item['name'] or item['code'],
             'cost': item['cost'], 'unit': item['unit'], 'effective_on': effective,
             'raw': {'code': item['code'], 'name': item['name'], 'cost': next((r.source_cost for r in body.rows if r.line == item['line']), None)},
             'issues': []} for item in chosen]
    batch = center.import_save(db, user, center_import(body, rows, effective))
    stored = {row.source_line: row for row in db.scalars(select(Row).where(Row.tenant_id == user['tenant_id'], Row.import_id == batch['id']))}
    note = (body.note or f'Юнит-экономика «{body.name}», лист «{body.sheet}», действует с {effective}')[:1000]
    saved = []
    for index in range(0, len(chosen), GROUP):
        part = chosen[index:index + GROUP]
        group = BulkCostInput.model_validate({'effective_on': effective, 'note': note, 'request_key': uuid5(body.request_key, str(index)),
            'items': [{'sku_id': item['sku_id'], 'source_row_id': stored[item['line']].id, 'source_version': stored[item['line']].version,
                       'expected_version': item['expected_version'], 'unit': item['unit']} for item in part]})
        saved.extend(center.save_bulk_costs(db, user, group)['items'])
    result = {'import_id': batch['id'], 'applied': len(saved), 'effective_on': effective}
    db.add(Record(tenant_id=user['tenant_id'], sku_id=None, kind='unit_cost_upload', request_key=str(body.request_key),
                  request_hash=center.digest(body.model_dump(mode='json')), fingerprint=center.digest(result), snapshot=result, created_by=user['id']))
    center.log(db, user, 'calculation.unit_costs_applied', {**result, 'request_key': str(body.request_key)})
    db.flush()
    return {**result, 'unchanged': False}


def center_import(body, rows, effective):
    from ..domains.calculation_center import ImportInput
    return ImportInput(name=body.name, source_ref=body.source_ref, rows=rows,
                       metadata={'reader': 'unit-costs-v1', 'sheet': body.sheet, 'effective_on': effective, 'request_key': str(body.request_key)})
