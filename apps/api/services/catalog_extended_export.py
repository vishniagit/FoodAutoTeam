"""Bounded literal-text XLSX for a frozen catalog, links, BOM and food facts.

This pure writer does not read a database or establish source currency/access.
The calling API must authorize and freeze every selected source beforehand.
"""
from io import BytesIO
import json
from xml.etree import ElementTree as ET
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from .catalog_export import FIELDS
from .sku_matrix import DOCREL, REL, SML

MAX_ROWS = 5000
MAX_BYTES = 5 * 1024 * 1024
LINK_FIELDS = [('sku_id', 'ID товара'), ('system', 'Система'), ('account', 'Зарегистрированный кабинет'),
               ('external_id', 'Внешний артикул'), ('status', 'Статус связи')]
BOM_FIELDS = [('bundle_id', 'ID комплекта'), ('component_id', 'ID компонента'),
              ('component_code', 'Артикул компонента'), ('component_name', 'Название компонента'),
              ('component_version', 'Версия компонента'), ('quantity', 'Количество')]
FOOD_FIELDS = [('sku_id', 'ID товара'), ('version', 'Версия спецификации'), ('ingredients', 'Состав'),
               ('allergens', 'Аллергены JSON'), ('energy_kcal', 'Энергия, ккал'), ('protein_g', 'Белки, г'),
               ('fat_g', 'Жиры, г'), ('carbs_g', 'Углеводы, г'), ('net_weight_g', 'Масса нетто, г'),
               ('shelf_life_days', 'Срок годности, дней'), ('storage', 'Хранение'),
               ('manufacturer_name', 'Изготовитель'), ('manufacturer_address', 'Адрес изготовителя'),
               ('source_note', 'Ручное основание'), ('facts_confirmed', 'Подтверждение пользователем')]


def _text(value):
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    value = '' if value is None else str(value)
    if len(value) > 4000 or any(not (char in '\t\n\r' or 0x20 <= ord(char) <= 0xD7FF
                                  or 0xE000 <= ord(char) <= 0xFFFD or 0x10000 <= ord(char) <= 0x10FFFF) for char in value):
        raise ValueError('Поле выгрузки превышает 4000 символов или содержит недопустимые символы')
    return value


def _column(index):
    value = ''
    while index:
        index, digit = divmod(index-1, 26)
        value = chr(65+digit)+value
    return value


def _worksheet(fields, records, budget):
    sheet = ET.Element('worksheet', xmlns=SML)
    data = ET.SubElement(sheet, 'sheetData')
    rows = [[label for _, label in fields], *[[record.get(key) for key, _ in fields] for record in records]]
    for index, values in enumerate(rows, 1):
        budget[0] += 48
        row = ET.SubElement(data, 'row', r=str(index))
        for column, value in enumerate(values, 1):
            cell = ET.SubElement(row, 'c', r=f'{_column(column)}{index}', t='inlineStr')
            text = ET.SubElement(ET.SubElement(cell, 'is'), 't', {'{http://www.w3.org/XML/1998/namespace}space': 'preserve'})
            text.text = _text(value)
            # Stop before constructing the remaining potentially huge sheets.
            # Reserve package/header overhead; escaped UTF-8 cell bytes count.
            budget[0] += len(ET.tostring(cell, encoding='utf-8'))
            if budget[0] + 16384 > MAX_BYTES:
                raise ValueError('Выгрузка превышает 5 МиБ; сократите выбор')
    return sheet


def workbook(products, links, components, food, metadata, *, include_cost=False):
    """Whitelisted dictionaries only; missing facts remain blank, never invented."""
    if type(include_cost) is not bool:
        raise ValueError('Разрешение финансовых полей должно быть явным')
    if not all(isinstance(rows, (list, tuple)) for rows in (products, links, components, food)):
        raise ValueError('Нужны ограниченные списки замороженных источников')
    if not 1 <= len(products) <= 500 or sum(map(len, (products, links, components, food))) > MAX_ROWS:
        raise ValueError('Выберите 1–500 товаров; общий предел источников — 5000 строк')
    if any(not isinstance(row, dict) for rows in (products, links, components, food) for row in rows):
        raise ValueError('Источники должны быть проекциями разрешённых полей')
    if any(not isinstance(row.get('id'), str) or not row['id'] or len(row['id']) > 100 for row in products):
        raise ValueError('Товар должен иметь ограниченный строковый ID')
    identities = {row['id'] for row in products}
    if None in identities or '' in identities or len(identities) != len(products):
        raise ValueError('Товары должны иметь уникальные ID')
    if any(row.get('sku_id') not in identities for row in [*links, *food]) or any(row.get('bundle_id') not in identities for row in components):
        raise ValueError('Связи, спецификации и комплекты относятся только к выбранным товарам')
    if len({row.get('sku_id') for row in food}) != len(food):
        raise ValueError('Повтор пищевой спецификации товара')
    if not isinstance(metadata, dict):
        raise ValueError('Нужно основание замороженного снимка')
    meta_fields = [('key', 'Параметр'), ('value', 'Значение')]
    meta = [{'key': key, 'value': metadata.get(key)} for key in ('format_version', 'as_of', 'source_hash', 'selection_count')]
    meta.extend([{'key': 'basis', 'value': 'Ручные зарегистрированные сведения; внешние системы и физический запас не сверены'},
                 {'key': 'scope', 'value': 'Прямые компоненты выбранных комплектов; рекурсивный BOM не развёрнут'},
                 {'key': 'food_basis', 'value': 'Пищевые факты введены пользователем; выгрузка не подтверждает соответствие нормативам'}])
    sheets = [('Товары', FIELDS+([('cost', 'Себестоимость')] if include_cost else []), products),
              ('Связи', LINK_FIELDS, links), ('Комплекты', BOM_FIELDS, components),
              ('Пищевые сведения', FOOD_FIELDS, food), ('Основание', meta_fields, meta)]
    types = ET.Element('Types', xmlns='http://schemas.openxmlformats.org/package/2006/content-types')
    ET.SubElement(types, 'Default', Extension='rels', ContentType='application/vnd.openxmlformats-package.relationships+xml')
    ET.SubElement(types, 'Default', Extension='xml', ContentType='application/xml')
    ET.SubElement(types, 'Override', PartName='/xl/workbook.xml', ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml')
    root = ET.Element('Relationships', xmlns=REL)
    ET.SubElement(root, 'Relationship', Id='rId1', Type=DOCREL+'/officeDocument', Target='xl/workbook.xml')
    book = ET.Element('workbook', {'xmlns': SML, 'xmlns:r': DOCREL})
    nodes = ET.SubElement(book, 'sheets')
    relations = ET.Element('Relationships', xmlns=REL)
    parts = {'[Content_Types].xml': types, '_rels/.rels': root, 'xl/workbook.xml': book, 'xl/_rels/workbook.xml.rels': relations}
    budget = [0]
    for index, (name, fields, records) in enumerate(sheets, 1):
        ET.SubElement(nodes, 'sheet', {'name': name, 'sheetId': str(index), 'r:id': f'rId{index}'})
        ET.SubElement(relations, 'Relationship', Id=f'rId{index}', Type=DOCREL+'/worksheet', Target=f'worksheets/sheet{index}.xml')
        ET.SubElement(types, 'Override', PartName=f'/xl/worksheets/sheet{index}.xml', ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
        parts[f'xl/worksheets/sheet{index}.xml'] = _worksheet(fields, records, budget)
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        for name, node in parts.items():
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_STORED
            archive.writestr(entry, ET.tostring(node, encoding='utf-8', xml_declaration=True))
    if stream.tell() > MAX_BYTES:
        raise ValueError('Выгрузка превышает 5 МиБ; сократите выбор')
    return stream.getvalue()
