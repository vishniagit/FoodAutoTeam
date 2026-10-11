"""Bounded core-catalog OOXML export; all cell values are literal text.

Structure: https://learn.microsoft.com/en-us/office/open-xml/spreadsheet/structure-of-a-spreadsheetml-document
Cells: https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.cell
No formulas, macros, external relationships or generated marketplace links.
"""
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from .sku_matrix import DOCREL, REL, SML

FIELDS = [('id', 'ID платформы'), ('code', 'Артикул'), ('name', 'Название'),
          ('category', 'Категория'), ('brand', 'Бренд'), ('ean', 'EAN'),
          ('stock', 'Остаток'), ('status', 'Статус'), ('version', 'Версия'), ('price', 'Цена')]
MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def text(value):
    value = '' if value is None else str(value)
    if len(value) > 1000 or any(not (c in '\t\n\r' or 0x20 <= ord(c) <= 0xD7FF or 0xE000 <= ord(c) <= 0xFFFD or 0x10000 <= ord(c) <= 0x10FFFF) for c in value):
        raise ValueError('В данных товара есть недопустимые символы или слишком длинное поле')
    return value


def workbook(products, *, include_cost=False):
    if not 1 <= len(products) <= 500:
        raise ValueError('Для выгрузки выберите от 1 до 500 товаров')
    fields = FIELDS + ([('cost', 'Себестоимость')] if include_cost else [])
    worksheet = ET.Element('worksheet', xmlns=SML)
    data = ET.SubElement(worksheet, 'sheetData')
    rows = [[label for _, label in fields], *[[getattr(sku, key) for key, _ in fields] for sku in products]]
    for index, values in enumerate(rows, 1):
        row = ET.SubElement(data, 'row', r=str(index))
        for column, value in enumerate(values):
            cell = ET.SubElement(row, 'c', r=f'{chr(65+column)}{index}', t='inlineStr')
            node = ET.SubElement(ET.SubElement(cell, 'is'), 't', {'{http://www.w3.org/XML/1998/namespace}space': 'preserve'})
            node.text = text(value)
    types = ET.Element('Types', xmlns='http://schemas.openxmlformats.org/package/2006/content-types')
    ET.SubElement(types, 'Default', Extension='rels', ContentType='application/vnd.openxmlformats-package.relationships+xml')
    ET.SubElement(types, 'Default', Extension='xml', ContentType='application/xml')
    ET.SubElement(types, 'Override', PartName='/xl/workbook.xml', ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml')
    ET.SubElement(types, 'Override', PartName='/xl/worksheets/sheet1.xml', ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
    root_rel = ET.Element('Relationships', xmlns=REL)
    ET.SubElement(root_rel, 'Relationship', Id='rId1', Type=DOCREL+'/officeDocument', Target='xl/workbook.xml')
    book = ET.Element('workbook', {'xmlns': SML, 'xmlns:r': DOCREL})
    ET.SubElement(ET.SubElement(book, 'sheets'), 'sheet', {'name': 'Каталог', 'sheetId': '1', 'r:id': 'rId1'})
    rel = ET.Element('Relationships', xmlns=REL)
    ET.SubElement(rel, 'Relationship', Id='rId1', Type=DOCREL+'/worksheet', Target='worksheets/sheet1.xml')
    parts = {'[Content_Types].xml': types, '_rels/.rels': root_rel, 'xl/workbook.xml': book,
             'xl/_rels/workbook.xml.rels': rel, 'xl/worksheets/sheet1.xml': worksheet}
    stream = BytesIO()
    # Stored ZIP keeps even repetitive legitimate catalogs within the importer's ratio guard.
    with ZipFile(stream, 'w') as archive:
        for name, node in parts.items():
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0)); entry.compress_type = ZIP_STORED
            archive.writestr(entry, ET.tostring(node, encoding='utf-8', xml_declaration=True))
    if stream.tell() > 5*1024*1024:
        raise ValueError('Выгрузка превышает 5 МиБ; сократите выбор товаров')
    return stream.getvalue()
