"""Bounded, non-executing OOXML subset. No formula evaluation or ZIP extraction.

Basis: ECMA-376 https://ecma-international.org/publications-and-standards/standards/ecma-376/
and Microsoft SpreadsheetML structure documentation. Transitional XLSX only.
"""
import base64
import binascii
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

SML = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
DOCREL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
MAX_FILE = 5 * 1024 * 1024


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode()).hexdigest()


def xml(data):
    if b'\x00' in data or re.search(br'<!\s*(DOCTYPE|ENTITY)\b', data, re.I):
        raise ValueError('XML entities/DOCTYPE/не-UTF8 запрещены')
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise ValueError('Некорректный XML внутри XLSX') from None
    count = 0
    stack = [(root, 0)]
    while stack:
        node, depth = stack.pop(); count += 1
        if count > 50000 or depth > 32:
            raise ValueError('XML превышает предел элементов/глубины')
        stack.extend((child, depth + 1) for child in node)
    return root


def part(target):
    if '\\' in target or '?' in target or '#' in target or ':' in target:
        raise ValueError('Некорректный путь части XLSX')
    path = PurePosixPath(target)
    if '..' in path.parts:
        raise ValueError('Выход за пределы ZIP запрещён')
    return str(path).lstrip('/') if target.startswith('/') else str(PurePosixPath('xl') / path)


def workbook(encoded, sheet_name=None, header_row=1):
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError('Нужен корректный base64 XLSX') from None
    if len(data) > MAX_FILE:
        raise ValueError('XLSX превышает 5 МиБ')
    try:
        archive = ZipFile(io.BytesIO(data))
    except BadZipFile:
        raise ValueError('Нужен XLSX OOXML ZIP, не XLS/CSV') from None
    with archive:
        infos = archive.infolist()
        if len(infos) > 100 or len({item.filename for item in infos}) != len(infos):
            raise ValueError('Слишком много частей ZIP или повторяющиеся имена')
        total = 0
        for info in infos:
            path = PurePosixPath(info.filename)
            if path.is_absolute() or '..' in path.parts or '\\' in info.filename or info.flag_bits & 1:
                raise ValueError('Некорректный/зашифрованный ZIP')
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('Символические ссылки ZIP запрещены')
            total += info.file_size
            if total > 20 * 1024 * 1024 or info.file_size > 10 * 1024 * 1024 or info.file_size > max(info.compress_size, 1) * 200:
                raise ValueError('ZIP превышает предел распаковки или compression ratio')
            if 'vbaproject' in info.filename.lower() or '/externallinks/' in info.filename.lower():
                raise ValueError('Макросы и внешние связи не поддерживаются')
        parts = {}
        try:
            for info in infos:
                if info.filename.endswith('.xml') or info.filename.endswith('.rels'):
                    content = archive.read(info)
                    if re.search(br'macroEnabled|vbaProject', content, re.I):
                        raise ValueError('Макросы запрещены')
                    parts[info.filename] = xml(content)
        except (BadZipFile, RuntimeError):
            raise ValueError('Повреждённый ZIP XLSX') from None
    for name, root in parts.items():
        if name.endswith('.rels'):
            if root.tag != f'{{{REL}}}Relationships':
                raise ValueError('Неподдерживаемый namespace отношений XLSX')
            for relationship in root:
                if relationship.get('TargetMode', '').lower() == 'external' or relationship.get('Type', '').endswith('/hyperlink'):
                    raise ValueError('Внешние relationships и hyperlinks запрещены')
                target = relationship.get('Target', '')
                if '..' in PurePosixPath(target).parts or ':' in target or '\\' in target:
                    raise ValueError('Недопустимый relationship target')
    book = parts.get('xl/workbook.xml'); relationships = parts.get('xl/_rels/workbook.xml.rels')
    if book is None or book.tag != f'{{{SML}}}workbook' or relationships is None:
        raise ValueError('Поддерживается стандартный Transitional XLSX workbook')
    relation_map = {}
    for relationship in relationships:
        identity = relationship.get('Id')
        if identity in relation_map:
            raise ValueError('Повторяющийся relationship ID')
        relation_map[identity] = relationship
    sheets = []
    for sheet in book.findall(f'{{{SML}}}sheets/{{{SML}}}sheet'):
        sheets.append(sheet)
    if sheet_name is None:
        return {'source_sha256': hashlib.sha256(data).hexdigest(), 'sheets': [sheet.get('name') for sheet in sheets],
                'parser': 'bounded_transitional_ooxml_values_only'}
    selected = [sheet for sheet in sheets if sheet.get('name') == sheet_name]
    if len(selected) != 1:
        raise ValueError('Укажите точное уникальное имя листа')
    relation = relation_map.get(selected[0].get(f'{{{DOCREL}}}id'))
    if relation is None or not relation.get('Type', '').endswith('/worksheet'):
        raise ValueError('Не найдена связь листа')
    sheet = parts.get(part(relation.get('Target', '')))
    if sheet is None or sheet.tag != f'{{{SML}}}worksheet':
        raise ValueError('Не найден стандартный worksheet')
    if sheet.find(f'{{{SML}}}mergeCells') is not None or sheet.find(f'{{{SML}}}hyperlinks') is not None:
        raise ValueError('Объединённые ячейки и hyperlinks не поддерживаются; сохраните плоскую матрицу')
    shared = []
    for relationship in relationships:
        if relationship.get('Type', '').endswith('/sharedStrings'):
            strings = parts.get(part(relationship.get('Target', '')))
            if strings is None or strings.tag != f'{{{SML}}}sst':
                raise ValueError('Не найден shared string table')
            shared = [''.join(node.itertext()) for node in strings.findall(f'{{{SML}}}si')]
    if len(shared) > 10000 or any(len(value) > 4000 for value in shared):
        raise ValueError('Превышен предел shared strings')
    rows = []; seen_rows = set()
    for row in sheet.findall(f'{{{SML}}}sheetData/{{{SML}}}row'):
        try:
            number = int(row.get('r', ''))
        except ValueError:
            raise ValueError('Строке нужен числовой номер') from None
        if number in seen_rows or number < 1 or number > 100000:
            raise ValueError('Повторяющийся/некорректный номер строки')
        seen_rows.add(number)
        values = {}; types = {}
        for cell in row:
            if cell.tag != f'{{{SML}}}c':
                raise ValueError('Неподдерживаемый элемент строки')
            reference = cell.get('r', '')
            match = re.fullmatch(r'([A-Z]{1,2})([1-9][0-9]*)', reference)
            if not match or int(match[2]) != number or match[1] in values:
                raise ValueError('Повторяющаяся/некорректная координата ячейки')
            col = 0
            for letter in match[1]: col = col * 26 + ord(letter) - 64
            if col in values:
                raise ValueError('Повторяющаяся координата ячейки')
            if col > 64:
                raise ValueError('Максимум 64 колонки')
            if cell.find(f'{{{SML}}}f') is not None:
                raise ValueError('Формулы/кэш формул не импортируются; сохраните значения')
            kind = cell.get('t', 'n'); value = cell.findtext(f'{{{SML}}}v', '')
            if kind == 's':
                try: value = shared[int(value)] if int(value) >= 0 else None
                except (ValueError, IndexError): value = None
                if value is None: raise ValueError('Некорректная ссылка shared string')
            elif kind == 'inlineStr':
                value = ''.join(cell.find(f'{{{SML}}}is').itertext()) if cell.find(f'{{{SML}}}is') is not None else ''
            elif kind not in {'n', 'str'}:
                raise ValueError('Boolean/error/date cells не поддерживаются; используйте явный текст')
            if len(value) > 4000: raise ValueError('Ячейка превышает 4000 символов')
            values[col] = value.strip(); types[col] = kind
        rows.append((number, values, types))
    rows.sort(key=lambda row: row[0])
    headers = next((values for number, values, _ in rows if number == header_row), None)
    header_types = next((types for number, _, types in rows if number == header_row), {})
    if any(kind == 'n' for kind in header_types.values()):
        raise ValueError('Заголовки должны быть текстом')
    if not headers or any(not value for value in headers.values()) or len(set(headers.values())) != len(headers):
        raise ValueError('Нужны непустые уникальные текстовые заголовки')
    records = [(number, values, types) for number, values, types in rows if number > header_row and any(values.values())]
    if len(records) > 500: raise ValueError('Максимум 500 строк данных')
    if not records: raise ValueError('Нет строк данных')
    return {'source_sha256': hashlib.sha256(data).hexdigest(), 'sheets': [sheet.get('name') for sheet in sheets],
            'headers': headers, 'records': records, 'parser': 'bounded_transitional_ooxml_values_only'}


def normalized_name(value):
    return ' '.join(re.findall(r'\w+', value.casefold()))
