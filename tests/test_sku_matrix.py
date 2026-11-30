import base64
import io
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.models import Base, SKU, Audit
from apps.api.workspace_models import IntegrationAccount, ProductLink, ImportBatch, OutboxEvent
from apps.api.domains import sku_matrix
from apps.api.security import actor
from apps.api.services.sku_matrix import SML, REL, DOCREL, workbook

HEADERS = ['Артикул', 'Название', 'Категория', 'Цена', 'Себестоимость', 'Остаток', 'EAN', 'WB ID']
MAPPING = dict(zip(['code', 'name', 'category', 'price', 'cost', 'stock', 'ean'], HEADERS))


def xlsx(rows, *, replacements=None, extra=None):
    def cell(value, column, row):
        coordinate = chr(65 + column) + str(row)
        if isinstance(value, tuple): return f'<c r="{coordinate}" t="n"><v>{escape(value[1])}</v></c>'
        return f'<c r="{coordinate}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
    sheet = f'<worksheet xmlns="{SML}"><sheetData>' + ''.join(f'<row r="{index}">' + ''.join(cell(value, column, index) for column, value in enumerate(row)) + '</row>' for index, row in enumerate([HEADERS, *rows], 1)) + '</sheetData></worksheet>'
    parts = {'[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        'xl/workbook.xml': f'<workbook xmlns="{SML}" xmlns:r="{DOCREL}"><sheets><sheet name="Матрица" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels': f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{DOCREL}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        'xl/worksheets/sheet1.xml': sheet}
    parts.update(replacements or {}); parts.update(extra or {})
    stream = io.BytesIO()
    with ZipFile(stream, 'w', ZIP_DEFLATED) as archive:
        for name, content in parts.items(): archive.writestr(name, content)
    return base64.b64encode(stream.getvalue()).decode()


def row(code='NEW-1', ean='', wb='10001'):
    return [code, 'Яблочный товар', 'Еда', '123,50', '60,00', ('number', '3'), ean, wb]


def request(encoded=None, **changes):
    return {'xlsx_base64': encoded or xlsx([row()]), 'sheet_name': 'Матрица', 'mapping': MAPPING,
        'links': [{'system': 'wb', 'account_id': 'wb-one', 'column': 'WB ID'}], **changes}


@pytest.fixture
def matrix_api():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SKU(id='existing', tenant_id='one', code='EX-1', name='Существующий товар', category='Еда', stock=10, price=500, cost=250, ean='4006381333931'))
        db.add(SKU(id='foreign', tenant_id='two', code='FOREIGN', name='Чужой товар', category='Еда', stock=0, price=999, cost=998))
        for identity, tenant, system in [('wb-one', 'one', 'wb'), ('onec-one', 'one', 'onec'), ('foreign-account', 'two', 'wb')]:
            db.add(IntegrationAccount(id=identity, tenant_id=tenant, system=system, name='Кабинет ' + identity, secret_ref='secret://private/token', scopes=['private']))
        db.commit()
    app = FastAPI(); app.state.engine = engine; app.include_router(sku_matrix.router)
    user = {'id': 'head', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: user
    with TestClient(app, raise_server_exceptions=False) as client: yield client, engine, user
    engine.dispose()


def apply_body(payload, report, **changes):
    return {**payload, 'source_sha256': report['source_sha256'], 'catalog_hash': report['catalog_hash'],
        'selections': [{'row': 2, 'mode': 'create', 'reason': 'Ручная проверка файла'}], 'idempotency_key': 'apply-key', **changes}


def test_shared_strings_nonpositional_headers_and_formula_free_values():
    encoded = xlsx([row()]); shared = f'<sst xmlns="{SML}"><si><t>NEW-SHARED</t></si></sst>'
    with ZipFile(io.BytesIO(base64.b64decode(encoded))) as archive:
        sheet = archive.read('xl/worksheets/sheet1.xml').decode().replace('<c r="A2" t="inlineStr"><is><t>NEW-1</t></is></c>', '<c r="A2" t="s"><v>0</v></c>')
        relations = archive.read('xl/_rels/workbook.xml.rels').decode().replace('</Relationships>', f'<Relationship Id="strings" Type="{DOCREL}/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
    parsed = workbook(xlsx([row()], replacements={'xl/worksheets/sheet1.xml': sheet, 'xl/_rels/workbook.xml.rels': relations}, extra={'xl/sharedStrings.xml': shared}), 'Матрица', 1)
    assert parsed['records'][0][1][1] == 'NEW-SHARED'


def test_limits_duplicate_cells_rows_and_headers_reject_before_mapping():
    encoded = xlsx([row()])
    with ZipFile(io.BytesIO(base64.b64decode(encoded))) as archive:
        sheet = archive.read('xl/worksheets/sheet1.xml').decode()
    for malformed in [sheet.replace('<row r="2">', '<row r="2"><c r="A2" t="inlineStr"><is><t>duplicate</t></is></c>'),
                      sheet.replace('r="2"', 'r="1"'), sheet.replace('Название', 'Артикул')]:
        with pytest.raises(ValueError): workbook(xlsx([row()], replacements={'xl/worksheets/sheet1.xml': malformed}), 'Матрица', 1)
    with pytest.raises(ValueError, match='500'):
        workbook(xlsx([row('ROW-' + str(number), wb=str(number)) for number in range(501)]), 'Матрица', 1)
