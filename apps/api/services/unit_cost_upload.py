"""Unit economics workbook → confirmed dated COGS, as one reviewed upload.

The sheet is found by its header (a code column and a «Себестоимость» column),
so a corrected copy of the team workbook or a two-column CSV both work. Rows
become calculation evidence and confirmed cost versions through the same CAS,
audit and catalog publication as the manual group confirmation.
"""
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
from .unit_cost_workbook import detect, duplicate_codes
from .product_cost_history import legacy_before
from .calculation_import import decimal_value
GROUP = 100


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
    effective = body.effective_on or (history_start(db, user['tenant_id'], today) if body.whole_history else today)
    if effective > today: raise HTTPException(422, 'Будущую стоимость сохраняйте как план')
    skus = {s.code.casefold(): s for s in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']).limit(center.CAP + 1))}
    if len(skus) > center.CAP: raise HTTPException(422, 'Каталог превышает предел сопоставления')
    histories = {}
    for row in center.costs_for(db, user['tenant_id'], [s.id for s in skus.values()]): histories.setdefault(row.sku_id, []).append(row)
    conflicts = duplicate_codes([r.model_dump() for r in body.rows])
    items, seen = [], set()
    for row in body.rows:
        sku, value = skus.get(row.code.casefold()), money6(row.cost) if row.cost_basis=='total_cost' else None
        history = histories.get(sku.id, []) if sku else []
        current = center.dated_cost(history, effective)
        current_value = current.unit_cost if current else legacy_before(history)
        if current_value is None and sku and not any(r.state == 'confirmed' for r in history) and sku.cost > 0:
            current_value = sku.cost
        later = [r for r in history if r.state == 'confirmed' and r.effective_on > effective]
        item = {'line': row.line, 'code': row.code, 'name': row.name, 'cost': None if value is None else format(value, 'f'),
                'sku_id': sku.id if sku else None, 'sku_name': sku.name if sku else None, 'sku_status': sku.status if sku else None,
                'expected_version': max((r.version for r in history), default=0),
                'current': center.math.amount(current_value, 6) if current_value is not None else None,
                'later': [{'effective_on': r.effective_on.isoformat(), 'cost': center.math.amount(r.unit_cost, 6)} for r in later],
                'unit': next((r.unit for r in reversed(history) if r.state == 'confirmed'), 'шт'),
                'cost_cell':row.cost_cell,'formula':row.formula,'issues':row.issues,'cost_basis':row.cost_basis,'purchase_price':row.purchase_price,
                'edited': bool(row.correction_note) or (row.source_cost is None and value is not None)
                          or (row.source_code is not None and row.source_code != row.code)
                          or (row.source_cost is not None and money6(decimal_value(row.source_cost)) != value)}
        code = row.code.casefold()
        if code in conflicts: item['state'] = 'conflict'
        elif value is None: item['state'] = 'invalid'
        elif sku is None: item['state'] = 'unmatched'
        elif code in seen: item['state'] = 'repeat'
        elif current_value is None: item['state'] = 'new'
        elif current_value == value: item['state'] = 'same'
        else: item['state'] = 'changed'
        if value is not None and sku is not None: seen.add(code)
        items.append(item)
    states = Counter(item['state'] for item in items)
    basis = {code: {'sku_id': skus[code].id, 'sku_version': skus[code].version,
                    'registered_cost': str(skus[code].cost),
                    'cost_version': max((r.version for r in histories.get(skus[code].id, [])), default=0)}
             if code in skus else None for code in sorted({row.code.casefold() for row in body.rows})}
    return {'effective_on': effective.isoformat(), 'history_start': history_start(db, user['tenant_id'], today).isoformat(),
            'today': today.isoformat(), 'items': items, 'summary': dict(states),
            'fingerprint': center.digest({'sheet': body.sheet, 'rows': [r.model_dump(mode='json') for r in body.rows], 'effective_on': effective, 'basis': basis})}


def evidence(body, items, effective=None):
    originals = {row.line: row for row in body.rows}
    rows = []
    for item in items:
        original = originals[item['line']]
        issues = list(item['issues'])
        if item['state'] in ('conflict', 'invalid'):
            issues.append({'conflict': 'Конфликт цены или комплектации: проверьте повтор кода',
                           'invalid': 'Нет положительной стоимости'}[item['state']])
        if effective is None: issues.extend(['Нужно подтвердить единицу товара или состав набора', 'Нужно подтвердить дату действия стоимости'])
        rows.append({'sheet':body.sheet,'source_line':item['line'],'kind':'candidate' if original.cost_basis=='purchase_component' else 'cost','code':item['code'],
            'name': item['name'] or item['code'], 'cost': item['cost'],
            'cost_basis':original.cost_basis,'purchase_price':original.purchase_price,
            'unit': item['unit'] if effective else None, 'effective_on': effective,
            'cost_cell': item['cost_cell'], 'formulas': {item['cost_cell']: item['formula']} if item['cost_cell'] and item['formula'] is not None else {},
            'raw': {'code': original.source_code or original.code, 'name': original.name, 'cost': original.source_cost},
            'manual_correction': {'code': original.code, 'cost': original.cost, 'note': original.correction_note} if item['edited'] else None,
            'issues': list(dict.fromkeys(issues))})
    return rows


def review(db, user, body):
    """Append review evidence only, without cost publication or catalog changes."""
    report = preview(db, user, body)
    result = center.import_save(db, user, center_import(body, evidence(body, report['items']), None))
    return {**result, 'prices_confirmed': False}


def apply(db, user, body):
    if body.effective_on is None and not body.whole_history:
        raise HTTPException(422, 'Укажите дату действия стоимости или явно выберите всю историю продаж')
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
    rows = evidence(body, chosen, effective)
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
                       metadata={'reader': 'unit-costs-v1', 'sheet': body.sheet, 'effective_on': effective,
                                 'prices_confirmed': effective is not None, 'note': body.note,
                                 **({'request_key': str(body.request_key)} if effective else {})})
