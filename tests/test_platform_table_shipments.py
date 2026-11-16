"""D1 shipment list export follows its view; document exports remain compatible."""
from base64 import b64decode
from io import BytesIO
from datetime import date
from openpyxl import load_workbook
from sqlalchemy.orm import Session
from apps.api.platform_models import PlatformUserPrefs
from test_platform_procurement_ops import client, seed, plan, ROOT  # noqa: F401


def test_shipment_view_uses_visible_order_and_retains_all_count_components(client):
    seed(client)
    created = client.post(ROOT + '/shipment-plans', json=plan())
    assert created.status_code == 201, created.text
    identity = created.json()['plan_id']
    with Session(client.app.state.engine) as db:
        db.add(PlatformUserPrefs(tenant_id='p20', subject='p20-user', prefs={'tables': {
            'supply.procurement.shipments': {'visible': {'Товар / партия': False, 'Сведения': False,
                'Количество': True, 'Дата': True, 'Действия': True}, 'order': ['Дата', 'Количество']}}}))
        db.commit()
    response = client.post(ROOT + '/shipment-plans/export?view=table', json={'ids': [identity]})
    assert response.status_code == 200, response.text
    book = load_workbook(BytesIO(b64decode(response.json()['content_base64'])))
    page = book['Поставки']
    assert [cell.value for cell in page[1]] == ['Дата', 'Количество']
    assert page['A2'].value.date() == date.today()
    assert page['B2'].value == 'План: 10\nОтправлено: 0 · Принято: 0'
    assert book.sheetnames[-1] == 'Условия выгрузки'
    client.app.state.user['tenant_id'] = 'other'
    assert client.post(ROOT + '/shipment-plans/export?view=table', json={'ids': [identity]}).status_code == 404


def test_shipment_view_default_headers_and_source_permissions(client):
    seed(client)
    identity = client.post(ROOT + '/shipment-plans', json=plan()).json()['plan_id']
    response = client.post(ROOT + '/shipment-plans/export?view=table', json={'ids': [identity]})
    assert response.status_code == 200
    page = load_workbook(BytesIO(b64decode(response.json()['content_base64'])))['Поставки']
    assert [cell.value for cell in page[1]] == ['Товар / партия', 'Сведения', 'Количество', 'Дата']
    assert '=P20' in page['A2'].value and page['A2'].data_type == 's'
    assert client.post(ROOT + '/shipment-plans/export?view=table', json={'ids': []}).status_code == 422
    client.app.state.user['roles'] = ['designer']
    assert client.post(ROOT + '/shipment-plans/export?view=table', json={'ids': [identity]}).status_code == 403
    client.app.state.user = None
    assert client.post(ROOT + '/shipment-plans/export?view=table', json={'ids': [identity]}).status_code == 401
