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


def preview(client, payload):
    result = client.post('/sku-matrix/preview', json=payload)
    assert result.status_code == 200, result.text
    return result.json()


def apply_body(payload, report, **changes):
    return {**payload, 'source_sha256': report['source_sha256'], 'catalog_hash': report['catalog_hash'],
        'selections': [{'row': 2, 'mode': 'create', 'reason': 'Ручная проверка файла'}], 'idempotency_key': 'apply-key', **changes}


def test_real_ooxml_inspect_sheet_headers_preview_does_not_write(matrix_api):
    client, engine, _ = matrix_api; payload = request()
    discovery = client.post('/sku-matrix/inspect', json={'xlsx_base64': payload['xlsx_base64']})
    assert discovery.json()['sheets'] == ['Матрица'] and discovery.json()['headers'] == []
    inspected = client.post('/sku-matrix/inspect', json={'xlsx_base64': payload['xlsx_base64'], 'sheet_name': 'Матрица'})
    assert inspected.headers['cache-control'] == 'no-store' and inspected.json()['headers'] == HEADERS
    assert inspected.json()['sample_rows'][0]['cells']['Цена'] == '123,50'
    report = preview(client, payload)
    assert report['dry_run'] and not report['automatic_confirmation']
    assert report['rows'][0]['new_product_errors'] == [] and report['rows'][0]['requires_manual_selection']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(SKU)) == 2
        assert db.scalar(select(func.count()).select_from(ProductLink)) == 0
        assert db.scalar(select(func.count()).select_from(ImportBatch)) == 0
        assert db.scalar(select(func.count()).select_from(Audit)) == 0


def test_create_suggested_links_exact_money_idempotency_no_raw_file_persisted(matrix_api):
    client, engine, _ = matrix_api; payload = request(); report = preview(client, payload); body = apply_body(payload, report)
    result = client.post('/sku-matrix/apply', json=body)
    assert result.status_code == 200 and result.json()['created'] == 1 and result.json()['suggested'] == 1
    assert client.post('/sku-matrix/apply', json=body).json()['unchanged']
    assert client.post('/sku-matrix/apply', json={**body, 'selections': [{'row': 2, 'mode': 'skip', 'reason': 'Другой выбор'}]}).status_code == 409
    with Session(engine) as db:
        sku = db.scalar(select(SKU).where(SKU.code == 'NEW-1'))
        assert str(sku.price) == '123.50' and str(sku.cost) == '60.00' and sku.stock == 3
        link = db.scalar(select(ProductLink)); assert link.status == 'suggested' and link.confirmed_by is None and link.account == 'wb-one'
        batch = db.scalar(select(ImportBatch)); assert batch.stream == 'catalog:xlsx-staging' and 'xlsx_base64' not in batch.payload
        assert not any(event.event_type == 'sku.linked' for event in db.scalars(select(OutboxEvent)))


def test_manual_exact_candidate_existing_sku_never_overwritten(matrix_api):
    client, engine, _ = matrix_api; payload = request(xlsx([row('EX-1', '4006381333931')]))
    report = preview(client, payload); candidate = report['rows'][0]['candidates'][0]
    assert set(candidate['reasons']) == {'exact_ean', 'exact_internal_code'} and 'cost' not in candidate and 'price' not in candidate
    selection = {'row': 2, 'mode': 'existing', 'sku_id': 'existing', 'sku_version': 1, 'reason': 'Проверены два идентификатора'}
    result = client.post('/sku-matrix/apply', json=apply_body(payload, report, selections=[selection]))
    assert result.status_code == 200 and result.json()['existing'] == 1
    with Session(engine) as db:
        sku = db.get(SKU, 'existing'); assert sku.name == 'Существующий товар' and sku.stock == 10 and str(sku.price) == '500.00' and sku.version == 1


def test_name_hint_is_manual_evidence_without_links_or_invented_price_cost(matrix_api):
    client, engine, _ = matrix_api; values = row(); values[1] = 'Существующий товар'
    payload = request(xlsx([values]), mapping={'name': 'Название'}, links=[])
    report = preview(client, payload); candidate = report['rows'][0]['candidates'][0]
    assert candidate['reasons'] == ['normalized_name_hint_manual_only']
    assert report['rows'][0]['new_product_errors'] and 'confidence' not in candidate
    selection = {'row': 2, 'mode': 'existing', 'sku_id': 'existing', 'sku_version': 1, 'reason': 'Ручная сверка названия и образца'}
    result = client.post('/sku-matrix/apply', json=apply_body(payload, report, selections=[selection]))
    assert result.status_code == 200 and result.json()['existing'] == 1 and result.json()['suggested'] == 0
    with Session(engine) as db:
        batch = db.scalar(select(ImportBatch)); assert batch.payload['selections'][0]['reason'] == selection['reason']
        assert str(db.get(SKU, 'existing').cost) == '250.00'


def test_source_catalog_and_target_version_changes_require_new_preview(matrix_api):
    client, engine, _ = matrix_api; payload = request(); report = preview(client, payload)
    assert client.post('/sku-matrix/apply', json=apply_body(payload, report, source_sha256='0' * 64)).status_code == 409
    assert client.post('/sku-matrix/apply', json=apply_body(payload, report, mapping={**MAPPING, 'price': 'Себестоимость', 'cost': 'Цена'})).status_code == 409
    with Session(engine) as db:
        sku = db.get(SKU, 'existing'); sku.version += 1; db.commit()
    assert client.post('/sku-matrix/apply', json=apply_body(payload, report)).status_code == 409
    report = preview(client, payload)
    assert client.post('/sku-matrix/apply', json=apply_body(payload, report, selections=[{'row': 2, 'mode': 'existing', 'sku_id': 'existing', 'sku_version': 1, 'reason': 'Устаревший выбор'}])).status_code == 409


def test_tenant_account_subject_access_and_no_secret_return(matrix_api):
    client, _, user = matrix_api
    accounts = client.get('/sku-matrix/accounts'); assert 'private' not in accounts.text and 'foreign' not in accounts.text
    assert client.post('/sku-matrix/preview', json=request(links=[{'system': 'wb', 'account_id': 'foreign-account', 'column': 'WB ID'}])).status_code == 404
    assert client.post('/sku-matrix/preview', json=request(links=[{'system': 'wb', 'account_id': 'onec-one', 'column': 'WB ID'}])).status_code == 422
    payload = request(xlsx([row('FOREIGN')])); report = preview(client, payload); assert report['rows'][0]['candidates'] == []
    selection = {'row': 2, 'mode': 'existing', 'sku_id': 'foreign', 'sku_version': 1, 'reason': 'Чужая карточка'}
    assert client.post('/sku-matrix/apply', json=apply_body(payload, report, selections=[selection])).status_code == 404
    user['roles'] = ['viewer']
    assert client.post('/sku-matrix/inspect', json={'xlsx_base64': payload['xlsx_base64']}).status_code == 403
    assert client.post('/sku-matrix/preview', json=payload).status_code == 403
    assert client.post('/sku-matrix/apply', json=apply_body(payload, report)).status_code == 403


def test_link_conflict_rejects_whole_plan_without_partial_new_sku(matrix_api):
    client, engine, _ = matrix_api
    with Session(engine) as db:
        db.add(ProductLink(tenant_id='one', sku_id='existing', system='wb', account='wb-one', external_id='10001')); db.commit()
    payload = request(); report = preview(client, payload)
    assert report['rows'][0]['links'][0]['existing_sku_id'] == 'existing'
    assert client.post('/sku-matrix/apply', json=apply_body(payload, report)).status_code == 409
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(SKU)) == 2 and db.scalar(select(func.count()).select_from(ImportBatch)) == 0


def test_numeric_ean_scientific_external_ids_and_missing_financial_facts_not_invented(matrix_api):
    client, _, _ = matrix_api; values = row('NEW-1'); values[6] = ('number', '4.006381333931E+12'); values[7] = ('number', '1E+5')
    payload = request(xlsx([values]), mapping={'code': 'Артикул', 'name': 'Название', 'ean': 'EAN'})
    report = preview(client, payload)
    assert any(defect['code'] == 'numeric_identifier' for defect in report['rows'][0]['defects'])
    assert report['rows'][0]['new_product_errors']
    assert client.post('/sku-matrix/apply', json=apply_body(payload, report)).status_code == 422


@pytest.mark.parametrize('mode', ['formula', 'doctype', 'external', 'macro', 'traversal', 'ratio'])
def test_unsafe_ooxml_rejected_without_execution_or_persistence(matrix_api, mode):
    client, engine, _ = matrix_api; normal = xlsx([row()]); binary = io.BytesIO(base64.b64decode(normal))
    with ZipFile(binary) as archive: sheet = archive.read('xl/worksheets/sheet1.xml').decode()
    replacements = {}; extra = {}
    if mode == 'formula': replacements['xl/worksheets/sheet1.xml'] = sheet.replace('<c r="D2"', '<c r="D2"').replace('<row r="2">', '<row r="2"><c r="I2"><f>WEBSERVICE("https://private")</f><v>999</v></c>')
    elif mode == 'doctype': replacements['xl/worksheets/sheet1.xml'] = '<!DOCTYPE x [<!ENTITY xx SYSTEM "file:///secret">]>' + sheet
    elif mode == 'external': replacements['xl/_rels/workbook.xml.rels'] = f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{DOCREL}/worksheet" Target="https://private" TargetMode="External"/></Relationships>'
    elif mode == 'macro': extra['xl/vbaProject.bin'] = 'not-executed'
    elif mode == 'traversal': extra['../secret.xml'] = '<not-extracted/>'
    else: extra['bomb.bin'] = 'a' * 1000000
    assert client.post('/sku-matrix/preview', json=request(xlsx([row()], replacements=replacements, extra=extra))).status_code == 422
    with Session(engine) as db: assert db.scalar(select(func.count()).select_from(ImportBatch)) == 0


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


def test_audit_failure_rolls_back_entire_new_sku_link_outbox_and_batch(matrix_api, monkeypatch):
    client, engine, _ = matrix_api; payload = request(); report = preview(client, payload)
    def fail(*_args): raise RuntimeError('Synthetic audit failure')
    monkeypatch.setattr(sku_matrix, 'log', fail)
    assert client.post('/sku-matrix/apply', json=apply_body(payload, report)).status_code == 500
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(SKU)) == 2
        for model in (ProductLink, ImportBatch, OutboxEvent, Audit): assert db.scalar(select(func.count()).select_from(model)) == 0
