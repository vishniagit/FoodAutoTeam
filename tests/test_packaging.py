from xml.etree import ElementTree
import pytest
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU
from apps.api.food_models import FoodSpecification
from apps.api.packaging_models import PackagingLabel
from apps.api.security import actor
from test_api import client, login


def setup(client, complete=True):
    login(client)
    sku = client.get('/catalog').json()[0]
    food = {'version': 0, 'ingredients': 'Овёс, мёд, миндаль', 'allergens': ['Миндаль'],
        'energy_kcal': '350', 'protein_g': '10', 'fat_g': '12', 'carbs_g': '40',
        'net_weight_g': '250', 'shelf_life_days': 180, 'storage': 'В сухом месте',
        'manufacturer_name': 'Тестовый изготовитель', 'manufacturer_address': 'Тестовый адрес',
        'source_note': 'Демонстрационные факты для теста', 'facts_confirmed': complete}
    result = client.put('/food-specs/'+sku['id'], json=food)
    assert result.status_code == 200, result.text
    return {'sku_id': sku['id'], 'sku_version': sku['version'], 'food_version': result.json()['version'],
        'title': 'Тестовая этикетка', 'width_mm': 120, 'height_mm': 200}


def create(client, body):
    result = client.post('/packaging', json=body)
    assert result.status_code == 201, result.text
    return result.json()


def test_draft_approval_export_and_history(client):
    body = setup(client)
    label = create(client, body)
    draft = client.get(f"/packaging/{label['id']}/svg")
    assert draft.status_code == 200 and 'ЧЕРНОВИК' in draft.text
    xml = ElementTree.fromstring(draft.text)
    assert xml.attrib['width'] == '120mm' and xml.attrib['height'] == '200mm'
    assert xml.attrib['viewBox'] == '0 0 120 200'
    assert client.get(f"/packaging/{label['id']}/svg?approved=true").status_code == 409
    result = client.post(f"/packaging/{label['id']}/approve", json={'version': 1})
    assert result.status_code == 200, result.text
    label = result.json()
    assert label['status'] == 'approved' and label['version'] == 2 and not label['legal_validation']
    assert [entry['action'] for entry in label['history']] == ['created', 'approved']
    exported = client.get(f"/packaging/{label['id']}/svg?approved=true")
    assert exported.status_code == 200 and 'ВНУТРЕННИЙ МАКЕТ' in exported.text
    assert exported.headers['content-disposition'].endswith('-v2.svg"')
    assert client.post(f"/packaging/{label['id']}/approve", json={'version': 2}).status_code == 422


def test_unconfirmed_facts_only_allow_watermarked_draft(client):
    body = setup(client, complete=False)
    label = create(client, body)
    svg = client.get(f"/packaging/{label['id']}/svg").text
    assert 'НЕ ПОДТВЕРЖДЕНЫ' in svg
    assert client.post(f"/packaging/{label['id']}/approve", json={'version': 1}).status_code == 422
    template = client.post('/approval-templates', json={'name': 'Incomplete packaging', 'roles': ['head']}).json()
    response = client.post('/approvals', json={'title': 'Incomplete label', 'template_id': template['id'],
        'object_type': 'packaging_label', 'object_id': label['id'], 'object_version': 1})
    assert response.status_code == 422


@pytest.mark.parametrize('source_kind', ['sku', 'food'])
def test_snapshot_edits_without_version_invalidate_approval_and_exports(client, source_kind):
    body = setup(client)
    label = create(client, body)
    assert client.post(f"/packaging/{label['id']}/approve", json={'version': 1}).status_code == 200
    with Session(app.state.engine) as db:
        if source_kind == 'sku': db.get(SKU, body['sku_id']).name = 'Изменённое имя'
        else:
            spec = db.query(FoodSpecification).filter_by(tenant_id='demo', sku_id=body['sku_id']).one()
            spec.ingredients = 'Другой состав'
        db.commit()
    stored = client.get('/packaging').json()[0]
    assert not stored['current'] and stored['effective_status'] == 'stale'
    assert client.get(f"/packaging/{label['id']}/svg").status_code == 409
    result = client.put(f"/packaging/{label['id']}", json={**body, 'version': 2})
    assert result.status_code == 200, result.text
    assert result.json()['version'] == 3 and result.json()['status'] == 'draft'
    assert client.get(f"/packaging/{label['id']}/svg?approved=true").status_code == 409


def test_stale_source_and_label_versions_do_not_create_new_history(client):
    body = setup(client)
    assert client.post('/packaging', json={**body, 'food_version': 0}).status_code == 409
    label = create(client, body)
    assert client.put(f"/packaging/{label['id']}", json={**body, 'version': 2}).status_code == 409
    with Session(app.state.engine) as db:
        row = db.get(PackagingLabel, label['id'])
        assert row.version == 1 and len(row.history) == 1


def test_svg_text_escaped_and_no_user_svg_accepted(client):
    body = setup(client)
    with Session(app.state.engine) as db:
        db.get(SKU, body['sku_id']).name = '<script>alert("x")</script> & товар'
        db.commit()
    label = create(client, body)
    response = client.get(f"/packaging/{label['id']}/svg")
    tree = ElementTree.fromstring(response.text)
    assert not tree.findall('.//{http://www.w3.org/2000/svg}script')
    assert '&lt;script&gt;' in response.text and '&amp;' in response.text
    assert 'sandbox' in response.headers['content-security-policy']
    assert client.post('/packaging', json={**body, 'svg': '<script/>'}).status_code == 422


@pytest.mark.parametrize('dimensions', [{'width_mm':79}, {'height_mm':401}, {'width_mm':80,'height_mm':60}])
def test_invalid_dimensions_or_overflow_cannot_silently_truncate(client, dimensions):
    body = setup(client)
    result = client.post('/packaging', json={**body, **dimensions})
    assert result.status_code == 422, result.text
    assert not client.get('/packaging').json()


def test_roles_and_tenant_isolation(client):
    body = setup(client)
    label = create(client, body)
    login(client, 'designer')
    assert client.post(f"/packaging/{label['id']}/approve", json={'version': 1}).status_code == 403
    login(client, 'viewer')
    assert client.get('/packaging').status_code == 403
    assert client.post('/packaging', json=body).status_code == 403
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'roles': ['head'], 'tenant_id': 'other', 'demo': False}
    assert client.get('/packaging').json() == []
    assert client.post('/packaging', json=body).status_code == 404
    assert client.get(f"/packaging/{label['id']}/svg").status_code == 404
    assert client.put(f"/packaging/{label['id']}", json={**body, 'version': 1}).status_code == 404


def test_identical_source_and_dimensions_render_identically(client):
    body = setup(client)
    first, second = create(client, body), create(client, {**body, 'title': 'Другой внутренний заголовок'})
    assert client.get(f"/packaging/{first['id']}/svg").text == client.get(f"/packaging/{second['id']}/svg").text


def test_optional_packaging_gate_requires_review_before_domain_approval(client):
    body = setup(client)
    label = create(client, body)
    result = client.put('/approval-policies/packaging_label', json={'version': 0, 'enabled': True, 'roles': ['head']})
    assert result.status_code == 200, result.text
    assert client.post(f"/packaging/{label['id']}/approve", json={'version': 1}).status_code == 409
    template = client.post('/approval-templates', json={'name': 'Packaging review', 'roles': ['head']}).json()
    result = client.post('/approvals', json={'title': 'Review label', 'template_id': template['id'],
        'object_type': 'packaging_label', 'object_id': label['id'], 'object_version': 1})
    assert result.status_code == 201, result.text
    approval = result.json()
    assert client.post(f"/approvals/{approval['id']}/decision", json={'version': approval['version'], 'decision': 'approve', 'comment': 'Проверено собственное решение по этикетке'}).status_code == 200
    result = client.post(f"/packaging/{label['id']}/approve", json={'version': 1})
    assert result.status_code == 200, result.text
    stored = next(item for item in client.get('/approvals').json() if item['id'] == approval['id'])
    assert stored['effective_status'] == 'executed'


def test_upstream_food_edit_invalidates_pending_label_review(client):
    body = setup(client)
    label = create(client, body)
    template = client.post('/approval-templates', json={'name': 'Source check', 'roles': ['head']}).json()
    response = client.post('/approvals', json={'title': 'Review label sources', 'template_id': template['id'],
        'object_type': 'packaging_label', 'object_id': label['id'], 'object_version': 1})
    assert response.status_code == 201, response.text
    approval = response.json()
    with Session(app.state.engine) as db:
        spec = db.query(FoodSpecification).filter_by(tenant_id='demo', sku_id=body['sku_id']).one()
        spec.ingredients = 'Изменённые факты без увеличения версии'
        db.commit()
    stored = next(item for item in client.get('/approvals').json() if item['id'] == approval['id'])
    assert not stored['object_current'] and stored['effective_status'] == 'invalidated'
    assert client.post(f"/approvals/{approval['id']}/decision", json={'version': 1, 'decision': 'approve'}).status_code == 409
