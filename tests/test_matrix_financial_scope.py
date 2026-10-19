"""Preview privacy and preservation during structural workbook updates."""
from sqlalchemy.orm import Session
from apps.api.models import SKU
from test_sku_matrix import matrix_api, request, row, xlsx, preview, apply_body


def test_pm_structural_update_keeps_money_private_and_unchanged(matrix_api):
    client, engine, user = matrix_api
    user.update(id='pm', roles=['product_manager'])
    payload = request(xlsx([row('EX-1', '4006381333931')]), mapping={'code': 'Артикул', 'name': 'Название', 'stock': 'Остаток'})
    report = preview(client, payload)
    changes = report['rows'][0]['candidates'][0]['changes']
    assert not {change['field'] for change in changes} & {'price', 'cost'}
    body = apply_body(payload, report, selections=[{'row': 2, 'mode': 'update', 'sku_id': 'existing', 'sku_version': 1, 'reason': 'Изменение названия и остатка'}])
    result = client.post('/sku-matrix/apply', json=body)
    assert result.status_code == 200 and result.json()['updated'] == 1, result.text
    with Session(engine) as db:
        sku = db.get(SKU, 'existing'); assert str(sku.price) == '500.00' and str(sku.cost) == '250.00'


def test_pm_cannot_overwrite_financial_columns_of_existing_product(matrix_api):
    client, engine, user = matrix_api
    user.update(id='pm', roles=['product_manager'])
    payload = request(xlsx([row('EX-1', '4006381333931')]))
    report = preview(client, payload)
    body = apply_body(payload, report, selections=[{'row': 2, 'mode': 'update', 'sku_id': 'existing', 'sku_version': 1, 'reason': 'Обновление по таблице'}])
    result = client.post('/sku-matrix/apply', json=body)
    assert result.status_code == 200 and result.json()['failed'] == 1, result.text
    assert 'finance.write' in result.json()['rows'][0]['message']
    with Session(engine) as db: assert db.get(SKU, 'existing').version == 1
