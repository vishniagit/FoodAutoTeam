"""Shared column detection for evidence import and confirmed cost upload.

The team's primary sheet has two known layouts. Its blank B header is accepted
only with the remaining primary-sheet headers; unknown layouts fail closed.
"""
import re
from collections import defaultdict
from .calculation_import import canonical, decimal_value

PREFERRED = 'юнит прогноз вбозон'
HEADER_ROWS = 10
PATTERNS = {
    'code': re.compile(r'^(код\s*sku.*|код\s*товара|код|артикул|sku|code)$'),
    'cost': re.compile(r'^(себестоимость|себес|cost)$'),
    'purchase_price':re.compile(r'^(закупочная цена|закупочная стоимость|цена закупки|себестоимость закупочная у поставщика|purchase price)$'),
    'name': re.compile(r'^(наименование|название|товар|name)$'),
    'status': re.compile(r'^(статус|status)$'),
    'unit': re.compile(r'^(единица|unit)$'),
    'effective_on': re.compile(r'^(дата|effective_on)$'),
}


def header_key(value):
    return re.sub(r'\s+', ' ', str(value or '').replace('\xa0', ' ')).strip().casefold()


def cells_of(row):
    return {re.sub(r'\d', '', cell['cell']): cell for cell in row['cells']}


def layout(sheet):
    primary = header_key(sheet['name']) == PREFERRED
    for row in sheet['rows'][:HEADER_ROWS]:
        cells, columns, ambiguous = cells_of(row), {}, set()
        for column, cell in cells.items():
            for field, pattern in PATTERNS.items():
                if pattern.fullmatch(header_key(cell.get('v'))):
                    if field in columns: ambiguous.add(field)
                    else: columns[field] = column
        warnings = []
        cost_basis='total_cost'
        if 'cost' not in columns and 'purchase_price' in columns:
            columns['cost']=columns['purchase_price'];cost_basis='purchase_component'
            warnings.append('Закупочная цена — компонент стоимости. Она не заменяет полную себестоимость товара.')
        if primary and 'code' not in columns and not header_key(cells.get('B', {}).get('v')):
            signature = (columns.get('name'), columns.get('cost'), columns.get('status'))
            if signature in (('I', 'O', 'D'), ('N', 'T', 'D')):
                columns['code'] = 'B'
                warnings.append('Колонка B без заголовка распознана как код SKU по формату основной юнит-таблицы.')
        if header_key(sheet['name']) == 'юнит ям' and 'code' not in columns and (columns.get('name'), columns.get('cost')) == ('B', 'I'):
            if header_key(cells.get('A', {}).get('v')) in ('', 'ы'):
                columns['code'] = 'A'
                warnings.append('Колонка A распознана как код SKU по формату листа «юнит ЯМ»; требуется сверка актуальности цен.')
        if 'code' in columns and 'cost' in columns:
            if ambiguous: raise ValueError(f'Неоднозначные колонки {", ".join(sorted(ambiguous))} на листе «{sheet["name"]}»')
            return {'header_line': row['r'], 'columns': columns, 'warnings': warnings,'cost_basis':cost_basis}
    if primary:
        raise ValueError('Не распознаны колонки основного листа «юнит прогноз вбозон». Укажите заголовки «Код SKU», «Наименование» и «Себестоимость».')
    return None


def sheet_rows(sheet, mapping):
    columns, result = mapping['columns'], []
    for row in sheet['rows']:
        if row['r'] <= mapping['header_line']: continue
        cells = cells_of(row)
        code = canonical(cells.get(columns['code'], {}).get('v'))
        if not re.fullmatch(r'[0-9A-Za-zА-Яа-я._-]{3,64}', code): continue
        cost_cell = cells.get(columns['cost'], {})
        raw_cost = cost_cell.get('v')
        purchase=mapping.get('cost_basis')=='purchase_component'
        result.append({'line': row['r'], 'code': code, 'source_code': code,
            'name': str(cells.get(columns.get('name'), {}).get('v') or '')[:500],
            'status': str(cells.get(columns.get('status'), {}).get('v') or '')[:100],
            'cost':None if purchase else decimal_value(raw_cost),'cost_basis':mapping.get('cost_basis','total_cost'),
            'purchase_price':decimal_value(raw_cost) if purchase else None,
            'source_cost': None if raw_cost is None else str(raw_cost)[:40],
            'cost_cell': columns['cost'] + str(row['r']), 'formula': cost_cell.get('formula'),
            'issues':(['Закупочная цена — только компонент. Подтвердите полный состав себестоимости отдельным расчётом.'] if purchase else [])+
                     (['В ячейке себестоимости нет сохранённого результата формулы.']
                      if cost_cell.get('formula') is not None and raw_cost is None else [])})
    return result


def detect(book):
    sheets = []
    for sheet in book['sheets']:
        mapping = layout(sheet)
        if mapping:
            rows = sheet_rows(sheet, mapping)
            if rows: sheets.append({'name': sheet['name'], **mapping, 'rows': rows})
    if not sheets: raise ValueError('Не найден лист с колонками «Код SKU» и «Себестоимость»')
    return sorted(sheets, key=lambda s: (header_key(s['name']) != PREFERRED, -len(s['rows'])))


def duplicate_codes(rows):
    """Different names can describe different products even at the same cost."""
    groups = defaultdict(list)
    for row in rows: groups[row['code'].casefold()].append(row)
    return {code for code, entries in groups.items() if len(entries) > 1 and (
        len({decimal_value(r.get('cost')) for r in entries}) > 1 or
        len({header_key(r.get('name')) for r in entries if header_key(r.get('name'))}) > 1)}
