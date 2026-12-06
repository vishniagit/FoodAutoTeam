"""Resolve spreadsheet rows against the local catalogue and supplier directory."""
from collections import defaultdict
from decimal import Decimal

from fastapi import HTTPException
from pydantic import ValidationError

from ..domains.platform_v3.parameter_schemas import ParameterPatch
from . import batch_procurement_parameters as batch

ORIGIN = 'Загрузка параметров закупки из файла'


def resolve(workspace, rows, errors):
    if len(rows) > batch.MAX_ITEMS:
        raise HTTPException(422, 'За один раз можно загрузить до 1000 товаров')
    codes, barcodes = defaultdict(set), defaultdict(set)
    for sku in workspace.products.values():
        codes[sku.code.strip().casefold()].add(sku.id)
        if sku.ean:
            barcodes[sku.ean.strip()].add(sku.id)
    suppliers = workspace.supplier_lookup()
    errors_by_row = defaultdict(list)
    for error in errors:
        errors_by_row[error['row']].append(error['reason'])
    display, plans, seen = [], [], set()
    for line, row in rows:
        reasons = errors_by_row[line]
        code, barcode = row.get('code', ''), row.get('ean', '')
        patch = {key: row[key] for key in batch.PATCH_FIELDS if row.get(key)}
        values = {'Код товара': code, 'Штрихкод': barcode}
        if not patch and not reasons:
            # Unfilled lines in a prefilled template can be left in the file.
            continue
        matches = [index[value] for index, value in ((codes, code.casefold()), (barcodes, barcode)) if value]
        candidates = set.union(*matches) if matches else set()
        if not matches or any(not match for match in matches):
            reasons.append('Укажите код или штрихкод доступного товара' if not matches else 'Товар по коду или штрихкоду не найден')
        elif len(candidates) != 1:
            reasons.append('Код и штрихкод должны однозначно указывать на один товар')
        supplier = patch.get('supplier_id')
        if supplier:
            matches = suppliers.get(supplier.casefold(), set()) | suppliers.get(''.join(supplier.split()), set())
            if len(matches) == 1:
                patch['supplier_id'] = next(iter(matches))
            else:
                reasons.append('Поставщик не найден по названию или ИНН' if not matches else
                               'Найдено несколько поставщиков. Уточните полное название')
        for key in batch.PATCH_FIELDS[1:]:
            if key in patch:
                number = Decimal(patch[key])
                if number != number.to_integral_value():
                    reasons.append(f'{batch.LABELS[key]}: нужно целое число')
                else:
                    patch[key] = int(number)
        if not reasons:
            try:
                patch = ParameterPatch(**patch).model_dump(exclude_none=True)
            except ValidationError as error:
                for item in error.errors():
                    field = item['loc'][0]
                    limits = 'от 0 до 730' if field == 'lead_days' else 'от 1 до 10 000 000'
                    reasons.append(f'{batch.LABELS[field]}: допустимо {limits}')
        if not reasons:
            identity = next(iter(candidates))
            if identity in seen:
                reasons.append('Товар повторяется в файле')
            seen.add(identity)
        if reasons:
            display.append(dict(row=line, status='errors', values=values, reasons=reasons))
            continue
        plan = workspace.plan(workspace.products[identity], patch, ORIGIN)
        plans.append(plan)
        values['Товар'] = plan.sku.name
        for change in plan.changes:
            before = change['before'] if change['before'] is not None else 'нет данных'
            values[batch.LABELS[change['field']]] = f"{before} → {change['after']}"
        display.append(dict(row=line, status='changed' if plan.changes else 'unchanged', values=values,
                            reasons=[plan.warning] if plan.warning else []))
    return plans, display


def review(db, user, filename, rows, errors):
    plans, display = resolve(batch.Workspace(db, user), rows, errors)
    errors = [dict(row=row['row'], reason=' · '.join(row['reasons'])) for row in display if row['status'] == 'errors']
    if not display:
        errors.append(dict(reason='Заполните хотя бы один параметр у товара перед загрузкой'))
    preview = batch.preview(plans)
    return dict(target='procurement', filename=filename, content='', destination={}, preview=preview,
                rows=display, errors=errors, dictionary_values=[], can_apply=bool(preview['changed'] and not errors),
                history='/supply?tab=parameters')


def apply(db, user, body):
    from .import_wizard import normalize
    _, errors, _, rows, _, _ = normalize(db, user, body)
    plans, display = resolve(batch.Workspace(db, user, lock=True), rows, errors)
    if any(row['status'] == 'errors' for row in display):
        batch.conflict([row.code for row in body.expected])
    batch.check_preview(plans, body.expected)
    return batch.persist(db, user, plans, ORIGIN)
