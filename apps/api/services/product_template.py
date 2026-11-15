"""Dependency-free XLSX template compatible with Excel and the import parser."""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape

COLUMNS = [('code','Артикул','EXAMPLE-001'),('name','Название','Пример яблочного продукта'),('category','Категория','Продукты'),('brand','Бренд',''),('ean','Штрихкод',''),('price','Цена','150'),('cost','Себестоимость','60'),('stock','Остаток','0'),('ingredients','Состав','Яблоки'),('allergens','Аллергены','нет'),('energy_kcal','Энергия, ккал на 100 г','80'),('protein_g','Белки, г на 100 г','0'),('fat_g','Жиры, г на 100 г','0'),('carbs_g','Углеводы, г на 100 г','20'),('net_weight_g','Вес нетто, г','100'),('shelf_life_days','Срок годности, дней','180'),('storage','Условия хранения','В сухом прохладном месте'),('manufacturer_name','Производитель','Пример производителя'),('manufacturer_address','Адрес производителя','Пример адреса'),('source_note','Источник пищевых данных','Пример: упаковка производителя'),('dispatch_lead_days','Подготовка к отправке, дней',''),('sale_pack_units','Штук в комплекте',''),('pallet_capacity_units','Штук на паллете',''),('fragile_handling','Хрупкий товар',''),('handling_note','Обращение с товаром',''),('visual_brief','Для дизайнера',''),('positioning_note','Позиционирование',''),('package_length_mm','Длина упаковки, мм',''),('package_width_mm','Ширина упаковки, мм',''),('package_height_mm','Высота упаковки, мм',''),('package_weight_g','Масса брутто, г',''),('document_kind','Тип документа',''),('document_number','Номер документа',''),('document_from','Документ действует с',''),('document_until','Документ действует до',''),('document_url','Ссылка на документ','')]


def workbook_bytes():
    ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    def column(index):
        out=''
        while index:
            index,rest=divmod(index-1,26);out=chr(65+rest)+out
        return out
    rows=[]
    for number, values in enumerate([[c[1] for c in COLUMNS],[c[2] for c in COLUMNS]],1):
        rows.append(f'<row r="{number}">'+''.join(f'<c r="{column(i)}{number}" t="inlineStr"><is><t>{escape(v)}</t></is></c>' for i,v in enumerate(values,1))+'</row>')
    parts={'[Content_Types].xml':'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
    '_rels/.rels':f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
    'xl/workbook.xml':f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets><sheet name="Товары" sheetId="1" r:id="rId1"/></sheets></workbook>',
    'xl/_rels/workbook.xml.rels':f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
    'xl/worksheets/sheet1.xml':f'<worksheet xmlns="{ns}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><sheetData>'+''.join(rows)+'</sheetData></worksheet>'}
    stream=BytesIO()
    with ZipFile(stream,'w',ZIP_DEFLATED) as archive:
        for name,data in parts.items():archive.writestr(name,data)
    return stream.getvalue()
