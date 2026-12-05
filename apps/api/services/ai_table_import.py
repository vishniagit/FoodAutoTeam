"""Existing bounded workbook reader; explicit preview then a new user table."""
import io
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape
from fastapi import HTTPException
from ..ai_table_models import AITableColumn
from ..ai_table_schemas import ColumnCreate, RowCreate
from . import ai_tables as tables, calculation_import as reader


def key_for(title, index):
    title = title.casefold().strip()
    if title in ('код', 'код sku', 'sku', 'артикул', 'code'): return 'sku'
    if 'с фантиком' in title: return 'purchase'
    if 'доставка до' in title: return 'delivery'
    if 'упаковка для' in title: return 'packaging'
    if title == 'подтверждено': return 'confirmed'
    if title == 'откуда подставлено': return 'provenance'
    if title.startswith('итого'): return 'total'
    return 'col_' + reader.column_name(index).lower()


def preview(content, filename, sheet=None, header_row=None):
    try: book = reader.read_file(content, filename)
    except (ValueError, UnicodeError) as exc: raise HTTPException(422, str(exc)) from None
    available = [s['name'] for s in book['sheets']]
    selected = next((s for s in book['sheets'] if s['name'] == sheet), None) if sheet else max(book['sheets'], key=lambda s: len(s['rows']), default=None)
    if selected is None: raise HTTPException(422, 'Лист не найден или файл пуст')
    candidates = selected['rows'][:20]
    def score(row):
        values = [str(c.get('v') or '').strip().casefold() for c in row['cells']]
        known = sum(v in ('код', 'код sku', 'sku', 'артикул', 'code', 'name', 'товар', 'наименование') for v in values)
        return (known, len([v for v in values if v and not re.fullmatch(r'[\d.,]+', v)]), -row['r'])
    header = next((r for r in candidates if r['r'] == header_row), None) if header_row else max(candidates, key=score, default=None)
    if header is None or len(header['cells']) < 1: raise HTTPException(422, 'Не найдена шапка таблицы')
    cols, addresses, used = [], [], set()
    for i, cell in enumerate(header['cells']):
        title = str(cell.get('v') or '').strip()
        if not title: continue
        address = re.sub(r'\d', '', cell['cell'])
        key = key_for(title, i)
        if key in used: key = 'col_' + address.lower()
        used.add(key)
        values = [next((c.get('v') for c in r['cells'] if re.sub(r'\d', '', c['cell']) == address), None)
                  for r in selected['rows'] if r['r'] > header['r']][:200]
        nonempty = [str(v).strip() for v in values if v not in (None, '')]
        kind = 'text'
        if key == 'confirmed': kind = 'checkbox'
        elif key in ('purchase', 'delivery', 'packaging', 'total') or '₽' in title or 'себестоим' in title.casefold(): kind = 'money'
        elif '%' in title: kind = 'percent'
        elif 'дата' in title.casefold() or title.casefold() == 'date': kind = 'date'
        elif nonempty and all(v.casefold() in ('true','false','да','нет') for v in nonempty): kind = 'checkbox'
        elif key != 'sku' and nonempty and all(re.fullmatch(r'-?\d+(?:[.,]\d+)?', v) for v in nonempty): kind = 'number'
        elif nonempty and all(re.fullmatch(r'\d{4}-\d{2}-\d{2}', v) for v in nonempty): kind = 'date'
        cols.append(ColumnCreate(key=key, title=title[:200], type=kind, position=len(cols)).model_dump())
        addresses.append(address)
    sku_address = addresses[next((i for i, c in enumerate(cols) if c['key'] == 'sku'), 0)]
    has_sku = any(c['key'] == 'sku' for c in cols)
    result, errors, formulas, rounding = [], [], [], []
    for row in selected['rows']:
        if row['r'] <= header['r']: continue
        cells = {re.sub(r'\d', '', c['cell']): c for c in row['cells']}
        if has_sku and not cells.get(sku_address, {}).get('v'): continue
        values = {}
        for col, address in zip(cols, addresses):
            raw = cells.get(address, {}); value = raw.get('v')
            if 'formula' in raw: formulas.append({'cell': raw['cell'], 'formula': raw['formula']})
            if value in (None, ''): values[col['key']] = None; continue
            try:
                if col['type'] == 'money':
                    d = Decimal(str(value).replace(' ', '').replace('\xa0', '').replace(',', '.')) * 100
                    if not d.is_finite(): raise ValueError('Неконечное число')
                    rounded = d.quantize(Decimal(1), rounding=ROUND_HALF_UP)
                    if abs(d - rounded) > Decimal('0.000001'):
                        rounding.append({'row': row['r'], 'column': col['key'], 'source_rubles': str(value), 'kopecks': int(rounded)})
                    value = int(rounded)
                elif col['type'] == 'checkbox':
                    v = str(value).strip().casefold()
                    if v not in ('да', 'нет', 'true', 'false', '1', '0'): raise ValueError('Ожидается Да/Нет')
                    value = v in ('да', 'true', '1')
                elif col['type'] in ('number','percent'): value = str(value).replace(',', '.').removesuffix('%').strip()
                elif col['type'] == 'date' and re.fullmatch(r'\d+(?:\.0+)?', str(value)):
                    value = str(date(1899, 12, 30) + timedelta(days=int(Decimal(str(value)))))
                else: value = str(value)
                values[col['key']] = tables.normalize(AITableColumn(**col), value)
            except (ValueError, InvalidOperation, HTTPException):
                errors.append({'row': row['r'], 'column': col['key'], 'reason': 'Некорректный тип исходной ячейки'})
                values[col['key']] = None
        result.append({'cells': values})
    if not result: raise HTTPException(422, 'Нет строк данных после шапки')
    payload = {'filename': filename, 'sheet': selected['name'], 'sheets': available, 'header_row': header['r'],
               'columns': cols, 'rows': result, 'errors': errors, 'rounding': rounding, 'source_formulas': formulas,
               'formulas_evaluated': False, 'money_unit': 'kopecks'}
    return {'preview': payload, 'preview_hash': tables.digest(payload), 'row_count': len(result)}


def apply(db, user, body):
    from ..ai_table_schemas import TableCreate
    payload = body.preview.model_dump()
    if tables.digest(payload) != body.preview_hash: raise HTTPException(409, 'Предпросмотр изменился')
    if payload.get('errors'): raise HTTPException(422, 'Исправьте ошибки типов в исходном файле')
    raw_cols, raw_rows = payload.get('columns'), payload.get('rows')
    if not isinstance(raw_cols, list) or not 1 <= len(raw_cols) <= 200 or not isinstance(raw_rows, list) or not 1 <= len(raw_rows) <= tables.CAP:
        raise HTTPException(422, 'Некорректный размер импорта')
    try:
        cols = [ColumnCreate.model_validate(c) for c in raw_cols]
        rows = [RowCreate.model_validate(r) for r in raw_rows]
    except ValueError: raise HTTPException(422, 'Некорректный предпросмотр импорта') from None
    if len({c.key for c in cols}) != len(cols) or any(c.type in ('formula', 'lookup', 'ai', 'link') for c in cols):
        raise HTTPException(422, 'Импорт поддерживает только обычные колонки с уникальными ключами')
    obj = tables.create(db, user, TableCreate(name=body.name, acl=body.acl, description=f'Импорт: {str(payload.get("filename", ""))[:200]}, лист {str(payload.get("sheet", ""))[:200]}'))
    for col in cols:
        tables.validate_config(db, user, obj, col)
        db.add(AITableColumn(tenant_id=obj.tenant_id, table_id=obj.id, **col.model_dump()))
    db.flush()
    tables.add_rows(db, user, obj, rows)
    return obj


def export_rows(db, user, obj):
    cols = tables.columns(db, obj); rows, cursor = [], None
    while True:
        part = tables.get_rows(db, user, obj, [], [], 500, cursor)
        rows.extend(part['items']); cursor = part['next_cursor']
        if not cursor: break
        if len(rows) > tables.CAP: raise HTTPException(422, 'Источник слишком велик для экспорта')
    return cols, rows


def export(db, user, obj):
    cols, rows = export_rows(db, user, obj)

    def string_cell(ref, value):
        # Inline strings never become executable spreadsheet formulas.
        text = ''.join(c for c in str(value) if c in '\t\n\r' or ord(c) >= 32)
        return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(text)}</t></is></c>'
    xml_rows = ['<row r="1">' + ''.join(string_cell(reader.column_name(i) + '1', c.title) for i, c in enumerate(cols)) + '</row>']
    for n, row in enumerate(rows, 2):
        cells = []
        for i, col in enumerate(cols):
            value = row['cells'].get(col.key); ref = reader.column_name(i) + str(n)
            if value is None: continue
            if col.type == 'money': value = format(Decimal(value) / 100, 'f')
            if col.type in ('money', 'number', 'percent'):
                cells.append(f'<c r="{ref}" t="n"><v>{escape(str(value))}</v></c>')
            elif col.type == 'checkbox': cells.append(f'<c r="{ref}" t="b"><v>{int(value)}</v></c>')
            else: cells.append(string_cell(ref, value))
        xml_rows.append(f'<row r="{n}">' + ''.join(cells) + '</row>')
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    out = io.BytesIO()
    with ZipFile(out, 'w', compression=ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', f'<workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Таблица" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="{ns}"><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
    return out.getvalue()
