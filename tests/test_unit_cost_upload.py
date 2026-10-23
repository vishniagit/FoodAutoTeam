"""Unit economics upload: one reviewed file publishes dated confirmed COGS."""
from datetime import date
from io import BytesIO
from zipfile import ZipFile
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from test_calculation_center import ROOT, sku
from apps.api.main import app
from apps.api.models import SKU
from apps.api.calculation_models import ProductCostVersion
from apps.api.services.product_cost_history import DatedCosts
from apps.api.services.calculation_import import NS, read_file

CSV = ('Код SKU;Наименование;Себестоимость\n'
       'CALC-1;Апельсин 6 шт.;281,5\n'
       'CALC-2;Кокос 6 шт.;381\n'
       'CALC-2;Кокос 6 шт. (вторая карточка);390\n'
       'UNKNOWN-9;Другой товар;100\n'
       'CALC-3;Без цены;\n')


def second(code='CALC-2', name='Кокос 6 шт.'):
    with Session(app.state.engine) as db:
        product = SKU(tenant_id='demo', code=code, name=name, category='Батончики', cost=Decimal(0), price=Decimal(0),
                      stock=0, channels=[], status='active')
        db.add(product); db.commit()
        return product.id


def read(client, text=CSV):
    response = client.post(ROOT + '/unit-costs/read-file', params={'filename': 'unit.csv'}, content=text.encode())
    assert response.status_code == 200, response.text
    return response.json()['sheets'][0]


def preview(client, sheet, effective_on='2026-01-01'):
    response = client.post(ROOT + '/unit-costs/preview', json={'sheet': sheet['name'], 'rows': sheet['rows'], 'effective_on': effective_on})
    assert response.status_code == 200, response.text
    return response.json()


def apply(client, sheet, report, codes, **changes):
    return client.post(ROOT + '/unit-costs', json={'sheet': sheet['name'], 'rows': sheet['rows'], 'effective_on': report['effective_on'],
        'name': 'Юнит-экономика', 'source_ref': 'Файл команды, октябрь', 'fingerprint': report['fingerprint'],
        'request_key': str(uuid4()), 'codes': codes, **changes})


def test_file_is_read_by_headers_and_every_row_explains_its_state(client):
    sku(client); second(); second('CALC-3', 'Без цены')
    sheet = read(client)
    assert sheet['columns'] == {'code': 'A', 'name': 'B', 'cost': 'C'} and len(sheet['rows']) == 5
    states = {(item['code'], item['line']): item['state'] for item in preview(client, sheet)['items']}
    assert states == {('CALC-1', 2): 'new', ('CALC-2', 3): 'conflict', ('CALC-2', 4): 'conflict',
                      ('UNKNOWN-9', 5): 'unmatched', ('CALC-3', 6): 'invalid'}
    bad = client.post(ROOT + '/unit-costs/read-file', params={'filename': 'x.csv'}, content='Товар;Цена\nА;1\n'.encode())
    assert bad.status_code == 422 and 'Себестоимость' in bad.json()['detail']


def test_applied_costs_reach_past_profit_and_replay_is_idempotent(client):
    first = sku(client)
    sheet = read(client, 'Код SKU;Себестоимость\nCALC-1;281,5\n')
    report = preview(client, sheet)
    request = {'request_key': str(uuid4())}
    saved = apply(client, sheet, report, ['CALC-1'], **request)
    assert saved.status_code == 201, saved.text
    assert saved.json()['applied'] == 1 and saved.json()['effective_on'] == '2026-01-01'
    assert apply(client, sheet, report, ['CALC-1'], **request).json()['unchanged']
    with Session(app.state.engine) as db:
        product = db.get(SKU, first)
        assert product.cost == Decimal('281.50')
        version = db.scalar(select(ProductCostVersion).where(ProductCostVersion.sku_id == first))
        assert version.state == 'confirmed' and version.effective_on == date(2026, 1, 1)
        dated = DatedCosts(db, 'demo', [first])
        assert dated.value(product, date(2026, 2, 1)) == Decimal('281.5')
        assert dated.value(product, date(2025, 12, 31)) is None
    # The quick editor says an edit there starts today, not for past sales.
    listed = next(i for i in client.get('/v2/products/costs').json()['items'] if i['id'] == first)
    assert listed['dated'] and listed['cost_since'] == '2026-01-01'
    # The same file again is a no-op; a corrected file is a new version.
    assert preview(client, sheet)['items'][0]['state'] == 'same'
    corrected = read(client, 'Код SKU;Себестоимость\nCALC-1;300\n')
    report = preview(client, corrected)
    assert report['items'][0]['state'] == 'changed'
    assert report['items'][0]['current'] == '281.500000' and report['items'][0]['expected_version'] == 1
    assert apply(client, corrected, report, ['CALC-1']).status_code == 201
    with Session(app.state.engine) as db: assert db.get(SKU, first).cost == Decimal('300.00')


def test_stale_preview_unselectable_rows_future_date_and_later_versions(client):
    sku(client); second()
    sheet = read(client, 'Код SKU;Себестоимость\nCALC-1;281\nCALC-2;381\nUNKNOWN-9;10\n')
    report = preview(client, sheet)
    assert apply(client, sheet, report, ['UNKNOWN-9']).status_code == 422
    assert apply(client, sheet, {**report, 'fingerprint': 'f' * 64}, ['CALC-1']).status_code == 409
    future = client.post(ROOT + '/unit-costs/preview', json={'sheet': sheet['name'], 'rows': sheet['rows'], 'effective_on': '2999-01-01'})
    assert future.status_code == 422
    assert apply(client, sheet, report, ['CALC-1', 'CALC-2']).status_code == 201
    # An earlier date keeps the newer version in force after its own date.
    earlier = preview(client, read(client, 'Код SKU;Себестоимость\nCALC-1;250\n'), '2025-06-01')['items'][0]
    assert earlier['state'] == 'new' and earlier['later'] == [{'effective_on': '2026-01-01', 'cost': '281.000000'}]


def test_history_mode_and_role_boundaries(client):
    sku(client)
    sheet = read(client, 'Код SKU;Себестоимость\nCALC-1;281\n')
    history = client.post(ROOT + '/unit-costs/preview', json={'sheet': sheet['name'], 'rows': sheet['rows']}).json()
    assert history['effective_on'] == history['history_start']
    report = preview(client, sheet)
    login(client, 'analyst')
    assert client.post(ROOT + '/unit-costs/read-file', params={'filename': 'unit.csv'}, content=CSV.encode()).status_code == 403
    assert apply(client, sheet, report, ['CALC-1']).status_code == 403
    app.dependency_overrides.clear(); login(client)
    with Session(app.state.engine) as db: assert not list(db.scalars(select(ProductCostVersion)))


def test_empty_inline_text_cells_from_spreadsheet_writers_are_blank():
    sml, rel = NS.strip('{}'), 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    out = BytesIO()
    with ZipFile(out, 'w') as z:
        z.writestr('xl/workbook.xml', f'<workbook xmlns="{sml}" xmlns:r="{rel}"><sheets><sheet name="Себестоимость" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="{sml}"><sheetData>'
            '<row r="1"><c r="A1" t="inlineStr"><is><t>Код SKU</t></is></c><c r="B1" t="inlineStr"><is><t>Себестоимость</t></is></c><c r="C1" t="inlineStr"><is><t>Подсказка</t></is></c></row>'
            '<row r="2"><c r="A2" t="inlineStr"><is><t>CALC-1</t></is></c><c r="B2"><v>281.5</v></c><c r="C2" t="inlineStr"/></row>'
            '</sheetData></worksheet>')
    sheet = read_file(out.getvalue(), 'unit.xlsx')['sheets'][0]
    assert [c['cell'] for c in sheet['rows'][1]['cells']] == ['A2', 'B2']
