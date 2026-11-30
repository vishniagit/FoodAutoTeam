"""Own warehouse stock from the 1C report «Ведомость по товарам на складах»."""
import base64
import io
from datetime import date
from decimal import Decimal
from zipfile import ZipFile
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.domains import warehouse_stock
from apps.api.models import Audit, Base, SKU
from apps.api.security import actor
from apps.api.services import onec_stock
from apps.api.warehouse_stock_models import IntegrationKey, WarehouseStockSnapshot
from apps.api.workspace_models import ImportBatch, ProductLink

REPORT = '''Ведомость по товарам на складах
Период: 16 октября 2026 г.
Склад
Номенклатура.Артикул     Конечный остаток
Номенклатура

ОТВЕТСТВЕННОЕ ХРАНЕНИЕ    11 460,000
1201003133    11 459,000
Лимонад функциональный газированный ежевика 0,33мл    11 459,000
1201012124    1,000
Зефир в шоколаде Фисташка низкоуглеводный 40г    1,000

Слим Тим Новый    145,000
1201001101    95,000
Печенье Slim Team  Кокосовое 85г.    95,000
1201003133    50,000
Лимонад функциональный газированный ежевика 0,33мл    50,000
'''


def b64(data): return base64.b64encode(data if isinstance(data, bytes) else data.encode()).decode()


def xlsx(rows):
    strings, sheet = [], []
    for number, cells in enumerate(rows, 1):
        xml = []
        for column, value in enumerate(cells):
            ref = f'{chr(65+column)}{number}'
            if isinstance(value, (int, float)): xml.append(f'<c r="{ref}"><v>{value}</v></c>')
            elif value: strings.append(value); xml.append(f'<c r="{ref}" t="s"><v>{len(strings)-1}</v></c>')
        sheet.append(f'<row r="{number}">{"".join(xml)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    buffer = io.BytesIO()
    with ZipFile(buffer, 'w') as z:
        z.writestr('xl/workbook.xml', f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="TDSheet" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', f'<worksheet {ns}><sheetData>{"".join(sheet)}</sheetData><mergeCells count="1"><mergeCell ref="A1:C1"/></mergeCells></worksheet>')
        z.writestr('xl/sharedStrings.xml', f'<sst {ns}>{"".join(f"<si><t>{s}</t></si>" for s in strings)}</sst>')
    return buffer.getvalue()


@pytest.fixture
def stock_api():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for identity, tenant, code, stock in [('lemonade', 'one', '1201003133', 0), ('cookie', 'one', '1201001101', 3), ('gone', 'one', '1201009999', 0),
                                              ('foreign', 'two', '1201003133', 7)]:
            db.add(SKU(id=identity, tenant_id=tenant, code=code, name='Товар '+identity, category='Еда', stock=stock, price=100, cost=50))
        db.commit()
    from apps.api.domains.platform_v3 import router as platform_router
    app = FastAPI()
    app.state.engine = engine
    app.include_router(warehouse_stock.router)
    app.include_router(platform_router)
    user = {'id': 'head', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}
    app.dependency_overrides[actor] = lambda: user
    with TestClient(app, raise_server_exceptions=False) as client: yield client, engine
    engine.dispose()


def stocks(engine, tenant='one'):
    with Session(engine) as db: return {s.code: s.stock for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}


def test_report_text_groups_warehouse_article_and_name():
    items, as_of, warnings = onec_stock.parse(onec_stock.text_rows(REPORT.encode()))
    assert as_of == date(2026, 10, 16) and warnings == []
    assert [(i['warehouse'], i['code'], i['quantity']) for i in items] == [
        ('ОТВЕТСТВЕННОЕ ХРАНЕНИЕ', '1201003133', Decimal('11459.000')), ('ОТВЕТСТВЕННОЕ ХРАНЕНИЕ', '1201012124', Decimal('1.000')),
        ('Слим Тим Новый', '1201001101', Decimal('95.000')), ('Слим Тим Новый', '1201003133', Decimal('50.000'))]
    assert items[2]['name'] == 'Печенье Slim Team  Кокосовое 85г.'


def test_warehouse_total_mismatch_is_a_warning():
    _, _, warnings = onec_stock.parse(onec_stock.text_rows(REPORT.replace('145,000', '146,000').encode()))
    assert warnings == ['Слим Тим Новый: сумма по товарам 145 не равна итогу склада 146']


def test_xlsx_with_numeric_articles_and_merged_title():
    data = xlsx([['Ведомость по товарам на складах'], ['Период: 01.10.2026 - 16.10.2026'], ['Склад', '', 'Конечный остаток'],
                 ['Слим Тим Новый', '', 9758], [1201003131, '', 9758], ['Зефир в шоколаде Лимонный пирог', '', 9758], ['Итого', '', 9758]])
    items, as_of, warnings = onec_stock.parse(onec_stock.file_rows(data, 'stock.xlsx'))
    assert as_of == date(2026, 10, 16) and warnings == []
    assert items == [{'warehouse': 'Слим Тим Новый', 'code': '1201003131', 'name': 'Зефир в шоколаде Лимонный пирог', 'quantity': Decimal('9758')}]


def test_preview_writes_nothing_and_load_sums_warehouses_by_article(stock_api):
    client, engine = stock_api
    body = {'filename': 'остатки.txt', 'content_base64': b64(REPORT)}
    preview = client.post('/v3/supply/warehouse/file', json=body)
    assert preview.status_code == 200, preview.text
    report = preview.json()
    assert report['matched'] == 2 and [u['code'] for u in report['unmatched']] == ['1201012124']
    assert {c['code']: c['after'] for c in report['changes']} == {'1201003133': 11509, '1201001101': 95}
    assert stocks(engine)['1201003133'] == 0
    with Session(engine) as db: assert db.scalar(select(func.count()).select_from(WarehouseStockSnapshot)) == 0
    loaded = client.post('/v3/supply/warehouse/file', json={**body, 'dry_run': False, 'preview_hash': report['preview_hash']})
    assert loaded.status_code == 200, loaded.text
    assert stocks(engine) == {'1201003133': 11509, '1201001101': 95, '1201009999': 0}
    assert stocks(engine, 'two') == {'1201003133': 7}
    with Session(engine) as db:
        view = onec_stock.overview(db, 'one')
    lemonade = next(p for p in view['products'] if p['code'] == '1201003133')
    assert lemonade['total'] == '11509' and lemonade['warehouses'] == {'ОТВЕТСТВЕННОЕ ХРАНЕНИЕ': '11459', 'Слим Тим Новый': '50'}
    assert next(p for p in view['products'] if p['code'] == '1201012124')['sku'] is None
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ImportBatch).where(ImportBatch.stream == 'onec:stock')) == 1
        assert db.scalar(select(Audit.action).where(Audit.action == 'warehouse.stock_loaded')) == 'warehouse.stock_loaded'
    refreshed = client.post('/v3/supply/warehouse/file', json=body).json()
    again = client.post('/v3/supply/warehouse/file', json={**body, 'dry_run': False,
                                                         'preview_hash': refreshed['preview_hash']})
    assert again.json()['unchanged'] is True
    with Session(engine) as db: assert db.scalar(select(func.count()).select_from(WarehouseStockSnapshot)) == 1


def test_article_missing_from_next_snapshot_has_no_stock_and_older_report_is_refused(stock_api):
    client, engine = stock_api
    rows = [{'warehouse': 'Слим Тим Новый', 'code': '1201003133', 'quantity': '5'}, {'warehouse': 'Слим Тим Новый', 'code': '1201001101', 'quantity': '2'}]
    key = client.post('/v3/settings/onec-stock/key').json()['key']
    headers = {'X-Integration-Key': key}
    path = '/integrations/onec/stock'
    assert client.post(path, headers=headers, json={'as_of': '2026-10-15', 'rows': rows}).status_code == 200
    result = client.post(path, headers=headers, json={'as_of': '2026-10-16', 'rows': rows[:1]})
    assert result.json()['zeroed'] == 1 and stocks(engine)['1201001101'] == 0
    older = client.post(path, headers=headers, json={'as_of': '2026-10-14', 'rows': rows})
    assert older.status_code == 409 and stocks(engine)['1201001101'] == 0


def test_confirmed_onec_link_matches_a_different_code(stock_api):
    client, engine = stock_api
    with Session(engine) as db:
        db.add(ProductLink(tenant_id='one', sku_id='gone', system='onec', account='1c', external_id='1201012124', status='confirmed')); db.commit()
    body = {'filename': 'остатки.txt', 'content_base64': b64(REPORT)}
    preview = client.post('/v3/supply/warehouse/file', json=body).json()
    result = client.post('/v3/supply/warehouse/file', json={**body, 'dry_run': False,
                                                          'preview_hash': preview['preview_hash']})
    assert result.status_code == 200, result.text
    assert stocks(engine)['1201009999'] == 1


def test_report_without_date_or_rows_is_rejected(stock_api):
    client, _ = stock_api
    assert client.post('/v3/supply/warehouse/file', json={'content_base64': b64(REPORT.replace('Период: 16 октября 2026 г.', ''))}).status_code == 422
    assert client.post('/v3/supply/warehouse/file', json={'content_base64': b64('Ведомость\nСклад\n')}).status_code == 422
    assert client.post('/v3/supply/warehouse/file', json={'content_base64': 'не base64'}).status_code == 422


def test_integration_key_is_issued_in_settings_and_loads_into_its_tenant(stock_api):
    client, engine = stock_api
    body = {'as_of': '2026-10-16', 'rows': [{'warehouse': 'Слим Тим Новый', 'code': '1201003133', 'name': 'Лимонад', 'quantity': 12}]}
    assert client.post('/integrations/onec/stock', json=body, headers={'X-Integration-Key': 'any'}).status_code == 404
    assert client.get('/v3/settings/onec-stock').json()['key'] is None
    first = client.post('/v3/settings/onec-stock/key').json()['key']
    second = client.post('/v3/settings/onec-stock/key').json()['key']
    assert client.post('/integrations/onec/stock', json=body, headers={'X-Integration-Key': first}).status_code == 401
    assert client.post('/integrations/onec/stock', json=body).status_code == 401
    result = client.post('/integrations/onec/stock', json=body, headers={'X-Integration-Key': second})
    assert result.status_code == 200, result.text
    assert stocks(engine)['1201003133'] == 12 and stocks(engine, 'two') == {'1201003133': 7}
    view = client.get('/v3/settings/onec-stock').json()
    assert view['key']['prefix'] == second[:10] and view['key']['last_used_at'] and view['last_load']['rows'] == 1
    with Session(engine) as db:
        assert db.scalar(select(WarehouseStockSnapshot.author)) == 'integration:onec'
        assert second not in str(db.scalars(select(IntegrationKey.key_hash)).all())
    assert client.delete('/v3/settings/onec-stock/key').status_code == 200
    assert client.post('/integrations/onec/stock', json=body, headers={'X-Integration-Key': second}).status_code == 401


def test_receipt_heartbeat_is_separate_from_preview_and_business_date(stock_api):
    from datetime import datetime,timezone,timedelta
    from apps.api.warehouse_stock_models import OnecStockSettings
    client,engine=stock_api
    key=client.post('/v3/settings/onec-stock/key').json()['key'];headers={'X-Integration-Key':key}
    body={'as_of':'2026-10-29','rows':[{'code':'1201003133','quantity':3}]}
    assert client.post('/integrations/onec/stock',json=body,headers=headers).status_code==200
    first=client.get('/v3/settings/onec-stock').json()['freshness']
    assert first['last_received_at'] and first['snapshot_as_of']=='2026-10-29'
    old=datetime(2026,10,29,8,tzinfo=timezone.utc)
    with Session(engine) as db:
        db.scalar(select(OnecStockSettings)).last_received_at=old;db.commit()
    assert client.post('/integrations/onec/stock',json={**body,'dry_run':True},headers=headers).status_code==200
    preview=client.get('/v3/settings/onec-stock').json()['freshness']
    assert preview['last_received_at'].startswith('2026-10-29T08:00')
    again=client.post('/integrations/onec/stock',json=body,headers=headers)
    assert again.status_code==200 and again.json()['unchanged']
    result=client.get('/v3/settings/onec-stock').json()['freshness']
    assert result['last_received_at']!=preview['last_received_at'] and result['snapshot_as_of']=='2026-10-29'
    assert result['status']=='overdue'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(WarehouseStockSnapshot))==1
        assert onec_stock.freshness(db,'one',old+timedelta(hours=15))['status']=='current'
        assert onec_stock.freshness(db,'one',old+timedelta(hours=23))['status']=='current'


def test_freshness_deadlines_cas_validation_and_task_recovery(stock_api):
    from datetime import timedelta
    from apps.api.models import Task,now
    client,engine=stock_api
    assert client.put('/v3/settings/onec-stock/freshness',json={'version':0,'warning_hours':24,'task_hours':24}).status_code==422
    response=client.put('/v3/settings/onec-stock/freshness',json={'version':0,'warning_hours':12,'task_hours':36})
    assert response.status_code==200,response.text
    assert client.put('/v3/settings/onec-stock/freshness',json={'version':0,'warning_hours':12,'task_hours':36}).status_code==409
    key=client.post('/v3/settings/onec-stock/key').json()['key'];headers={'X-Integration-Key':key}
    instant=now();old=instant.date()-timedelta(days=4)
    assert client.post('/integrations/onec/stock',json={'as_of':old.isoformat(),'rows':[{'code':'1201003133','quantity':3}]},headers=headers).status_code==200
    onec_stock.freshness_tick(engine,instant);onec_stock.freshness_tick(engine,instant)
    with Session(engine) as db:
        tasks=list(db.scalars(select(Task).where(Task.source=='onec_stock_stale')))
        assert len(tasks)==1 and tasks[0].status!='done' and tasks[0].tenant_id=='one'
    assert client.post('/integrations/onec/stock',json={'as_of':instant.date().isoformat(),'rows':[{'code':'1201003133','quantity':3}]},headers=headers).status_code==200
    onec_stock.freshness_tick(engine,instant)
    with Session(engine) as db:
        assert db.scalar(select(Task).where(Task.source=='onec_stock_stale')).status=='done'


def test_dry_run_alone_cannot_confirm_receipt(stock_api):
    client,_=stock_api;key=client.post('/v3/settings/onec-stock/key').json()['key']
    response=client.post('/integrations/onec/stock',json={'as_of':'2026-10-29','dry_run':True,'rows':[{'code':'1201003133','quantity':3}]},headers={'X-Integration-Key':key})
    assert response.status_code==200
    state=client.get('/v3/settings/onec-stock').json()['freshness']
    assert state['last_request_at'] and state['last_received_at'] is None and state['snapshot_as_of'] is None
