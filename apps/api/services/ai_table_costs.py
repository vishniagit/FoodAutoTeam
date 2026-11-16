"""Confirmed rows → existing unit_cost_upload CAS/evidence/audit transaction."""
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from ..ai_table_models import AITableRow
from ..calculation_schemas import UnitCostRow, UnitCostPreviewInput, UnitCostApplyInput
from ..security import permissions
from . import ai_tables as tables, unit_cost_upload


def access(user):
    if 'finance.write' not in permissions(user): raise HTTPException(403, 'Нужно право finance.write')


def bind(db, user, obj, body):
    access(user); tables.version(obj, body.version)
    if (obj.binding or {}).get('target') == 'source_snapshot':
        raise HTTPException(422, 'Снимок источника сохраняет исходные ограничения доступа')
    if set(body.columns) != {'sku', 'purchase', 'delivery', 'packaging', 'confirmed'}: raise HTTPException(422, 'Сопоставьте все пять колонок себестоимости')
    cols = {c.key: c for c in tables.columns(db, obj)}
    for role, key in body.columns.items():
        expected = 'checkbox' if role == 'confirmed' else 'text' if role == 'sku' else 'money'
        if key not in cols or cols[key].type != expected: raise HTTPException(422, 'Некорректный тип привязанной колонки: ' + role)
    obj.binding = {'target': body.target, 'columns': body.columns}
    obj.acl = {'read': ['finance', 'head', 'admin'], 'write': ['finance', 'head', 'admin']}
    for role, key in body.columns.items():
        if role != 'sku':
            cols[key].config = {**cols[key].config, 'permission': 'finance.read', 'data_class': 'finance'}
            cols[key].version += 1
    tables.changed(db, user, obj, kind='binding')


def inputs(db, user, obj, effective):
    access(user)
    if not obj.binding or obj.binding.get('target') != 'product_costs': raise HTTPException(422, 'Таблица не привязана к себестоимости')
    mapping = obj.binding['columns']; result, skipped = [], []
    for row in db.scalars(select(AITableRow).where(AITableRow.tenant_id == obj.tenant_id, AITableRow.table_id == obj.id,
                AITableRow.deleted_at.is_(None)).order_by(AITableRow.position, AITableRow.id)):
        c = row.cells
        if c.get(mapping['confirmed']) is not True:
            skipped.append({'row_id': row.id, 'reason': 'Строка не подтверждена'}); continue
        parts = [c.get(mapping[k]) for k in ('purchase', 'delivery', 'packaging')]
        if any(type(p) is not int or p < 0 for p in parts) or not c.get(mapping['sku']):
            skipped.append({'row_id': row.id, 'reason': 'Нет кода или всех компонентов стоимости; пустые значения не заменяются нулями'}); continue
        value = format(sum(Decimal(p) for p in parts) / 100, 'f')
        result.append({'line': row.position, 'code': c[mapping['sku']], 'cost': value, 'source_cost': value})
    if not result: return None, skipped
    try: body = UnitCostPreviewInput(sheet=obj.name, rows=result, effective_on=effective)
    except ValueError: raise HTTPException(422, 'Некорректные коды или строки себестоимости') from None
    return body, skipped


def preview(db, user, obj, effective):
    body, skipped = inputs(db, user, obj, effective)
    result = unit_cost_upload.preview(db, user, body) if body else {'items': [], 'summary': {}, 'effective_on': effective.isoformat(), 'fingerprint': tables.digest([])}
    # Show potential differences before the owner has checked the confirmation
    # boxes. Only `items` (confirmed and complete rows) can be applied.
    mapping = obj.binding['columns']; candidates, invalid, row_meta = [], [], {}
    for row in db.scalars(select(AITableRow).where(AITableRow.table_id == obj.id, AITableRow.tenant_id == obj.tenant_id,
                AITableRow.deleted_at.is_(None)).order_by(AITableRow.position)):
        cells = row.cells; parts = [cells.get(mapping[k]) for k in ('purchase','delivery','packaging')]
        value = format(sum(Decimal(p) for p in parts) / 100,'f') if all(type(p) is int and p >= 0 for p in parts) else None
        row_meta[row.position] = {'row_id':row.id,'confirmed':cells.get(mapping['confirmed']) is True}
        try: candidates.append(UnitCostRow(line=row.position,code=cells.get(mapping['sku']) or '',cost=value,source_cost=value))
        except ValueError: invalid.append({**row_meta[row.position],'line':row.position,'code':cells.get(mapping['sku']),'state':'invalid','cost':None})
    proposals = []
    if candidates:
        if len(candidates) > 5000: raise HTTPException(422,'Привязка себестоимости поддерживает до 5000 строк')
        potential = unit_cost_upload.preview(db,user,UnitCostPreviewInput(sheet=obj.name,rows=candidates,effective_on=effective))
        proposals = [{**item,**row_meta[item['line']]} for item in potential['items']]
    return {**result, 'proposals': proposals + invalid, 'skipped': skipped, 'table_version': obj.version,
            'fingerprint': tables.digest([obj.version, obj.binding, result['fingerprint']])}


def apply(db, user, obj, body):
    # Check the existing receipt before a re-preview: an HTTP retry is idempotent.
    from ..calculation_models import CalculationRecord
    request_hash = tables.digest([obj.id, user['id'], body.model_dump(mode='json')])
    receipt = db.scalar(select(CalculationRecord).where(CalculationRecord.tenant_id == obj.tenant_id,
                CalculationRecord.request_key == 'table:' + str(body.request_key)))
    access(user)
    if receipt:
        if receipt.kind != 'ai_table_costs' or receipt.request_hash != request_hash: raise HTTPException(409, 'Ключ применения уже использован')
        return {**receipt.snapshot, 'unchanged': True}
    report = preview(db, user, obj, body.effective_on)
    if report['fingerprint'] != body.fingerprint: raise HTTPException(409, 'Таблица или себестоимость изменились после предпросмотра')
    source, _ = inputs(db, user, obj, body.effective_on)
    if source is None: raise HTTPException(422, 'Нет подтверждённых полных строк')
    original = unit_cost_upload.preview(db, user, source)
    payload = UnitCostApplyInput(**source.model_dump(), name=obj.name, source_ref='ai-table:' + obj.id,
                fingerprint=original['fingerprint'], request_key=body.request_key, codes=body.codes, note=body.note)
    result = unit_cost_upload.apply(db, user, payload)
    db.add(CalculationRecord(tenant_id=obj.tenant_id, sku_id=None, kind='ai_table_costs', request_key='table:' + str(body.request_key),
                            request_hash=request_hash, fingerprint=tables.digest(result), snapshot=result, created_by=user['id']))
    tables.changed(db, user, obj, kind='costs_applied')
    return result
