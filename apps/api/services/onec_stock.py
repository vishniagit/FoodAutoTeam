"""Own warehouse stock from 1C: the report «Ведомость по товарам на складах».

The report groups rows as warehouse → article (Номенклатура.Артикул) → name,
each with its closing balance (Конечный остаток). It comes as a file saved
from 1C (.xls, .xlsx or copied text) or as rows sent by 1C itself.

A load is a full snapshot of all warehouses on one date. Its articles are
matched to catalog SKUs by code (and by a confirmed 1C product link), and a
matched SKU's stock becomes its converted total over included warehouses.
Unrepresented catalog SKUs have zero stock, including on the first full load.
Articles unknown to the catalog are kept in the snapshot and match as soon
as a SKU with that code appears.
"""
import hashlib
import csv
import io
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile
from sqlalchemy import case, func, select
from ..models import SKU, now
from .catalog_codes import lookup_key, resolver
from ..warehouse_stock_models import WarehouseStockSnapshot as Snapshot, WarehouseStockRow as Row, IntegrationKey, OnecStockSettings
from ..workspace_models import ImportBatch, ProductLink
from zoneinfo import ZoneInfo

MSK = ZoneInfo('Europe/Moscow')
from .audit import log

STREAM = 'onec:stock'
MAX_FILE = 5*1024*1024
MAX_ROWS = 20000
SML = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
DOCREL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
OLE = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
MONTHS = {'января': 1, 'февраля': 2, 'марта': 3, 'апреля': 4, 'мая': 5, 'июня': 6, 'июля': 7, 'августа': 8,
          'сентября': 9, 'октября': 10, 'ноября': 11, 'декабря': 12}
CODE = re.compile(r'[0-9A-Za-zА-Яа-яЁё._/\-]{1,64}')


class StockError(ValueError):
    safe_reason = 'Снимок не принят. Проверьте данные и настройки сопоставления в SlimTeam'


class Stale(StockError):
    """A snapshot older than the one already loaded."""


class FutureDate(StockError):
    """The sender used a business date after today in Moscow."""


class InvalidRow(StockError):
    @property
    def safe_reason(self):
        return str(self)


def text(value):
    """A cell as text; whole numbers lose the '.0' a spreadsheet adds to articles."""
    if value is None: return ''
    if isinstance(value, float) and value.is_integer(): return str(int(value))
    return str(value).replace('\xa0', ' ').strip()


def quantity(value):
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool): return Decimal(str(value))
    raw = re.sub(r'[\s\xa0 ]', '', text(value)).replace(',', '.')
    if not re.fullmatch(r'-?\d{1,12}(\.\d{1,6})?', raw): return None
    try: return Decimal(raw)
    except InvalidOperation: return None


def code_like(value):
    return bool(CODE.fullmatch(value)) and any(c.isdigit() for c in value)


def report_date(value):
    """The last date in «Период: 16 октября 2026 г.» or «Период: 01.10.2026 - 16.10.2026»."""
    found = []
    for d, m, y in re.findall(r'(\d{1,2})\.(\d{1,2})\.(\d{4})', value): found.append((int(y), int(m), int(d)))
    for d, m, y in re.findall(r'(\d{1,2})\s+([а-яё]+)\s+(\d{4})', value.lower()):
        if m in MONTHS: found.append((int(y), MONTHS[m], int(d)))
    for y, m, d in reversed(found):
        try: return date(y, m, d)
        except ValueError: continue
    return None


# Files ----------------------------------------------------------------------

def xml(data):
    if re.search(br'<!\s*(DOCTYPE|ENTITY)\b', data, re.I): raise StockError('XML с DOCTYPE/ENTITY не поддерживается')
    try: return ET.fromstring(data)
    except ET.ParseError: raise StockError('Повреждённый XLSX') from None


def xlsx_rows(data, *, max_rows=MAX_ROWS, preserve_columns=False, reject_formulas=False):
    """Cell values of the first sheet. Values only: formulas give their saved result."""
    try: archive = ZipFile(io.BytesIO(data))
    except BadZipFile: raise StockError('Повреждённый XLSX') from None
    with archive:
        infos = archive.infolist(); total = 0
        if len(infos) > 200: raise StockError('Слишком много частей в XLSX')
        for info in infos:
            path = PurePosixPath(info.filename)
            if path.is_absolute() or '..' in path.parts or info.flag_bits & 1: raise StockError('Некорректный или зашифрованный XLSX')
            total += info.file_size
            if total > 60*1024*1024 or info.file_size > max(info.compress_size, 1)*200: raise StockError('XLSX слишком большой после распаковки')
        names = {info.filename for info in infos}
        def read(name): return xml(archive.read(name)) if name in names else None
        try:
            book, rels = read('xl/workbook.xml'), read('xl/_rels/workbook.xml.rels')
            if book is None or rels is None: raise StockError('Не найден лист в XLSX')
            targets = {r.get('Id'): r.get('Target', '') for r in rels.findall(f'{{{REL}}}Relationship')}
            def resolve(target):
                if '..' in PurePosixPath(target).parts or ':' in target: raise StockError('Некорректная ссылка внутри XLSX')
                return target.lstrip('/') if target.startswith('/') else str(PurePosixPath('xl')/target)
            sheet = book.find(f'{{{SML}}}sheets/{{{SML}}}sheet')
            if sheet is None or sheet.get(f'{{{DOCREL}}}id') not in targets: raise StockError('Не найден лист в XLSX')
            root = read(resolve(targets[sheet.get(f'{{{DOCREL}}}id')]))
            strings = next((read(resolve(r.get('Target', ''))) for r in rels.findall(f'{{{REL}}}Relationship') if r.get('Type', '').endswith('/sharedStrings')), None)
        except (BadZipFile, KeyError, RuntimeError): raise StockError('Повреждённый XLSX') from None
    if root is None: raise StockError('Не найден лист в XLSX')
    shared = [''.join(si.itertext()) for si in strings.findall(f'{{{SML}}}si')] if strings is not None else []
    result = []
    for row in root.iter(f'{{{SML}}}row'):
        cells = []
        for cell in row.findall(f'{{{SML}}}c'):
            if reject_formulas and cell.find(f'{{{SML}}}f') is not None: raise StockError('Формулы в финансовом источнике не поддерживаются')
            kind, value = cell.get('t', 'n'), cell.findtext(f'{{{SML}}}v')
            if kind == 's':
                try: value = shared[int(value)]
                except (TypeError, ValueError, IndexError): value = None
            elif kind == 'inlineStr': value = ''.join(cell.find(f'{{{SML}}}is').itertext()) if cell.find(f'{{{SML}}}is') is not None else None
            elif kind not in ('n', 'str'): value = None
            match = re.fullmatch(r'([A-Z]{1,3})\d+', cell.get('r', ''))
            column = 0
            for letter in (match[1] if match else ''): column = column*26+ord(letter)-64
            cells.append((column or len(cells)+1, value))
        if preserve_columns:
            width=max((column for column, _ in cells), default=0)
            if width > 250: raise StockError('Слишком много столбцов')
            values=[None]*width
            for column, value in cells: values[column-1]=value
            result.append(values)
        else:
            result.append([v for _, v in sorted(cells, key=lambda c: c[0])])
        if len(result) > max_rows: raise StockError(f'Максимум {max_rows} строк')
    return result


def xls_rows(data):
    import xlrd
    try:
        book = xlrd.open_workbook(file_contents=data, on_demand=True)
        sheet = book.sheet_by_index(0)
    except Exception: raise StockError('Не удалось прочитать XLS: сохраните отчёт фулфилмента заново или в формате XLSX') from None
    if sheet.nrows > MAX_ROWS: raise StockError(f'Максимум {MAX_ROWS} строк')
    return [[sheet.cell_value(r, c) if sheet.cell_type(r, c) in (xlrd.XL_CELL_TEXT, xlrd.XL_CELL_NUMBER) else None for c in range(sheet.ncols)] for r in range(sheet.nrows)]


def text_rows(data, delimiter=None):
    for encoding in ('utf-8-sig', 'cp1251'):
        try: content = data.decode(encoding); break
        except UnicodeDecodeError: continue
    else:
        raise StockError('Текст отчёта должен быть в UTF-8 или Windows-1251') from None
    if '\x00' in content: raise StockError('Поддерживаются файлы XLS, XLSX или текст отчёта')
    lines = content.splitlines()
    if len(lines) > MAX_ROWS*2: raise StockError(f'Максимум {MAX_ROWS} строк')
    delimiter = delimiter or ('\t' if '\t' in content else ';' if content.count(';') > len(lines) else None)
    if delimiter:
        try:
            return list(csv.reader(io.StringIO(content), delimiter=delimiter))
        except csv.Error:
            raise StockError('Не удалось прочитать CSV или TSV. Проверьте разделители, кавычки и длину полей') from None
    # Copied report text: the balance is the number after the last wide gap.
    result = []
    for line in lines:
        match = re.fullmatch(r'\s*(.*?)(?:\s{2,}(-?\d[\d \xa0\u202f]*(?:[.,]\d+)?))?\s*', line)
        result.append([match[1], match[2]] if match[2] else [match[1]])
    return result


def file_rows(data, filename=''):
    if not data: raise StockError('Файл пустой')
    if len(data) > MAX_FILE: raise StockError('Файл больше 5 МБ')
    if data[:4] == b'PK\x03\x04': return xlsx_rows(data)
    if data[:8] == OLE: return xls_rows(data)
    if filename.lower().endswith(('.xls', '.xlsx')) and b'<html' in data[:2000].lower(): raise StockError('Этот .xls — веб-страница: сохраните отчёт фулфилмента как «Лист Excel»')
    delimiter = ';' if filename.lower().endswith('.csv') else '\t' if filename.lower().endswith('.tsv') else None
    return text_rows(data, delimiter)


# Report layout ---------------------------------------------------------------

def parse(rows):
    """Items {warehouse, code, name, quantity}, report date and warnings from report rows."""
    items, warnings, totals = {}, [], {}
    as_of = warehouse = pending = None
    def add(item):
        key = (item['warehouse'], item['code'])
        if key in items: items[key]['quantity'] += item['quantity']
        else: items[key] = item
    for number, cells in enumerate(rows, 1):
        values = [text(v) if not isinstance(v, (int, float)) or isinstance(v, bool) else v for v in cells]
        values = [v for v in values if v != '' and v is not None]
        if not values: continue
        label = text(values[0])
        rest = values[1:]
        numbers = [q for q in (quantity(v) for v in rest) if q is not None]
        words = [text(v) for v in rest if quantity(v) is None]
        amount = numbers[-1] if numbers else None
        if label.lower().startswith('период'):
            as_of = report_date(' '.join([label, *words])) or as_of
            continue
        if pending:
            if amount == pending['quantity'] and not code_like(label):
                pending['name'] = label[:500]; add(pending); pending = None
                continue
            add(pending); pending = None
        if amount is None: continue
        if label.lower().startswith('итог'): break
        if code_like(label):
            item = {'warehouse': warehouse or 'Склад', 'code': label, 'name': '', 'quantity': amount}
            if words: item['name'] = words[0][:500]; add(item)
            else: pending = item
        else:
            warehouse = label[:200]; totals[warehouse] = amount
    if pending: add(pending)
    result = list(items.values())
    for name, total in totals.items():
        counted = sum((i['quantity'] for i in result if i['warehouse'] == name), Decimal(0))
        if counted != total: warnings.append(f'{name}: сумма по товарам {fmt(counted)} не равна итогу склада {fmt(total)}')
    return result, as_of, warnings


def fmt(value):
    value = Decimal(value)
    return f'{value.normalize():f}' if value != value.to_integral_value() else str(int(value))


def normalized(items):
    """Validated items from rows sent by 1C."""
    merged = {}
    for number, raw in enumerate(items, 1):
        code, warehouse = text(raw.get('code')), text(raw.get('warehouse')) or 'Склад'
        amount = quantity(raw.get('quantity'))
        if not code or len(code) > 64: raise InvalidRow(f'Строка {number}: нужен артикул до 64 символов')
        if amount is None: raise InvalidRow(f'Строка {number}: количество должно быть числом')
        key = (warehouse[:200], code)
        if key in merged: merged[key]['quantity'] += amount
        else: merged[key] = {'warehouse': key[0], 'code': code, 'name': text(raw.get('name'))[:500], 'quantity': amount}
    return list(merged.values())


# Snapshot ------------------------------------------------------------------

def units(value):
    return max(0, int(Decimal(value).to_integral_value(ROUND_HALF_UP)))


def latest(db, tenant):
    return db.scalar(select(Snapshot).where(Snapshot.tenant_id == tenant).order_by(Snapshot.as_of.desc(), Snapshot.created_at.desc(), Snapshot.id.desc()).limit(1))


def article_links(db, tenant):
    links = {}
    for link in db.scalars(select(ProductLink).where(ProductLink.tenant_id == tenant,
            ProductLink.system == 'onec', ProductLink.status == 'confirmed').order_by(ProductLink.id)):
        if link.external_id in links:
            raise StockError('Несколько подтверждённых связей фулфилмента для артикула ' + link.external_id)
        if link.unit_factor <= 0:
            raise StockError('Подтвердите коэффициент фулфилмента для артикула ' + link.external_id)
        links[link.external_id] = link
    return links


def catalog(db, tenant, *, links=None):
    current, previous = resolver(db, tenant)
    skus = {**previous, **current, **{sku.code: sku for sku in current.values()}}
    by_id = {s.id: s for s in skus.values()}
    for code, link in (article_links(db, tenant) if links is None else links).items():
        if link.sku_id in by_id:
            skus[code] = by_id[link.sku_id]
    # A same-code product must not bypass an explicit pending/rejected decision.
    from ..warehouse_stock_models import FulfillmentDecision
    for decision in db.scalars(select(FulfillmentDecision).where(FulfillmentDecision.tenant_id == tenant,
            FulfillmentDecision.kind == 'article', FulfillmentDecision.status.not_in(('confirmed_claude', 'confirmed_human')))):
        skus.pop(decision.code, None)
        skus.pop(lookup_key(decision.code), None)
    return skus


def validate_date(as_of):
    if as_of is None:
        raise StockError('Не найдена дата отчёта: укажите её')
    if as_of > now().astimezone(MSK).date():
        raise FutureDate('Дата снимка фулфилмента не может быть в будущем (МСК)')


def snapshot_items(db, tenant, snapshot):
    return [{'warehouse': r.warehouse, 'code': r.code, 'name': r.name, 'quantity': r.quantity}
        for r in db.scalars(select(Row).where(Row.tenant_id == tenant, Row.snapshot_id == snapshot.id))]


def totals_by_sku(db, tenant, items, *, warehouses=None):
    links = article_links(db, tenant)
    skus = catalog(db, tenant, links=links)
    settings = monitor_settings(db, tenant)
    excluded = set(settings.excluded_warehouses if settings else [])
    totals, matched, quantities, names = {}, {}, {}, {}
    for item in items:
        code = item['code']
        names.setdefault(code, item['name'])
        quantities.setdefault(code, Decimal(0))
        if item['warehouse'] not in excluded:
            quantities[code] += item['quantity']
    factors = {}
    for code, qty in quantities.items():
        matched_code = code if code in skus else lookup_key(code)
        sku = skus.get(matched_code)
        if sku:
            matched[code] = sku
            factor = links[matched_code].unit_factor if matched_code in links else Decimal(1)
            factors[code] = factor
            totals[sku.id] = totals.get(sku.id, Decimal(0)) + qty * factor
    if warehouses is not None:
        for item in items:
            code, warehouse = item['code'], item['warehouse']
            if code in matched and warehouse not in excluded:
                sku_totals = warehouses.setdefault(matched[code].id, {})
                sku_totals[warehouse] = sku_totals.get(warehouse, Decimal(0)) + item['quantity'] * factors[code]
    return skus, matched, totals, quantities, names


def reapply(db, user, snapshot, previous_skus=()):
    """Recalculate raw evidence without pretending a new 1C receipt arrived."""
    from .inventory import reconcile_lots
    _, matched, totals, _, _ = totals_by_sku(db, user['tenant_id'], snapshot_items(db, user['tenant_id'], snapshot))
    identities = set(db.scalars(select(SKU.id).where(SKU.tenant_id == user['tenant_id']))) | set(previous_skus)
    changes, lot_changes = [], []
    for sku in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(identities)).order_by(SKU.id).with_for_update()):
        after = units(totals.get(sku.id, 0))
        if sku.stock != after:
            changes.append({'sku_id': sku.id, 'before': sku.stock, 'after': after})
            sku.stock = after
        lot_changes.extend(reconcile_lots(db, user, sku))
    if lot_changes:
        snapshot.summary = {**snapshot.summary, 'lot_reconciliation': [*snapshot.summary.get('lot_reconciliation', []), *lot_changes]}
    log(db, user, 'warehouse.snapshot_recalculated', {'snapshot_id': snapshot.id, 'changes': changes})
    return {'snapshot_id': snapshot.id, 'matched': len(matched), 'changes': changes}


def load(db, user, items, as_of, *, source, filename='', warnings=(), dry_run=True):
    tenant = user['tenant_id']
    if not items: raise StockError('В отчёте не найдено ни одного артикула с остатком')
    validate_date(as_of)
    if not dry_run:
        integration_lock(db, tenant)
        list(db.scalars(select(SKU).where(SKU.tenant_id == tenant).order_by(SKU.id).with_for_update()))
    if len(items) > MAX_ROWS: raise StockError(f'Максимум {MAX_ROWS} строк')
    items = sorted(items, key=lambda i: (i['warehouse'], i['code']))
    digest = hashlib.sha256(json.dumps({'as_of': as_of.isoformat(), 'items': [[i['warehouse'], i['code'], fmt(i['quantity'])] for i in items]},
                                       ensure_ascii=False).encode()).hexdigest()
    previous = latest(db, tenant)
    replay = None
    if source == 'integration':
        replay = db.scalar(select(Snapshot).where(Snapshot.tenant_id == tenant, Snapshot.source == 'integration',
            Snapshot.as_of == as_of, Snapshot.payload_hash == digest).order_by(Snapshot.created_at.desc(), Snapshot.id.desc()).limit(1))
    if previous and previous.as_of > as_of and replay is None:
        raise Stale(f'Уже загружены остатки на {previous.as_of:%d.%m.%Y}; отчёт на {as_of:%d.%m.%Y} старше')
    skus, matched, sku_totals, totals, names = totals_by_sku(db, tenant, items)
    if any(units(qty) > 2**31-1 for qty in sku_totals.values()):
        raise InvalidRow('После сопоставления остаток одного товара превысил допустимый предел 2 147 483 647 шт.')
    # Full 1C snapshots are authoritative for the whole own warehouse, even
    # on the first load: old manually entered balances must not survive.
    affected = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    if previous:
        for item in snapshot_items(db, tenant, previous):
            code = item['code']
            sku = skus.get(code) or skus.get(lookup_key(code))
            if sku:
                affected[sku.id] = sku
    before = {sid for sid in affected if sid not in sku_totals}
    changes = [{'code': s.code, 'name': s.name, 'before': s.stock, 'after': units(sku_totals.get(sid, 0))}
        for sid, s in sorted(affected.items()) if s.stock != units(sku_totals.get(sid, 0))]
    warnings = list(warnings)+[f'{code}: отрицательный остаток {fmt(q)}, в товар записан 0' for code, q in totals.items() if q < 0]
    unmatched = [{'code': c, 'name': names[c], 'quantity': fmt(q)}
                 for c, q in sorted(totals.items(), key=lambda item: (-item[1], item[0])) if c not in matched]
    if unmatched and source == 'integration':
        warnings.append(f'Есть артикулы без сопоставления с товарами ({len(unmatched)}). Снимок сохраняет их для проверки')
    warehouses = {}
    for i in items:
        w = warehouses.setdefault(i['warehouse'], {'name': i['warehouse'], 'rows': 0, 'total': Decimal(0)})
        w['rows'] += 1; w['total'] += i['quantity']
    report = {'as_of': as_of.isoformat(), 'rows': len(items), 'articles': len(totals), 'total': fmt(sum(totals.values(), Decimal(0))),
              'warehouses': [{**w, 'total': fmt(w['total'])} for w in warehouses.values()],
              'matched': len(matched),
              'unmatched': unmatched,
              'changes': changes, 'zeroed': sum(1 for sid in before if affected[sid].stock),
              'warnings': warnings, 'dry_run': dry_run, 'unchanged': False}
    if replay:
        return {**report, 'unchanged': True, 'snapshot_id': replay.id, 'changes': [], 'zeroed': 0,
                'historical_replay': replay.id != previous.id}
    if source != 'integration' and previous and previous.payload_hash == digest and not changes:
        if not dry_run:
            from .inventory import reconcile_lots
            lot_changes = []
            for sku in affected.values():
                lot_changes.extend(reconcile_lots(db, user, sku))
            if lot_changes:
                previous.summary = {**previous.summary, 'lot_reconciliation': [
                    *previous.summary.get('lot_reconciliation', []), *lot_changes]}
        return {**report, 'unchanged': True, 'snapshot_id': previous.id}
    if dry_run: return report
    snapshot = Snapshot(tenant_id=tenant, as_of=as_of, source=source, filename=filename[:255], payload_hash=digest, row_count=len(items),
                        total=sum(totals.values(), Decimal(0)), author=str(user['id'])[:200],
                        summary={'warehouses': report['warehouses'], 'matched': len(matched), 'unmatched': len(report['unmatched']), 'warnings': warnings[:50]})
    db.add(snapshot); db.flush()
    db.add_all(Row(tenant_id=tenant, snapshot_id=snapshot.id, warehouse=i['warehouse'], code=i['code'], name=i['name'], quantity=i['quantity']) for i in items)
    from .inventory import reconcile_lots
    lot_changes = []
    for sid, sku in affected.items():
        sku.stock = units(sku_totals.get(sid, 0))
        lot_changes.extend(reconcile_lots(db, user, sku))
    snapshot.summary = {**snapshot.summary, 'lot_reconciliation': lot_changes}
    batch = db.scalar(select(ImportBatch).where(ImportBatch.tenant_id == tenant, ImportBatch.stream == STREAM, ImportBatch.source_key == digest))
    if batch: batch.revision += 1; batch.updated_at = now()
    else: db.add(ImportBatch(tenant_id=tenant, stream=STREAM, source_key=digest, payload_hash=digest, payload={'snapshot_id': snapshot.id, 'as_of': as_of.isoformat(), 'source': source, 'filename': filename[:255]}, row_count=len(items)))
    log(db, user, 'warehouse.stock_loaded', {'snapshot_id': snapshot.id, 'as_of': as_of.isoformat(), 'source': source, 'rows': len(items),
                                              'matched': len(matched), 'unmatched': len(report['unmatched']), 'changes': changes[:500]})
    return {**report, 'snapshot_id': snapshot.id}


def overview(db, tenant):
    from .queue_health import utc
    snapshot = latest(db, tenant)
    history = [{'id': s.id, 'as_of': s.as_of, 'source': s.source, 'filename': s.filename, 'rows': s.row_count, 'total': fmt(s.total), 'author': s.author, 'loaded_at': utc(s.created_at)}
               for s in db.scalars(select(Snapshot).where(Snapshot.tenant_id == tenant).order_by(Snapshot.created_at.desc()).limit(10))]
    if not snapshot: return {'snapshot': None, 'warehouses': [], 'products': [], 'history': history}
    skus = catalog(db, tenant)
    links = article_links(db, tenant)
    from ..warehouse_stock_models import FulfillmentDecision
    reviewed = set(db.scalars(select(FulfillmentDecision.code).where(
        FulfillmentDecision.tenant_id == tenant, FulfillmentDecision.kind == 'article')))
    config = monitor_settings(db, tenant)
    excluded = set(config.excluded_warehouses if config else [])
    products, warehouses = {}, {}
    for r in db.scalars(select(Row).where(Row.tenant_id == tenant, Row.snapshot_id == snapshot.id).order_by(Row.code)):
        matched_code = r.code if r.code in skus else lookup_key(r.code)
        sku, link = skus.get(matched_code), links.get(matched_code)
        p = products.setdefault(r.code, {'code': r.code, 'name_1c': r.name, 'sku': {'id': sku.id, 'name': sku.name, 'status': sku.status, 'stock': sku.stock} if sku else None,
                                         'has_decision': r.code in reviewed or matched_code in reviewed,
                                         'factor': fmt(link.unit_factor) if link else '1',
                                         'link_id': link.id if link else None,
                                         'total': Decimal(0), 'warehouses': {}})
        p['name_1c'] = p['name_1c'] or r.name
        p['total'] += r.quantity
        p['warehouses'][r.warehouse] = fmt(p['warehouses'].get(r.warehouse, 0)+r.quantity)
        w = warehouses.setdefault(r.warehouse, {'name': r.warehouse, 'included': r.warehouse not in excluded, 'total': Decimal(0), 'articles': 0})
        w['total'] += r.quantity; w['articles'] += 1
    return {'snapshot': {'id': snapshot.id, 'as_of': snapshot.as_of, 'source': snapshot.source, 'filename': snapshot.filename, 'author': snapshot.author,
                         'loaded_at': utc(snapshot.created_at), 'total': fmt(snapshot.total), 'warnings': (snapshot.summary or {}).get('warnings', [])},
            'warehouses': [{**w, 'total': fmt(w['total'])} for w in warehouses.values()],
            'products': [{**p, 'total': fmt(p['total'])} for p in sorted(products.values(), key=lambda p: (-p['total'], p['code']))], 'history': history,
            'stock_mode': 'onec_master', 'settings_version': config.version if config else 0}


def shipment_after_snapshot(snapshot):
    from ..shipment_models import ShipmentPlan as Plan
    from .queue_health import utc
    return True if snapshot is None else (
        (Plan.updated_at > utc(snapshot.created_at)) |
        (Plan.updated_at >= datetime.combine(snapshot.as_of + timedelta(days=1), time.min, tzinfo=MSK).astimezone(timezone.utc)))


def fulfillment_totals(db, tenant, snapshot):
    """Dispatched stock and open marketplace acceptance in the manual register."""
    from ..shipment_models import ShipmentPlan as Plan
    query = select(
        Plan.channel,
        func.sum(Plan.sent_units).label('shipped'),
        func.sum(case((Plan.accepted_final.is_(False), Plan.sent_units - Plan.accepted_units), else_=0)).label('in_transit'),
        func.sum(case((shipment_after_snapshot(snapshot), Plan.sent_units), else_=0)).label('after_snapshot'),
    ).where(Plan.tenant_id == tenant, Plan.cancelled.is_(False), Plan.sent_units > 0).group_by(Plan.channel).order_by(Plan.channel)
    return [dict(row) for row in db.execute(query).mappings()]

# Receipt health -------------------------------------------------------------

def integration_lock(db, tenant):
    """Shared tenant lock for rotation, revocation, receipts and health scans."""
    from sqlalchemy import text as sql_text
    if db.bind.dialect.name == 'postgresql':
        lock = int.from_bytes(hashlib.sha256(('onec-stock:'+tenant).encode()).digest()[:8], 'big', signed=True)
        db.execute(sql_text('SELECT pg_advisory_xact_lock(:key)'), {'key': lock})


def monitor_settings(db, tenant, *, create=False, expected_version=None):
    if create:
        integration_lock(db, tenant)
    query = select(OnecStockSettings).where(OnecStockSettings.tenant_id == tenant)
    row = db.scalar(query.with_for_update().execution_options(populate_existing=True) if create else query)
    if expected_version is not None and (row.version if row else 0) != expected_version:
        from fastapi import HTTPException
        raise HTTPException(409, 'Настройки изменились; обновите страницу')
    if row is None and create:
        row = OnecStockSettings(tenant_id=tenant)
        db.add(row); db.flush()
    return row


def monitor_dict(row):
    return {'version': row.version if row else 0, 'warning_hours': row.warning_hours if row else 24,
            'task_hours': row.task_hours if row else 48, 'notification_role': row.notification_role if row else 'buyer'}


def warehouse_freshness(db, tenant, instant=None):
    """Freshness of the actual stock used by planning, including file imports.

    Stable evidence only: elapsed seconds would invalidate order hashes every
    second. Revoking a receiver key does not make a physical snapshot newer.
    """
    from .queue_health import utc
    snapshot = latest(db, tenant)
    config = monitor_dict(monitor_settings(db, tenant))
    if snapshot is None:
        return {'status': 'no_data', 'stock_fresh': None, 'as_of': None, 'loaded_at': None,
                'source': None, 'warning_hours': config['warning_hours'],
                'reason': 'Нет снимка фулфилмента; дата ручного остатка неизвестна'}
    at = utc(instant or now())
    age = max((at-utc(snapshot.created_at)).total_seconds(),
              (at-datetime.combine(snapshot.as_of + timedelta(days=1), time.min, tzinfo=MSK)).total_seconds(), 0)
    status = 'overdue' if age >= config['task_hours']*3600 else 'warning' if age >= config['warning_hours']*3600 else 'current'
    future = snapshot.as_of > at.astimezone(MSK).date()
    if future:
        status = 'overdue'
    return {'status': status, 'stock_fresh': status != 'overdue', 'as_of': snapshot.as_of.isoformat(),
            'loaded_at': utc(snapshot.created_at).isoformat(), 'source': snapshot.source,
            'warning_hours': config['warning_hours'],
            'reason': 'Дата снимка фулфилмента в будущем: администратор должен откатить снимок' if future else None if status == 'current' else 'Обновите остатки склада фулфилмента: превышен срок свежести'}


def received(db, tenant):
    """Called only after a successful non-preview integration push, including a replay."""
    monitor_settings(db, tenant, create=True).last_received_at = now()


def last_integration_snapshot(db, tenant):
    return db.scalar(select(Snapshot).where(Snapshot.tenant_id == tenant, Snapshot.source == 'integration').order_by(
        Snapshot.created_at.desc(), Snapshot.id.desc()).limit(1))


def last_load(db, tenant):
    from .queue_health import utc
    snapshot = last_integration_snapshot(db, tenant)
    if snapshot is None:
        return None
    articles = db.scalar(select(func.count(func.distinct(Row.code))).where(
        Row.tenant_id == tenant, Row.snapshot_id == snapshot.id))
    return {'as_of': snapshot.as_of, 'loaded_at': utc(snapshot.created_at), 'rows': snapshot.row_count,
            'articles': articles, 'total': fmt(snapshot.total)}


def freshness(db, tenant, instant=None):
    from .queue_health import utc
    instant = utc(instant or now())
    row = monitor_settings(db, tenant)
    config = monitor_dict(row)
    key = db.scalar(select(IntegrationKey).where(IntegrationKey.tenant_id == tenant,
        IntegrationKey.system == 'onec_stock', IntegrationKey.revoked_at.is_(None)))
    snapshot = last_integration_snapshot(db, tenant)
    receipt = utc(row.last_received_at) if row and row.last_received_at else utc(snapshot.created_at) if snapshot else None
    baseline = receipt or (key.created_at if key else None)
    receipt_age = max(0, int((instant-utc(baseline)).total_seconds())) if baseline else None
    data_age = max(0, int((instant-datetime.combine(snapshot.as_of + timedelta(days=1), time.min, tzinfo=MSK)).total_seconds())) if snapshot else None
    age = max([value for value in (receipt_age, data_age) if value is not None], default=None)
    status = 'unconfigured' if not key else 'overdue' if age is not None and age >= config['task_hours']*3600 else 'warning' if age is not None and age >= config['warning_hours']*3600 else 'waiting' if not receipt else 'current'
    if key and snapshot and snapshot.as_of > instant.astimezone(MSK).date():
        status = 'overdue'
    return {'status': status, 'settings': config, 'last_request_at': utc(key.last_used_at) if key and key.last_used_at else None,
        'last_received_at': receipt, 'receipt_recorded': bool(row and row.last_received_at),
        'snapshot_as_of': snapshot.as_of if snapshot else None,
        'receipt_age_seconds': receipt_age, 'data_age_seconds': data_age, 'age_seconds': age,
        'next_expected_at': (utc(receipt)+timedelta(hours=config['warning_hours'])).isoformat() if receipt else None,
        'detail': 'Последний запрос включает предпросмотры. Получение — только успешные полные снимки; дата остатков проверяется отдельно.'}


def freshness_tick(engine, instant=None):
    from sqlalchemy.orm import Session
    from ..models import Notification
    from .operations import exception_task, resolve_task
    instant = instant or now()
    checked = overdue = 0
    with Session(engine) as db:
        tenants = set(db.scalars(select(IntegrationKey.tenant_id).where(IntegrationKey.system == 'onec_stock', IntegrationKey.revoked_at.is_(None))))
        tenants.update(db.scalars(select(OnecStockSettings.tenant_id)))
        tenants.update(db.scalars(select(Notification.tenant_id).where(
            Notification.kind == 'integration.onec_stock_stale', Notification.resolved_at.is_(None))))
        for tenant in sorted(tenants):
            integration_lock(db, tenant)
            state = freshness(db, tenant, instant)
            sync_freshness_notice(db, tenant, state, instant)
            if state['status'] == 'overdue':
                exception_task(db, tenant, 'onec_stock_stale', 'onec_stock',
                    'Склад фулфилмента: проверьте отправку остатков по API', state['settings']['notification_role'])
                overdue += 1
            else:
                resolve_task(db, tenant, 'onec_stock_stale', 'onec_stock')
            checked += 1
        db.commit()
    return {'checked': checked, 'overdue': overdue, 'status': 'complete' if checked else 'not_configured'}


def sync_freshness_notice(db, tenant, state, instant):
    from ..models import Notification
    kind, ref = 'integration.onec_stock_stale', 'onec_stock'
    role = state['settings']['notification_role'] if state['status'] in ('warning', 'overdue') else None
    known = False
    changed = False
    for notice in db.scalars(select(Notification).where(
            Notification.tenant_id == tenant, Notification.kind == kind, Notification.object_ref == ref)):
        if notice.role == role:
            known = True
            if notice.resolved_at is not None:
                notice.resolved_at = notice.read_at = notice.read_by = None
                notice.event_count += 1
                notice.last_event_at = instant
                changed = True
        elif notice.resolved_at is None:
            notice.resolved_at = instant
            changed = True
    if role and not known:
        db.add(Notification(tenant_id=tenant, kind=kind, object_ref=ref, role=role,
                            title='Склад фулфилмента: остатки по API устарели', last_event_at=instant, created_at=instant))
        changed = True
    if changed:
        log(db, {'id': 'worker:onec_freshness', 'tenant_id': tenant}, 'integration.onec_freshness_notice',
            {'status': state['status'], 'role': role})
