"""Bounded normalization into destination contracts."""
import base64
import csv
import hashlib
import io
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from openpyxl import Workbook
from fastapi import HTTPException, Response
from sqlalchemy import select
from ..import_models import ImportTemplate
from ..security import permissions
from . import calculation_import as reader
from .sku_matrix import digest
from .audit import log
from .batch_procurement_parameters import LABELS as PARAMETER_LABELS
from .operations import claim
from ..domains.platform_v3.import_schemas import ColumnTransform

RIGHTS = {'products': 'catalog.write', 'costs': 'finance.write', 'cash': 'finance.write',
          'warehouse': 'procurement.write', 'tables': 'tables.write', 'procurement': 'procurement.write',
          'bank_statement': 'finance.write'}
LABELS = {'products': 'Товары', 'costs': 'Себестоимость', 'cash': 'Расходы и ДДС',
          'warehouse': 'Остатки склада', 'tables': 'ИИ-таблица', 'procurement': 'Параметры закупок',
          'bank_statement': 'Банковская выписка'}


def field(key, label, kind='text', required=False, aliases=(), dictionary=None):
    return dict(key=key, label=label, type=kind, required=required, examples=list(aliases), dictionary=dictionary)


def fields(target):
    if target == 'products':
        from .product_template import COLUMNS
        numeric = {'price', 'cost', 'stock', 'net_weight_g', 'shelf_life_days', 'energy_kcal',
                   'protein_g', 'fat_g', 'carbs_g', 'package_length_mm', 'package_width_mm', 'package_height_mm',
                   'package_weight_g', 'dispatch_lead_days', 'sale_pack_units', 'pallet_capacity_units'}
        return [field(k, label, 'number' if k in numeric else 'date' if k in ('document_from', 'document_until') else 'text',
                      k in ('code', 'name', 'category', 'price', 'cost'),
                      {'code': ['sku', 'артикул', 'код'], 'name': ['товар', 'наименование'],
                       'category': ['группа'], 'cost': ['закупочная цена']}.get(k, []),
                      {'brand': 'brands', 'category': 'categories'}.get(k)) for k, label, _ in COLUMNS]
    if target == 'costs':
        return [field('sku', 'SKU', required=True, aliases=['артикул', 'код', 'код sku', 'код товара']),
                field('cost', 'Себестоимость', 'number', True, ['себестоимость тыс ₽', 'цена закупки', 'стоимость', 'с фантиком'])]
    if target == 'procurement':
        return [field('code', 'Код товара', aliases=['sku', 'артикул', 'код']),
                field('ean', 'Штрихкод', aliases=['ean']),
                field('supplier_id', PARAMETER_LABELS['supplier_id'], aliases=['инн', 'инн поставщика', 'название поставщика']),
                field('lead_days', PARAMETER_LABELS['lead_days'], 'number', aliases=['срок поставки', 'срок, дней']),
                field('moq', PARAMETER_LABELS['moq'], 'number', aliases=['минимальная партия, шт.', 'минимальный заказ']),
                field('pack_units', PARAMETER_LABELS['pack_units'], 'number', aliases=['кратность, шт.', 'кратность упаковки'])]
    if target == 'cash':
        return [field('date', 'Дата платежа', 'date', True, ['дата', 'дата операции']),
                field('amount', 'Сумма', 'number', True, ['расход', 'сумма тыс ₽', 'сумма платежа']),
                field('category', 'Статья', required=True, aliases=['категория', 'статья ддс'], dictionary='cash'),
                field('period', 'Месяц начисления', 'date', aliases=['период']),
                field('direction', 'Направление', aliases=['приход расход']),
                field('counterparty', 'Контрагент', aliases=['получатель']), field('note', 'Примечание', aliases=['назначение платежа', 'комментарий'])]
    if target == 'warehouse':
        return [field('sku', 'Артикул', required=True, aliases=['sku', 'код', 'номенклатура артикул']),
                field('warehouse', 'Склад', required=True), field('name', 'Наименование'),
                field('quantity', 'Остаток', 'number', True, ['количество', 'остаток шт'])]
    if target == 'bank_statement':
        return [
            field('date', 'Дата операции', 'date', True, ['дата', 'дата платежа']),
            field('amount', 'Сумма', 'number', True, ['сумма операции', 'сумма платежа']),
            field('account', 'Счёт компании', required=True, aliases=['номер счёта', 'расчётный счёт']),
            field('number', 'Номер документа', required=True, aliases=['номер операции', 'номер платежа']),
            field('counterparty', 'Контрагент', required=True, aliases=['наименование контрагента']),
            field('direction', 'Направление', aliases=['приход расход', 'тип операции']),
            field('inn', 'ИНН контрагента', aliases=['инн']),
            field('counter_account', 'Счёт контрагента', aliases=['номер счёта контрагента']),
            field('purpose', 'Назначение платежа', aliases=['назначение', 'комментарий']),
        ]
    if target == 'tables':
        return [field('sku', 'Артикул', aliases=['sku', 'код']), field('name', 'Название', aliases=['наименование']),
                field('amount', 'Сумма', 'number'), field('date', 'Дата', 'date'),
                field('purchase', 'С фантиком', 'number'), field('delivery', 'Доставка до ФФ', 'number'),
                field('packaging', 'Упаковка для ФФ', 'number'), field('confirmed', 'Подтверждено')]
    raise HTTPException(422, 'Неизвестная цель импорта')


def allowed(user, target):
    if RIGHTS.get(target) not in permissions(user): raise HTTPException(403, 'Нет права на выбранную цель импорта')


def normalize_header(value):
    return re.sub(r'[^\w]+', ' ', str(value).casefold().replace('ё', 'е')).strip()


def signature(headers):
    return sorted(set(normalize_header(h) for h in headers if normalize_header(h)))


def source(body):
    try: data = base64.b64decode(body.content, validate=True)
    except ValueError: raise HTTPException(422, 'Некорректный base64 файла') from None
    if not data or len(data) > 10*1024*1024: raise HTTPException(422, 'Размер файла — от 1 байта до 10 МБ')
    encoding, delimiter = 'xlsx', None
    if body.filename.lower().endswith('.csv'):
        try: text = data.decode('utf-8-sig'); encoding = 'utf-8'
        except UnicodeDecodeError:
            try: text = data.decode('cp1251'); encoding = 'cp1251'
            except UnicodeDecodeError: raise HTTPException(422, 'CSV должен быть в UTF-8 или Windows-1251') from None
        if not text.strip(): raise HTTPException(422, 'В CSV нет данных')
        try: delimiter = csv.Sniffer().sniff(text[:65536], delimiters=';,\t').delimiter
        except csv.Error: delimiter = ';' if ';' in text.splitlines()[0] else ','
        output = io.StringIO(); writer = csv.writer(output, delimiter=';')
        cell_count = 0
        for index, row in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter)):
            cell_count += len(row)
            if cell_count > reader.MAX_CELLS: raise HTTPException(422, 'Превышен предел ячеек')
            if index >= reader.MAX_ROWS or len(row) > 200: raise HTTPException(422, 'Слишком много строк или колонок')
            if any(len(v) > 2000 for v in row): raise HTTPException(422, 'Ячейка превышает 2000 символов')
            writer.writerow(row)
        data = output.getvalue().encode('utf-8')
    try: book = reader.read_file(data, body.filename, csv_delimiter=';' if delimiter else None)
    except (ValueError, UnicodeError) as exc: raise HTTPException(422, str(exc)) from None
    selected = next((s for s in book['sheets'] if s['name'] == body.sheet), None) if body.sheet else max(book['sheets'], key=lambda s: len(s['rows']), default=None)
    if not selected: raise HTTPException(422, 'Нет данных: лист не найден')
    def cells(row):
        return {re.sub(r'\d', '', c['cell']): str(c.get('v') or '') for c in row['cells']}
    known = {normalize_header(x) for target in RIGHTS for f in fields(target) for x in [f['key'], f['label'], *f['examples']]}
    def score(row):
        values = list(cells(row).values())
        return (sum(normalize_header(v) in known for v in values),
                sum(bool(v) and not re.fullmatch(r'[\d.,]+', v) for v in values), -row['r'])
    header = next((r for r in selected['rows'] if r['r'] == body.header_row), None) if body.header_row else max(selected['rows'][:20], key=score, default=None)
    if not header: raise HTTPException(422, 'Нет данных: шапка не найдена')
    headers = cells(header)
    if len(headers) > 200: raise HTTPException(422, 'Не более 200 колонок')
    headers = {k: v.strip() for k, v in headers.items() if v.strip()}
    if not headers: raise HTTPException(422, 'Пустая шапка')
    rows = [(r['r'], cells(r)) for r in selected['rows'] if r['r'] > header['r']]
    formulas = {(r['r'], re.sub(r'\d', '', c['cell'])) for r in selected['rows'] for c in r['cells'] if 'formula' in c}
    if not rows: raise HTTPException(422, 'Нет данных после шапки')
    return dict(sheets=[s['name'] for s in book['sheets']], sheet=selected['name'], header_row=header['r'],
                encoding=encoding, delimiter=delimiter, signature=signature(headers.values()),
                columns=[dict(column=k, label=v, samples=[values.get(k, '')[:80] for _, values in rows[:5]]) for k, v in headers.items()],
                rows=rows, formulas=formulas)


def builtin_templates():
    return [dict(id='builtin:costs', target='costs', name='Себестоимость (таблица владельца)',
                 header_signature=signature(['SKU', 'Себестоимость']), mapping={'sku': 'sku', 'себестоимость': 'cost'}, transforms={},
                 created_by='system', version=1, archived=False),
            dict(id='builtin:warehouse', target='warehouse', name='Склад фулфилмента',
                 header_signature=signature(['Артикул', 'Склад', 'Наименование', 'Остаток']),
                 mapping={normalize_header(k): v for k,v in [('Артикул','sku'), ('Склад','warehouse'), ('Наименование','name'), ('Остаток','quantity')]},
                 transforms={}, created_by='system', version=1, archived=False)]


def template_out(row):
    return {k: getattr(row, k) for k in ('id', 'target', 'name', 'header_signature', 'mapping', 'transforms', 'created_by', 'version', 'archived')}


def templates(db, user):
    return [template_out(r) for r in db.scalars(select(ImportTemplate).where(ImportTemplate.tenant_id == user['tenant_id']).order_by(ImportTemplate.name)) if RIGHTS.get(r.target) in permissions(user)] + [t for t in builtin_templates() if RIGHTS[t['target']] in permissions(user)]


def match_template(items, headers, target=None):
    wanted = set(headers)
    scored = []
    for t in items:
        if t['archived'] or (target and t['target'] != target): continue
        expected = set(t['header_signature'])
        score = len(wanted & expected) / max(len(wanted), len(expected), 1)
        if score >= .8: scored.append((score, not t['id'].startswith('builtin:'), t['id'], t))
    return max(scored, key=lambda t: t[:3])[3] if scored else None


def heuristic(columns, target, template=None):
    result, used = [], set()
    specs = fields(target)
    for c in columns:
        header = normalize_header(c['label']); picked = None; reason = 'Поле не найдено'; confidence = 0
        if template:
            picked = template['mapping'].get(header)
            if picked: reason, confidence = 'Сохранённый шаблон: ' + template['name'], 1
        if not picked:
            picked = next((f['key'] for f in specs if header in {normalize_header(x) for x in [f['key'], f['label'], *f['examples']]}
                           or normalize_header(re.sub(r'тыс\.?\s*₽|тыс\.?\s*руб\.?|тыс\.?|₽', '', c['label'], flags=re.I)) == normalize_header(f['label'])), None)
            if picked: reason, confidence = 'Совпадение заголовка', .9
        if target == 'tables' and not picked: picked, reason, confidence = 'column_'+c['column'].lower(), 'Колонка новой таблицы', 1
        if picked in used: picked, reason, confidence = None, 'Поле уже сопоставлено другой колонке', 0
        if picked: used.add(picked)
        transform = (template or {}).get('transforms', {}).get(header, {})
        if not transform and 'тыс' in header: transform = {'multiplier': 1000}
        result.append(dict(column=c['column'], field=picked, transform=ColumnTransform(**transform).model_dump(), confidence=confidence, why=reason))
    return result


def inspect(db, user, body):
    if body.target: allowed(user, body.target)
    data = source(body); items = templates(db, user)
    template = match_template(items, data['signature'], body.target)
    candidates = [k for k,v in RIGHTS.items() if v in permissions(user)]
    target = body.target or (template['target'] if template else max(candidates, key=lambda k: sum(bool(m['field']) for m in heuristic(data['columns'], k)) if k != 'tables' else 0, default=None))
    if target == 'bank_statement':
        from .bank_statements import private_columns
        data['columns'] = private_columns(data['columns'])
        data['signature'] = signature(column['label'] for column in data['columns'])
    return {k:v for k,v in data.items() if k not in ('rows','formulas')} | dict(suggested_target=target,
        mapping=heuristic(data['columns'], target, template) if target else [], template=template['name'] if template else None, row_count=len(data['rows']))


def validate_mapping(target, columns, headers):
    specs = {f['key']: f for f in fields(target)}
    seen, seen_columns = set(), set()
    for c in columns:
        if c.column not in headers or c.column in seen_columns: raise HTTPException(422, 'Неизвестная или повторная колонка')
        seen_columns.add(c.column)
        if c.field is None: continue
        if c.field not in specs and not (target == 'tables' and re.fullmatch(r'column_[a-z]{1,3}', c.field)):
            raise HTTPException(422, 'Неизвестное поле цели')
        if c.field in seen: raise HTTPException(422, 'Одно поле нельзя назначить двум колонкам')
        seen.add(c.field)
    missing = [f['label'] for f in specs.values() if f['required'] and f['key'] not in seen]
    if missing: raise HTTPException(422, 'Сопоставьте обязательные поля: '+', '.join(missing))
    if target == 'procurement' and not seen.intersection(('code', 'ean')):
        raise HTTPException(422, 'Сопоставьте код товара или штрихкод')
    if target == 'procurement' and not seen.intersection(PARAMETER_LABELS):
        raise HTTPException(422, 'Сопоставьте хотя бы один параметр закупки')


def convert(value, spec, transform):
    value = str(value or '').strip()
    if not value: return ''
    if spec['type'] == 'number':
        text = re.sub(r'[\s\u00a0₽]', '', value).removesuffix('руб.').removesuffix('руб')
        if transform.decimal == ',': text = text.replace(',', '.')
        number = Decimal(text) * Decimal(str(transform.multiplier)) * transform.sign
        if not number.is_finite() or abs(number) > Decimal('1e16'): raise ValueError('Некорректное число')
        return format(number, 'f')
    if spec['type'] == 'date':
        if transform.date_format == 'excel' or (transform.date_format == 'auto' and re.fullmatch(r'\d+(?:\.0+)?', value)):
            return str(date(1899, 12, 30)+timedelta(days=int(Decimal(value))))
        formats = ['%d.%m.%Y', '%Y-%m-%d', '%d/%m/%Y'] if transform.date_format == 'auto' else [transform.date_format]
        for fmt in formats:
            try: return str(datetime.strptime(value, fmt).date())
            except ValueError: pass
        raise ValueError('Неверный формат даты')
    return value


def workbook(rows, title='Импорт'):
    book = Workbook(); sheet = book.active; sheet.title = title
    for values in rows:
        sheet.append([str(v) if v is not None else '' for v in values])
        for cell in sheet[sheet.max_row]: cell.data_type = 's'  # no formula injection, preserve identifiers
    out = io.BytesIO(); book.save(out); book.close(); return out.getvalue()


def normalize(db, user, body):
    allowed(user, body.target)
    data = source(body); headers = {c['column']:c['label'] for c in data['columns']}
    validate_mapping(body.target, body.columns, headers)
    specs = {f['key']:f for f in fields(body.target)}
    mapped = [c for c in body.columns if c.field]
    errors, rows, unknown = [], [], {}
    from . import import_dictionaries as dictionaries
    dictionaries_by_kind = {f['dictionary']: dictionaries.listing(db, user, f['dictionary'])['items'] for f in specs.values() if f['dictionary']}
    for n, raw in data['rows']:
        row = {}
        for c in mapped:
            spec = specs.get(c.field, field(c.field, headers[c.column]))
            if (n,c.column) in data['formulas']:
                errors.append(dict(row=n,column=c.column,reason='Формула в исходной ячейке: замените подтверждённым значением'))
                continue
            try:
                value = convert(raw.get(c.column, ''), spec, c.transform)
                if spec['required'] and not value: raise ValueError('Обязательное значение пусто')
                kind = spec['dictionary']
                if value and kind:
                    value = body.resolutions.get(kind, {}).get(value, value)
                    found = next((x for x in dictionaries_by_kind[kind] if not x['archived'] and value.casefold() in (x['key'].casefold(), x['name'].casefold())), None)
                    if not found: unknown[(kind,value)] = dict(kind=kind, value=value, reason='Новое значение справочника')
                    else: value = found['key']
                row[c.field] = value
            except (ValueError, InvalidOperation, OverflowError):
                errors.append(dict(row=n, column=c.column, reason='Неверное значение: '+spec['label']))
        rows.append(row)
    if body.target == 'bank_statement':
        return '', errors, [], rows, data['sheet'], [line for line, _ in data['rows']]
    if len(rows) > reader.MAX_ROWS: raise HTTPException(422, 'Слишком много строк')
    order = [c.field for c in mapped]
    if body.target == 'procurement':
        return '', errors, [], [(n, row) for (n, _), row in zip(data['rows'], rows)], '', order
    if body.target == 'tables':
        labels = [specs.get(c.field, field(c.field, headers[c.column]))['label'] for c in mapped]
        normalized_rows = [labels]+[[r.get(k, '') for k in order] for r in rows]
    elif body.target == 'cash':
        # Exact existing «Затраты факт» format, including bank movement columns.
        normalized_rows = [['Месяц', 'Статья', '', 'Контрагент', 'Дата', 'Т-банк расход', 'Т-банк приход', 'Т-банк кредит', 'Т-банк остаток', 'Примечание']]
        for r in rows:
            direction = r.get('direction', 'out').casefold()
            if direction not in ('out','in','расход','приход','списание','поступление',''):
                errors.append(dict(row=len(normalized_rows)+1, reason='Направление: приход или расход'))
            amount = r.get('amount', '')
            if amount and Decimal(amount) < 0:
                errors.append(dict(row=len(normalized_rows)+1, reason='Сумма должна быть положительной; выберите направление или знак'))
            code = r.get('category', '')
            from .cash_import import CATEGORIES
            label = CATEGORIES[code][0] if code in CATEGORIES else code
            normalized_rows.append([r.get('period') or r.get('date'), label, '', r.get('counterparty'), r.get('date'),
                                    amount if direction not in ('in','приход','поступление') else '',
                                    amount if direction in ('in','приход','поступление') else '', '', '', r.get('note')])
    elif body.target == 'warehouse':
        if not body.as_of: raise HTTPException(422, 'Выберите дату полного снимка остатков')
        # Feed the established grouped 1C parser; synthetic labels must remain non-article text.
        normalized_rows = [[f'Период: {body.as_of:%d.%m.%Y}']]
        for warehouse in dict.fromkeys(r.get('warehouse','') for r in rows):
            from .onec_stock import code_like
            if code_like(warehouse): errors.append(dict(reason='Название склада похоже на артикул в формате 1С: '+warehouse))
            part = [r for r in rows if r.get('warehouse') == warehouse]
            try: total = sum((Decimal(r.get('quantity') or 0) for r in part), Decimal(0))
            except InvalidOperation: total = 0
            normalized_rows.append([warehouse, str(total)])
            for r in part:
                if not code_like(r.get('sku','')): errors.append(dict(reason='Артикул не поддерживается существующим форматом 1С: '+r.get('sku','')))
            normalized_rows.extend([[r.get('sku'), r.get('name') or 'Товар', r.get('quantity')] for r in part])
    else:
        order = ['sku', 'cost'] if body.target == 'costs' else order
        labels = ['SKU','Себестоимость'] if body.target == 'costs' else [specs[k]['label'] for k in order]
        normalized_rows = [labels]+[[r.get(k, '') for k in order] for r in rows]
    title = 'Затраты факт' if body.target == 'cash' else 'Импорт'
    content = base64.b64encode(workbook(normalized_rows, title)).decode()
    return content, errors, list(unknown.values()), rows, title, order


def preview(db, user, body):
    content, errors, unknown, rows, title, order = normalize(db, user, body)
    if body.target == 'bank_statement':
        from . import bank_statements
        result = bank_statements.preview_tabular(db, user, body.content, zip(order, rows), errors, title)
        display = [dict(row=row['line'], status={'new': 'new', 'existing': 'unchanged', 'unclear': 'errors'}[row['status']],
                        reasons=[row['reason']] if row.get('reason') else [],
                        values={label: row.get(key) for key, label in (
                            ('day', 'Дата операции'), ('amount', 'Сумма, ₽'), ('account', 'Счёт компании'),
                            ('number', 'Номер документа'), ('counterparty', 'Контрагент'),
                            ('counter_account', 'Счёт контрагента'))})
                   for row in result['rows']]
        display_errors = [dict(row=row['line'], reason=row['reason']) for row in result['rows'] if row.get('reason')]
        return dict(target=body.target, filename='bank-statement', content='', destination={}, preview=result,
                    rows=display, errors=display_errors, dictionary_values=[],
                    can_apply=not result['applied'] and bool(result['new'] or result['existing']),
                    history=bank_statements.HREF)
    filename = 'normalized-'+hashlib.sha256(body.filename.encode()).hexdigest()[:12]+'.xlsx'
    result, destination, display = {}, {}, []
    if body.target == 'procurement':
        from . import import_procurement
        return import_procurement.review(db, user, filename, rows, errors)
    if not errors and not unknown:
        from ..domains.platform_v3 import catalog, finance_input, admin_knowledge
        if body.target == 'products':
            from ..domains import sku_matrix
            from .product_template import COLUMNS
            labels = {k:v for k,v,_ in COLUMNS}
            destination = dict(xlsx_base64=content, sheet_name=title, header_row=1, mapping={k:labels[k] for k in order}, links=[])
            result = catalog.preview(sku_matrix.Preview(**destination), Response(), user, db)
            for r in result['rows']:
                candidate = next((c for c in r['candidates'] if any(x in c['reasons'] for x in ('exact_internal_code','exact_ean'))), None)
                reasons = r['defects'] or ([] if candidate else r['new_product_errors'])
                display.append(dict(row=r['row'], status='errors' if reasons else 'changed' if candidate and candidate['changes'] else 'unchanged' if candidate else 'new',
                                    reasons=reasons, values=r['facts'], changes=candidate['changes'] if candidate else []))
        elif body.target == 'costs':
            destination = dict(filename=filename, content=content)
            result = finance_input.cost_preview(finance_input.FinanceFile(**destination), user, db)
            display = [dict(row=r['line'], status='errors' if r['error'] else 'unchanged' if r['before'] is not None and Decimal(r['before']) == Decimal(r['amount']) else 'changed',
                            values={'SKU':r['code'], 'Было, ₽':r['before'] if r['before'] and Decimal(r['before']) else None, 'Станет, ₽':r['amount']}, reasons=[r['error']] if r['error'] else []) for r in result['items']]
        elif body.target == 'cash':
            destination = dict(filename=filename, content=content)
            result = finance_input.import_preview(finance_input.FinanceFile(**destination), user, db)
            display = [dict(row=i+2, status='errors' if r.get('review') else 'unchanged' if r.get('existing_id') else 'new',
                            values={'Дата':r.get('paid_on'), 'Сумма, ₽':r['amount'], 'Статья':r['category'], 'Направление':r['direction']}, reasons=r.get('issues',[])) for i,r in enumerate(result.get('rows', []))]
            if not display:
                # The source is the caller's uploaded file. No hidden ledger/payroll rows are read back.
                display = [dict(row=i+2,status='errors' if result['invalid_rows'] else 'new',values=r,reasons=[]) for i,r in enumerate(rows)]
            if result['invalid_rows'] or result['needs_classification']: errors.append(dict(reason='Есть ошибки или неразнесённые статьи в предпросмотре ДДС'))
        elif body.target == 'warehouse':
            destination = dict(filename=filename, content_base64=content, as_of=body.as_of.isoformat(), dry_run=True)
            result = admin_knowledge.warehouse_file(admin_knowledge.WarehouseFile(**destination), user, db)
            changes = {r['code']:r for r in result['changes']}
            unmatched = {r['code'] for r in result['unmatched']}
            display = [dict(row=i+2, status='new' if r['sku'] in unmatched else 'changed' if r['sku'] in changes else 'unchanged', values=r,
                            reasons=['Артикул ещё не сопоставлен с SKU; сохранится в снимке 1С'] if r['sku'] in unmatched else
                            [str(changes[r['sku']]['before'])+' → '+str(changes[r['sku']]['after'])] if r['sku'] in changes else []) for i,r in enumerate(rows)]
            for r in result['changes']:
                if r['code'] not in {x['sku'] for x in rows}:
                    display.append(dict(row=r['code'],status='changed',reasons=['Отсутствует в полном снимке: '+str(r['before'])+' → '+str(r['after'])]))
        else:
            from . import ai_table_import
            result = ai_table_import.preview(base64.b64decode(content), filename, title, header_row=1)
            destination = dict(preview=result['preview'], preview_hash=result['preview_hash'])
            errors.extend(result['preview']['errors'])
            display = [dict(row=i+2, status='new', values=r, reasons=[]) for i,r in enumerate(rows)]
    errors.extend(dict(row=r['row'], reason=str(r['reasons'])) for r in display if r['status'] == 'errors')
    return dict(target=body.target, filename=filename, content=content, destination=destination, preview=result,
                rows=display, errors=errors, dictionary_values=unknown, can_apply=bool(result and not errors and not unknown),
                history={'products':'/products?tab=import#catalog-import-history','costs':'/finance?tab=costs','cash':'/finance?tab=expenses&expenseTab=imports',
                         'warehouse':'/supply?tab=warehouse','tables':'/tables'}[body.target])


def save_template(db, user, body):
    allowed(user, body.target)
    headers = signature(body.header_signature)
    mapping = {normalize_header(k):v for k,v in body.mapping.items()}
    specs = {f['key'] for f in fields(body.target)}
    if len(mapping.values()) != len(set(mapping.values())) or any(k not in headers for k in mapping): raise HTTPException(422, 'Некорректное сопоставление шаблона')
    if any(v not in specs and not (body.target == 'tables' and re.fullmatch(r'column_[a-z]{1,3}',v)) for v in mapping.values()): raise HTTPException(422, 'Неизвестное поле цели')
    row = ImportTemplate(tenant_id=user['tenant_id'], created_by=user['id'], target=body.target, name=body.name,
                         header_signature=headers, mapping=mapping, transforms={normalize_header(k):v.model_dump() for k,v in body.transforms.items()})
    db.add(row); db.flush(); log(db,user,'import.template_created',{'id':row.id,'target':row.target}); return template_out(row)


def edit_template(db, user, identity, body):
    row = db.scalar(select(ImportTemplate).where(ImportTemplate.tenant_id == user['tenant_id'], ImportTemplate.id == identity).with_for_update())
    if not row: raise HTTPException(404, 'Шаблон не найден')
    allowed(user,row.target); claim(db,row,body.version)
    if body.name is not None: row.name = body.name
    if body.archived is not None: row.archived = body.archived
    db.flush(); log(db,user,'import.template_updated',{'id':row.id,'version':row.version,'archived':row.archived}); return template_out(row)
