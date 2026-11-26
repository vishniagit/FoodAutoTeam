"""Read and write the owner's matrix workbook without evaluating formulas."""
import hashlib
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .catalog_code_reservation import canonical_code
from .sku_matrix import MAX_FILE
from fastapi import HTTPException

MAIN = {
    'wb_article': 'Артикул продавца на WB', 'wb_sku': 'SKU WB',
    'ozon_article': 'Артикул продавца на Ozon', 'ozon_sku': 'SKU Ozon',
    'ean': 'ШК', 'ff_code': 'КОД ФФ', 'code': 'Новое SKU Slim Team',
    'name': 'Новое название Slim Team', 'kind': 'Комплектация',
    'status': 'Статус', 'sku_id': 'Внутренний ID',
}
RECIPE_CODE = MAIN['code']
RECIPE_ARTICLES = ('WB артикул', 'OZON артикул')
MAIN_STATUSES = {'active': 'Активен', 'paused': 'Не активен', 'archived': 'Выведен', 'draft': 'Новинка'}
RECIPE_STATUSES = {'active': 'действующий', 'paused': 'заморожен', 'archived': 'выведен', 'draft': 'новинка'}
STATUS_VALUES = {
    'новинка': 'active', 'активен': 'active', 'активна': 'active', 'активный': 'active', 'активная': 'active',
    'действующий': 'active', 'действующая': 'active',
    'не активен': 'paused', 'не активна': 'paused', 'не активный': 'paused', 'не активная': 'paused',
    'неактивен': 'paused', 'неактивна': 'paused', 'неактивный': 'paused', 'неактивная': 'paused',
    'заморожен': 'paused', 'заморожена': 'paused', 'замороженный': 'paused', 'замороженная': 'paused',
    'выведен': 'archived', 'выведена': 'archived', 'выведенный': 'archived', 'выведенная': 'archived',
    'пауза': 'paused', 'черновик': 'draft',
}
OFFER_COLUMNS = ('ID карточки платформы', 'Площадка SlimTeam', MAIN['sku_id'], 'SKU площадки')
MAX_ROWS = 5000
MAX_COLS = 250


def header(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip().casefold()


def cell_text(value):
    if value is None:
        return ''
    if isinstance(value, (int, float)):
        value = format(Decimal(str(value)), 'f')
    value = str(value).strip()
    if re.fullmatch(r'[+-]?\d+(?:\.\d+)?[eE][+-]?\d{1,3}|[+-]?\d+\.0+', value):
        try:
            number = Decimal(value)
            if -100 < number.adjusted() < 100:
                value = format(number, 'f')
                if '.' in value:
                    value = value.rstrip('0').rstrip('.')
        except InvalidOperation:
            pass
    return '' if re.fullmatch(r'-*\s*нет\s+мп\s*-*', value, re.I) else value


def read_book(data):
    if not data:
        raise ValueError('Файл XLSX пуст')
    if len(data) > MAX_FILE:
        raise ValueError('Загрузите XLSX размером до 5 МиБ')
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 100 or sum(i.file_size for i in entries) > 20 * 1024 * 1024:
                raise ValueError('Превышен предел распаковки XLSX')
            if len({i.filename for i in entries}) != len(entries):
                raise ValueError('Повтор части XLSX')
            for entry in entries:
                path = PurePosixPath(entry.filename)
                if (path.is_absolute() or '..' in path.parts or entry.flag_bits & 1 or
                        'vbaproject' in entry.filename.lower() or entry.file_size > 10 * 1024 * 1024):
                    raise ValueError('Некорректная часть XLSX')
                if entry.filename.endswith(('.xml', '.rels')) and re.search(
                        br'\x00|<!\s*(DOCTYPE|ENTITY)\b', archive.read(entry), re.I):
                    raise ValueError('XLSX содержит недопустимый XML')
        return load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    except (BadZipFile, InvalidFileException, KeyError, OSError, SyntaxError) as exc:
        raise ValueError('Повреждённый XLSX') from exc


def parse(data):
    """Return normalized useful columns, with original Excel row numbers."""
    workbook = read_book(data)
    sheets = {}
    required = {header(label): label for key, label in MAIN.items() if key != 'sku_id'}
    partial_header = None
    try:
        for sheet in workbook:
            # Read one extra row to detect oversize sheets even without a declared dimension.
            if (sheet.max_row or 0) > MAX_ROWS or (sheet.max_column or 0) > MAX_COLS:
                raise ValueError('Слишком много строк или столбцов в XLSX')
            for number, cells in enumerate(sheet.iter_rows(max_col=min(sheet.max_column or MAX_COLS, MAX_COLS),
                                                          max_row=min(sheet.max_row or MAX_ROWS + 1, MAX_ROWS + 1),
                                                          values_only=True), 1):
                if number > 30:
                    break
                columns = {header(value): index for index, value in enumerate(cells) if header(value)}
                kind = None
                if required.keys() <= columns.keys():
                    kind = 'main'
                elif header(RECIPE_CODE) in columns and any(re.fullmatch(r'компонент \d+,\s*код', k) for k in columns):
                    kind = 'recipes'
                elif {header(value) for value in OFFER_COLUMNS} <= columns.keys():
                    kind = 'offers'
                if {header(MAIN['code']), header(MAIN['name'])} <= columns.keys():
                    missing = [label for key, label in required.items() if key not in columns]
                    if missing and (partial_header is None or len(missing) < len(partial_header)):
                        partial_header = missing
                if kind:
                    if kind in sheets:
                        raise ValueError('В XLSX несколько листов с одинаковым назначением')
                    sheets[kind] = (sheet, number, columns)
                    break
        if 'main' not in sheets:
            if partial_header:
                raise ValueError('В матрице отсутствуют колонки: ' + ', '.join(partial_header))
            raise ValueError('Не найден лист с заголовками матрицы Slim Team')
        if 'recipes' not in sheets:
            raise ValueError('Не найден лист с заголовками состава')
        rows, errors = main_rows(*sheets['main'])
        recipes, recipe_errors = recipe_rows(*sheets['recipes'])
        offers = extension_rows(*sheets['offers']) if 'offers' in sheets else []
        return {'sha256': hashlib.sha256(data).hexdigest(), 'rows': rows, 'recipes': recipes,
                'offers': offers, 'explicit_offers': 'offers' in sheets, 'errors': errors + recipe_errors}
    finally:
        workbook.close()


def values(sheet, start):
    for number, cells in enumerate(sheet.iter_rows(min_row=start + 1, max_col=min(sheet.max_column or MAX_COLS, MAX_COLS),
                                                   max_row=min(sheet.max_row or MAX_ROWS + 1, MAX_ROWS + 1),
                                                   values_only=False), start + 1):
        if number > MAX_ROWS:
            raise ValueError('Слишком много строк в XLSX')
        yield number, cells


def read_cell(cells, index, *, decorative=False):
    if index is None or index >= len(cells):
        return ''
    cell = cells[index]
    if cell.data_type == 'f' and not decorative:
        raise ValueError(f'В ячейке {cell.coordinate} формула. Сохраните значения в рабочих колонках и загрузите XLSX снова')
    value = cell_text(cell.value if cell.data_type != 'f' else None)
    if len(value) > 500:
        raise ValueError('Значение в колонке матрицы длиннее 500 символов')
    return value


def problem(row, code, message, *, sheet='matrix', field=None):
    return {'row': row, 'code': code, 'message': message, 'sheet': sheet, 'field': field}


def main_rows(sheet, start, columns):
    indexes = {key: columns.get(header(label)) for key, label in MAIN.items()}
    rows, errors = [], []
    for number, cells in values(sheet, start):
        props = {key: read_cell(cells, index) for key, index in indexes.items()}
        if not any(props[key] for key in ('code', 'name', 'ean', 'wb_sku', 'ozon_sku', 'sku_id')):
            continue
        props.update(row=number, code=props['code'].upper())
        try:
            props['code'] = canonical_code(props['code'])
        except HTTPException:
            errors.append(problem(number, props['code'], 'Укажите корректный код товара Slim Team', field='code'))
        rows.append(props)
    for field, label in [('code', 'Код товара'), ('sku_id', 'Внутренний ID'), ('wb_sku', 'SKU WB'),
                         ('ozon_sku', 'SKU Ozon'), ('ean', 'Штрихкод')]:
        grouped = defaultdict(list)
        for row in rows:
            if row[field]:
                grouped[row[field]].append(row)
        for value, items in grouped.items():
            if len(items) > 1:
                numbers = ', '.join(str(item['row']) for item in items)
                errors.extend(problem(item['row'], item['code'], f'{label} {value} повторяется в строках {numbers}',
                                      field=field) for item in items)
    return rows, errors


def recipe_rows(sheet, start, columns):
    recipes, errors = {}, []
    quantities = any(re.fullmatch(r'компонент \d+, количество', key) for key in columns)
    positions = sorted((int(m[1]), col) for key, col in columns.items()
                       if (m := re.fullmatch(r'компонент\s+(\d+),\s*код', key)))
    for number, cells in values(sheet, start):
        code = read_cell(cells, columns[header(RECIPE_CODE)]).upper()
        if not code:
            continue
        status = read_cell(cells, columns.get(header(MAIN['status'])))
        counts = Counter()
        for pos, col in positions:
            name = read_cell(cells, columns.get(f'компонент {pos}, имя'), decorative=True)
            # The owner template has optional empty slots with a lookup formula;
            # only a named slot can assert that a component code belongs there.
            component = read_cell(cells, col, decorative=not name).upper()
            if component:
                amount = read_cell(cells, columns.get(f'компонент {pos}, количество')) or '1'
                if not amount.isascii() or not amount.isdecimal() or len(amount) > 7 or not 1 <= int(amount) <= 1000000:
                    errors.append(problem(number, code, f'Некорректное количество компонента {pos}', sheet='recipe'))
                else:
                    counts[component] += int(amount)
            elif name:
                errors.append(problem(number, code, f'У компонента {pos} отсутствует код', sheet='recipe'))
        if code in recipes:
            previous_status = recipes[code].get('status')
            if previous_status and status and header(previous_status) != header(status) and (
                    not STATUS_VALUES.get(header(status)) or
                    STATUS_VALUES[header(status)] != STATUS_VALUES.get(header(previous_status))):
                errors.append(problem(number, code, 'В строках комплектации указаны разные статусы', sheet='recipe', field='status'))
            status = previous_status or status
            if quantities:
                counts = Counter(recipes[code]['components']) + counts
            else:
                errors.append(problem(number, code, 'Состав набора повторяется', sheet='recipe'))
        recipes[code] = {'row': number, 'components': dict(counts), 'status': status,
                         'articles': [read_cell(cells, columns.get(header(label))) for label in RECIPE_ARTICLES]}
    return recipes, errors


def extension_rows(sheet, start, columns):
    result = []
    for number, cells in values(sheet, start):
        identity, provider, sku_id, external_sku = (read_cell(cells, columns[header(label)]) for label in OFFER_COLUMNS)
        if identity:
            result.append({'id': identity, 'sku_id': sku_id, 'provider': provider,
                           'external_sku': external_sku, 'row': number})
    return result


def write_book(rows, recipes, offers, *, recipe_statuses=None):
    workbook = Workbook()
    def append(sheet, values):
        sheet.append(values)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = 's'
    main = workbook.active
    main.title = 'Матрица'
    append(main, list(MAIN.values()))
    for row in rows:
        append(main, [row.get(k) for k in MAIN])
    recipe = workbook.create_sheet('Комплектация')
    # Keep the normal repeated-code representation. Split large recipes into
    # bounded column blocks using a quantity column for platform exports.
    length = max((len(components) for _, components, _ in recipes), default=1)
    slots = min(80, max(1, length))
    append(recipe, [RECIPE_CODE, *RECIPE_ARTICLES, MAIN['status'], *(
        label for i in range(1, slots + 1)
        for label in (f'компонент {i}, имя', f'компонент {i}, КОД', f'компонент {i}, количество'))])
    for code, components, articles in recipes:
        for offset in range(0, max(1, len(components)), slots):
            append(recipe, [code, *articles, (recipe_statuses or {}).get(code),
                            *(cell for group in components[offset:offset + slots] for cell in group)])
    extra = workbook.create_sheet('Карточки SlimTeam')
    append(extra, list(OFFER_COLUMNS))
    for row in offers:
        append(extra, [row['id'], row['provider'], row['sku_id'], row['external_sku']])
    extra.sheet_state = 'hidden'
    main.freeze_panes = recipe.freeze_panes = 'A2'
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()
