"""Quick input uses only the isolated database and local file parser."""
from base64 import b64decode, b64encode
from datetime import date
from io import BytesIO

from openpyxl import load_workbook
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.discovery_models import ManufacturerProfile
from apps.api.domains.platform_v3 import imports
from apps.api.models import Audit, SKU
from apps.api.services import procurement_conditions
from apps.api.supplier_sku_models import SKUProcurementParameter as Parameter, SKUProcurementParameterHistory as History
from apps.api.workspace_models import Supplier
from test_platform_procurement_ops import ROOT, client  # noqa: F401

BULK = ROOT + '/parameters/bulk'
IMPORT = '/v3/imports'


def payload(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def api(client):
    client.app.include_router(imports.router, prefix='/v3')
    return client


def seed(api):
    with Session(api.app.state.engine) as db:
        for identity, code, ean, cost, status, tenant, component in [
            ('a', 'FIRST', '0123456789012', 0, 'active', 'p20', False),
            ('b', 'SECOND', '0234567890123', 10, 'active', 'p20', False),
            ('c', 'THIRD', None, 0, 'active', 'p20', False),
            ('archive', 'ARCHIVED', None, 0, 'archived', 'p20', False),
            ('component', 'PART', None, 7, 'active', 'p20', True),
            ('outside', 'OUTSIDE', None, 0, 'active', 'other', False),
        ]:
            db.add(SKU(id=identity, tenant_id=tenant, code=code, name='Товар ' + code,
                       ean=ean, category='Продукты', price=100, cost=cost, stock=10, status=status, is_component=component))
        for identity, name, status in [('s1', 'Поставщик А', 'active'), ('s2', 'Поставщик Б', 'blocked')]:
            db.add(Supplier(id=identity, name=name, tenant_id='p20', country='Россия', language='Русский',
                            status=status, lead_days=17, moq=50, pack_size=5))
        db.add(ManufacturerProfile(tenant_id='p20', supplier_id='s1', details={'legal_id': '0123456789'}))
        db.add(Parameter(sku_id='b', tenant_id='p20', supplier_id='s1', production_days=4, delivery_days=3,
                         moq=30, pack_units=3, source_ref='Договор', effective_on=date(2025, 1, 1)))
        db.add(Parameter(sku_id='c', tenant_id='p20', supplier_id='s1', moq=24, unit_price=12,
                         source_ref='Договор', effective_on=date(2025, 1, 1)))
        db.commit()


def selection(items=(('a', 0), ('b', 1)), **patch):
    return dict(mode='selected', items=[dict(sku_id=identity, version=version) for identity, version in items], patch=patch)


def bulk_preview(api, intent):
    return payload(api.post(BULK + '/preview', json=intent))


def bulk_apply(api, intent, review):
    return api.post(BULK + '/apply', json={'intent': intent, 'expected': review['expected']})


def test_workspace_and_endpoint_permissions(api):
    assert payload(api.get(ROOT + '/parameters/workspace'))['items'] == []
    assert payload(api.post(BULK + '/preview', json=selection(items=(('not-there', 0),), moq=10)), 409)['detail']
    seed(api)
    listing = payload(api.get(ROOT + '/parameters/workspace'))
    assert {row['code'] for row in listing['items'] if row['missing']} == {'FIRST', 'THIRD'}
    assert listing['suppliers'] == [{'id': 's1', 'name': 'Поставщик А', 'has_defaults': True}]
    api.app.state.user['roles'] = ['finance']
    assert not payload(api.get(ROOT + '/parameters/workspace'))['can_bulk_write']
    intent = selection(moq=12)
    assert api.post(BULK + '/preview', json=intent).status_code == 403
    assert api.post(BULK + '/apply', json={'intent': intent, 'expected': [{'sku_id': 'a', 'code': 'FIRST', 'fingerprint': '0'*64}]}).status_code == 403
    assert api.get(IMPORT + '/templates/missing-procurement').status_code == 403
    assert api.get(IMPORT + '/templates/missing-costs').status_code == 200
    api.app.state.user['roles'] = ['marketplace_manager']
    assert api.get(ROOT + '/parameters/workspace').status_code == 403
    assert api.get(IMPORT + '/templates/missing-costs').status_code == 403
    api.app.state.user = None
    assert api.get(ROOT + '/parameters/workspace').status_code == 401


def test_bulk_partial_update_versions_history_and_audit(api):
    seed(api)
    intent = selection(supplier_id='s1', moq=12)
    review = bulk_preview(api, intent)
    assert (review['changed'], review['overwritten']) == (2, 1)
    assert review['rows'][1]['changes'] == [dict(field='moq', before=30, after=12)]
    result = payload(bulk_apply(api, intent, review))
    assert result == {'changed': 2, 'items': [{'sku_id': 'a', 'version': 1}, {'sku_id': 'b', 'version': 2}]}
    with Session(api.app.state.engine) as db:
        row = db.scalar(select(Parameter).where(Parameter.sku_id == 'b'))
        assert (row.production_days, row.delivery_days, row.pack_units) == (4, 3, 3)
        assert db.query(History).count() == 2
        event = db.scalar(select(Audit).where(Audit.action == 'procurement.parameters_changed'))
        assert event.detail['items'] == result['items']
    assert bulk_apply(api, intent, review).status_code == 409


def test_one_stale_row_rejects_the_entire_batch(api):
    seed(api)
    intent = selection(supplier_id='s1', lead_days=0)
    review = bulk_preview(api, intent)
    individual = dict(items=[dict(sku_id='b', version=1, supplier_id='s1', moq=99, source_ref='Договор', effective_on='2026-01-01')])
    payload(api.post(ROOT + '/parameters/batch', json=individual))
    assert payload(bulk_apply(api, intent, review), 409)['detail']['products'] == ['SECOND']
    with Session(api.app.state.engine) as db:
        assert db.scalar(select(Parameter).where(Parameter.sku_id == 'a')) is None
        assert db.query(History).count() == 1
        assert db.query(Audit).filter_by(action='procurement.parameters_changed').count() == 1


def test_supplier_defaults_fill_only_missing_and_check_preview(api):
    seed(api)
    intent = {'mode': 'supplier', 'supplier_id': 's1'}
    review = bulk_preview(api, intent)
    assert review['changed'] == 1
    assert review['rows'][0]['code'] == 'THIRD'
    assert {c['field']: c['after'] for c in review['rows'][0]['changes']} == {'lead_days': 17, 'pack_units': 5}
    with Session(api.app.state.engine) as db:
        db.get(Supplier, 's1').lead_days = 18
        db.commit()
    assert payload(bulk_apply(api, intent, review), 409)['detail']['products'] == ['THIRD']
    payload(bulk_apply(api, intent, bulk_preview(api, intent)))
    with Session(api.app.state.engine) as db:
        resolved = procurement_conditions.Context(db, 'p20').resolve('c', 's1')
        assert resolved['ready'] and resolved['lead_days'] == 18
        assert resolved['moq'] == 24
        assert db.scalar(select(Parameter).where(Parameter.sku_id == 'c')).unit_price == 12
    assert bulk_preview(api, intent)['changed'] == 0


def wizard_body(api, csv, target='procurement'):
    body = dict(filename='параметры.csv', content=b64encode(csv.encode()).decode(), target=target)
    inspected = payload(api.post(IMPORT + '/inspect', json=body))
    return dict(body, columns=inspected['mapping'], header_row=inspected['header_row'], sheet=inspected['sheet'])


def test_import_single_parameter_with_comma_in_header(api):
    seed(api)
    body = wizard_body(api, 'Код товара;Срок поставки, дней\nFIRST;13')
    assert [column['field'] for column in body['columns']] == ['code', 'lead_days']
    review = payload(api.post(IMPORT + '/preview', json=body))
    assert review['can_apply'] and review['preview']['changed'] == 1
    result = payload(api.post(IMPORT + '/procurement/apply', json=dict(body, expected=review['preview']['expected'])))
    assert result['changed'] == 1


def test_import_name_barcode_inn_source_lines_and_atomic_apply(api):
    seed(api)
    body = wizard_body(api, 'Код товара;Штрихкод;Поставщик;Срок поставки, дней;Минимальная партия;Кратность\n'
                            ';0123456789012;0123456789;0;16;4\n\n'
                            'THIRD;;Поставщик А;18;;6\nSECOND;;;;;')
    review = payload(api.post(IMPORT + '/preview', json=body))
    assert review['can_apply'] and [r['row'] for r in review['rows']] == [2, 4]
    assert review['preview']['changed'] == 2
    apply = dict(body, expected=review['preview']['expected'])
    api.app.state.user['roles'] = ['finance']
    assert api.post(IMPORT + '/procurement/apply', json=apply).status_code == 403
    api.app.state.user['roles'] = ['head']
    assert payload(api.post(IMPORT + '/procurement/apply', json=apply))['changed'] == 2
    assert api.post(IMPORT + '/procurement/apply', json=apply).status_code == 409
    with Session(api.app.state.engine) as db:
        context = procurement_conditions.Context(db, 'p20')
        assert context.resolve('a', 's1')['lead_days'] == 0
        assert context.resolve('c', 's1')['moq'] == 24
        assert db.query(History).count() == 2
        assert 'файла' in db.scalar(select(Audit)).detail['source']


def test_import_invalid_rows_are_reported_with_original_numbers(api):
    seed(api)
    body = wizard_body(api, 'Код товара;Штрихкод;Поставщик;Кратность\n'
                            'OUTSIDE;;Поставщик Б;0\nFIRST;0234567890123;;2\n\n'
                            'THIRD;;;2,5\nTHIRD;;;7\nTHIRD;;;8\nFIRST;;;0')
    review = payload(api.post(IMPORT + '/preview', json=body))
    assert not review['can_apply']
    assert [row['row'] for row in review['errors']] == [2, 3, 5, 7, 8]
    exported = payload(api.post(IMPORT + '/errors', json=body))
    assert workbook_rows(exported)[1][0] == '2'
    assert api.post(IMPORT + '/procurement/apply', json=dict(body, expected=review['preview']['expected'])).status_code == 409


def workbook_rows(response):
    book = load_workbook(BytesIO(b64decode(response['content_base64'])))
    try:
        return list(book.active.values)
    finally:
        book.close()


def test_missing_templates_round_trip(api):
    for target in ('procurement', 'costs'):
        route = f'{IMPORT}/templates/missing-{target}'
        assert len(workbook_rows(payload(api.get(route)))) == 1
    seed(api)
    for target in ('procurement', 'costs'):
        template = payload(api.get(f'{IMPORT}/templates/missing-{target}'))
        rows = workbook_rows(template)
        assert rows[0][:3] == ('Код товара', 'Название', 'Штрихкод')
        assert [row[0] for row in rows[1:]] == ['FIRST', 'THIRD']
        assert rows[1][2] == '0123456789012' and rows[1][3:] == (None,) * (len(rows[0])-3)
        book = load_workbook(BytesIO(b64decode(template['content_base64'])))
        book.active['D2'] = 'Поставщик А' if target == 'procurement' else 15
        if target == 'costs':
            book.active['D3'] = 16
        out = BytesIO()
        book.save(out)
        book.close()
        body = dict(filename=template['filename'], content=b64encode(out.getvalue()).decode(), target=target)
        inspect = payload(api.post(IMPORT + '/inspect', json=body))
        preview = payload(api.post(IMPORT + '/preview', json=dict(body, columns=inspect['mapping'])))
        assert preview['can_apply'], preview
