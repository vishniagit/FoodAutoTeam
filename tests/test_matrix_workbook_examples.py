"""Actual XLSX: text identifiers, commas, second sheet, header on row 2."""
import base64
from io import BytesIO
from zipfile import ZIP_DEFLATED,ZipFile
from test_sku_matrix import xlsx,row,matrix_api,request,MAPPING
from apps.api.services.sku_matrix import SML


def example():
    encoded=xlsx([row('0007','0123456789012')])
    with ZipFile(BytesIO(base64.b64decode(encoded))) as archive:
        parts={name:archive.read(name).decode() for name in archive.namelist()}
    sheet=parts['xl/worksheets/sheet1.xml']
    import re
    sheet=re.sub(r'r="([A-Z]*)(\d+)"',lambda m:f'r="{m[1]}{int(m[2])+1}"',sheet)
    sheet=sheet.replace('<sheetData>','<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Прайс поставщика</t></is></c></row>')
    parts['xl/worksheets/sheet1.xml']=sheet
    parts['xl/workbook.xml']=parts['xl/workbook.xml'].replace('<sheets>','<sheets><sheet name="Описание" sheetId="2" r:id="rId2"/>')
    parts['xl/_rels/workbook.xml.rels']=parts['xl/_rels/workbook.xml.rels'].replace('</Relationships>','<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/></Relationships>')
    parts['xl/worksheets/sheet2.xml']=f'<worksheet xmlns="{SML}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Выберите лист Матрица, заголовки в строке 2.</t></is></c></row></sheetData></worksheet>'
    out=BytesIO()
    with ZipFile(out,'w',ZIP_DEFLATED) as archive:
        for name,content in parts.items():archive.writestr(name,content)
    return out.getvalue()


def test_second_sheet_header_offset_text_zeroes_and_decimal_commas(matrix_api):
    client,_,_=matrix_api
    encoded=base64.b64encode(example()).decode()
    discovered=client.post('/sku-matrix/inspect',json={'xlsx_base64':encoded}).json()
    assert discovered['sheets']==['Описание','Матрица']
    inspected=client.post('/sku-matrix/inspect',json={'xlsx_base64':encoded,'sheet_name':'Матрица','header_row':2}).json()
    assert inspected['sample_rows'][0]['row']==3
    assert inspected['sample_rows'][0]['cells']['Артикул']=='0007'
    assert inspected['sample_rows'][0]['cells']['EAN']=='0123456789012'
    preview=client.post('/sku-matrix/preview',json=request(encoded,header_row=2,mapping=MAPPING)).json()
    assert preview['rows'][0]['facts']['price']=='123,50'
    assert preview['rows'][0]['facts']['code']=='0007'
    assert preview['rows'][0]['facts']['ean']=='0123456789012'
    assert not preview['rows'][0]['new_product_errors']
