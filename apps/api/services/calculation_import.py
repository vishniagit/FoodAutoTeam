"""Bounded XLSX/CSV reader. Formulas are evidence and are never evaluated."""
import csv
import io
import json
import re
import posixpath
from collections import Counter
from decimal import Decimal, InvalidOperation
from zipfile import ZipFile, BadZipFile
import xml.etree.ElementTree as ET

MAX_ROWS = 12000
MAX_CELLS = 250000
MAX_XML = 48 * 1024 * 1024
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
ERRORS = ('#REF!', '#DIV/0!', '#N/A', '#VALUE!', '#NAME?', '#NUM!', '#SPILL!')


def canonical(value):
    text = str(value or '').strip()
    if len(text) > 2000: raise ValueError('Значение ячейки превышает 2000 символов')
    if re.fullmatch(r'0\d+', text): return text
    try:
        number = Decimal(text)
        if number.is_finite() and number.adjusted() < 30 and number == number.to_integral_value() and len(text) < 40:
            return str(int(number))
    except InvalidOperation: pass
    return text


def decimal_value(value):
    try:
        result = Decimal(str(value).replace('\u00a0', '').replace(' ', '').replace(',', '.'))
        if not result.is_finite() or result < 0 or result > Decimal('999999999999'):
            return None
        return format(result, 'f')
    except (InvalidOperation, ValueError): return None


def bounded_xml(raw):
    if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise ValueError('XML с внешними сущностями не поддерживается')
    return ET.fromstring(raw)


def read_file(content, filename, *, csv_delimiter=None):
    if len(content) > 10 * 1024 * 1024: raise ValueError('Файл больше 10 МБ. Экспортируйте нужные листы без изображений')
    if filename.lower().endswith('.csv'):
        text = content.decode('utf-8-sig')
        delimiter = csv_delimiter
        if delimiter is None:
            delimiter = ';' if text.splitlines() and text.splitlines()[0].count(';') > text.splitlines()[0].count(',') else ','
        result = []
        for index, values in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), 1):
            if index > MAX_ROWS or len(values) > 200: raise ValueError('Слишком много строк или колонок')
            result.append({'r': index, 'cells': [{'cell': column_name(i) + str(index), 'v': v} for i, v in enumerate(values) if v]})
        return {'sheets': [{'name': 'CSV', 'rows': result}]}
    if not filename.lower().endswith('.xlsx'): raise ValueError('Поддерживаются XLSX и CSV UTF-8')
    try:
        with ZipFile(io.BytesIO(content)) as z:
            return _read_xlsx(z)
    except (BadZipFile, KeyError, ET.ParseError, IndexError) as exc:
        raise ValueError('Не удалось прочитать XLSX') from exc


def _read_xlsx(z, selected_sheets=None):
    entries = z.infolist()
    if len(entries) > 2000 or len({e.filename for e in entries}) != len(entries): raise ValueError('Некорректный архив XLSX')
    xml_entries = [e for e in entries if e.filename.endswith(('.xml', '.rels'))]
    if sum(e.file_size for e in xml_entries) > MAX_XML: raise ValueError('Слишком большой объём таблицы')
    shared = []
    if 'xl/sharedStrings.xml' in z.namelist():
        shared = [''.join(si.itertext()) for si in bounded_xml(z.read('xl/sharedStrings.xml'))]
    rels = {e.attrib['Id']: e.attrib['Target'] for e in bounded_xml(z.read('xl/_rels/workbook.xml.rels'))}
    result, count, cells_count = [], 0, 0
    for meta in bounded_xml(z.read('xl/workbook.xml')).findall('.//' + NS + 'sheet'):
        if selected_sheets is not None and meta.attrib['name'] not in selected_sheets: continue
        path = rels[meta.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']]
        path = path.lstrip('/') if path.startswith('/') else posixpath.normpath('xl/' + path)
        if not path.startswith('xl/worksheets/'): raise ValueError('Некорректный путь листа')
        sheet = {'name': meta.attrib['name'], 'rows': []}
        for row in bounded_xml(z.read(path)).findall('.//' + NS + 'sheetData/' + NS + 'row'):
            cells = []
            for cell in row:
                v, f = cell.find(NS + 'v'), cell.find(NS + 'f')
                value = v.text if v is not None else None
                if cell.get('t') == 's' and value is not None: value = shared[int(value)]
                if cell.get('t') == 'inlineStr':
                    inline = cell.find(NS + 'is')
                    value = ''.join(inline.itertext()) if inline is not None else None
                if value is None and f is None: continue
                if value is not None and len(str(value)) > 2000: raise ValueError('Ячейка превышает 2000 символов; разделите документ')
                item = {'cell': cell.get('r'), 'v': str(value) if value is not None else None}
                if f is not None: item['formula'] = str(f.text or '')[:2000]
                cells.append(item)
            if cells:
                sheet['rows'].append({'r': int(row.get('r')), 'cells': cells})
                count += 1
                cells_count += len(cells)
                if count > MAX_ROWS or cells_count > MAX_CELLS: raise ValueError('Превышен предел строк или ячеек')
        result.append(sheet)
    if selected_sheets is not None:
        missing=set(selected_sheets)-{sheet['name'] for sheet in result}
        if missing: raise ValueError('missing_sheet: '+', '.join(sorted(missing)))
    return {'sheets': result}


def read_linked_file(path, selected_sheets=None):
    """Read trusted downloaded XLSX by path; media are never loaded into memory.

    The existing browser upload keeps its 10 MiB limit. Linked source downloads
    have a separate bounded envelope and retain the same XML/row/cell limits.
    """
    from pathlib import Path
    path=Path(path)
    if path.stat().st_size>64*1024*1024: raise ValueError('Файл источника больше 64 МБ')
    selected_sheets=list(['затраты факт','план затрат','ДДС'] if selected_sheets is None else selected_sheets)
    if not selected_sheets or len(selected_sheets)>40 or len(set(selected_sheets))!=len(selected_sheets):
        raise ValueError('Некорректный список листов источника')
    try:
        with ZipFile(path) as z: return _read_xlsx(z,selected_sheets)
    except (BadZipFile, KeyError, ET.ParseError, IndexError) as exc:
        raise ValueError('Не удалось прочитать XLSX источника') from exc


def semantic_errors(book):
    """Google exports can store broken formula results as ordinary strings."""
    result=[]
    for sheet in book['sheets']:
        for row in sheet['rows']:
            for cell in row['cells']:
                value=str(cell.get('v') or '').strip()
                formula=str(cell.get('formula',cell.get('f')) or '')
                error=next((code for code in ERRORS if value.startswith(code) or code in formula),None)
                if error: result.append({'sheet':sheet['name'],'cell':cell['cell'],'code':error})
    return result


def column_name(index):
    result = ''
    while index >= 0:
        result = chr(index % 26 + 65) + result
        index = index // 26 - 1
    return result


def normalize(book):
    from .unit_cost_workbook import layout, sheet_rows, PREFERRED, header_key
    result = []
    for sheet in book['sheets']:
        name = sheet['name'].strip()
        if name in ('EXPORT_LOG', 'README'): continue
        mapping = layout(sheet)
        costs = {r['line']: r for r in sheet_rows(sheet, mapping)} if mapping else {}
        primary = header_key(name) == PREFERRED
        headers = {}
        for row in sheet['rows']:
            cells = {re.sub(r'\d', '', c['cell']): c.get('v') for c in row['cells']}
            if not cells: continue
            if len(result) >= MAX_ROWS: raise ValueError('Превышен предел строк; разделите документ')
            item = {'sheet': name, 'source_line': row['r'], 'kind': 'evidence', 'code': '', 'name': '', 'cost': None,
                    'unit': None, 'effective_on': None, 'raw': cells, 'issues': [], 'formulas':
                    {c['cell']: c.get('formula', c.get('f')) for c in row['cells'] if 'formula' in c or 'f' in c}}
            if row['r'] in costs:
                source = costs[row['r']]
                item.update(kind='candidate' if source.get('cost_basis')=='purchase_component' else 'cost',code=source['code'],name=source['name'],cost=source['cost'],
                            cost_cell=source['cost_cell'], source_cost=source['source_cost'],
                            source_columns=mapping['columns'],product_status=source['status'],cost_basis=source.get('cost_basis','total_cost'),
                            purchase_price=source.get('purchase_price'))
                item['issues'].extend(source['issues'])
                item['unit'] = cells.get(mapping['columns'].get('unit'))
                item['effective_on'] = cells.get(mapping['columns'].get('effective_on'))
                if primary: item['old_article'] = cells.get('C')
            elif primary and row['r'] > mapping['header_line'] and cells.get(mapping['columns'].get('name')):
                purchase=mapping.get('cost_basis')=='purchase_component'
                item.update(kind='candidate', name=cells[mapping['columns']['name']],
                            cost=None if purchase else decimal_value(cells.get(mapping['columns']['cost'])),
                            cost_basis=mapping.get('cost_basis','total_cost'),
                            purchase_price=decimal_value(cells.get(mapping['columns']['cost'])) if purchase else None)
                if purchase:item['issues'].append('Закупочная цена — только компонент; полная себестоимость не подтверждена.')
            elif name == 'Себес' and 5 <= row['r'] <= 50 and cells.get('C'):
                item.update(kind='cost', name=cells['C'], cost=decimal_value(cells.get('K')), onec_code=canonical(cells.get('B')),
                            old_article=cells.get('A'), historical_unit_cost=decimal_value(cells.get('I')), packaging=decimal_value(cells.get('J')))
            elif 'Replenishment' in name and row['r'] > (2 if 'OZON' in name else 1):
                ozon = 'OZON' in name
                item.update(kind='procurement', code=canonical(cells.get('D' if ozon else 'A')), name=cells.get('E' if ozon else 'C') or '',
                            provider='ozon' if ozon else 'wb', identifier_kind='seller_article' if ozon else 'external_sku')
            elif 'ABCXYZ' in name or 'Forecast' in name or 'Scenarios' in name or 'Change_Drivers' in name:
                item.update(kind='analytics', name=next((str(v) for v in cells.values() if v), name))
            elif name in ('Основной', 'План_Аня_Маша', 'Прошедшие дегустации') and row['r'] > (1 if name == 'План_Аня_Маша' else 2) and cells.get('D'):
                item.update(kind='candidate', name=cells['D'], cost=decimal_value(cells.get('I')),
                            supplier=cells.get('K'), moq=decimal_value(cells.get('H')), shelf_life=cells.get('F'), decision=cells.get('O'))
            elif name == 'Тек и Нов' and row['r'] > 9 and cells.get('N'):
                item.update(kind='portfolio', code=canonical(cells.get('L')), name=cells['N'], barcode=canonical(cells.get('K')), product_status=cells.get('O'))
            elif name == 'план запуска' and row['r'] > 2 and cells.get('C'):
                item.update(kind='launch', name=cells['C'], owner=cells.get('N'), product_status=cells.get('M'))
            elif name in ('затраты факт', 'план затрат', 'ДДС', 'Прибыль', 'закуп'):
                item.update(kind='budget', name=next((str(v) for v in cells.values() if v), name))
            elif name == 'CSV':
                if row['r'] == 1:
                    headers = {str(v).strip().casefold(): k for k, v in cells.items()}
                    continue
                def get(*keys):
                    return next((cells.get(headers[k]) for k in keys if k in headers), None)
                item.update(kind='cost', code=canonical(get('code', 'sku', 'артикул', 'код')),
                            name=get('name', 'наименование', 'товар') or '', cost=decimal_value(get('cost', 'себестоимость', 'стоимость')),
                            unit=get('unit', 'единица'), effective_on=get('effective_on', 'дата'))
            elif len(sheet['rows']) < 200 and row['r'] > 2 and cells.get('B') and cells.get('B') not in ('Наименование', 'Кол.'):
                # Unstructured research sheets remain candidates with their raw
                # supplier/price/score cells; no invented active SKU or decision.
                item.update(kind='candidate', name=str(cells['B']))
            else:
                item['name'] = next((str(v) for v in cells.values() if v), name)
            if any(str(v).startswith(ERRORS) for v in cells.values()): item['issues'].append('В строке есть ошибка формулы; проверьте выбранные значения')
            if item['kind'] == 'cost':
                if item['cost'] is None or Decimal(item['cost']) <= 0: item['issues'].append('Нет положительной стоимости')
                if not item['unit']: item['issues'].append('Нужно подтвердить единицу товара или состав набора')
                if not item['effective_on']: item['issues'].append('Нужно подтвердить дату действия стоимости')
            result.append(item)
    counts = Counter(r['code'] for r in result if r['kind'] == 'cost' and r['code'])
    for row in result:
        if row['kind'] == 'cost' and counts.get(row['code'], 0) > 1: row['issues'].append('Повтор кода в источнике: выберите нужную комплектацию')
    if len(json.dumps(result, ensure_ascii=False).encode()) > 24 * 1024 * 1024: raise ValueError('Слишком много данных импорта')
    return result
