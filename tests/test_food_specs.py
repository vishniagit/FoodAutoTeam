import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit, SKU
from apps.api.food_models import FoodSpecification
from apps.api.security import actor, PERMISSIONS, ROLES
from test_api import client, login


def sku_id(client):
    return client.get('/catalog').json()[0]['id']


def complete(version=0):
    return {'version': version, 'ingredients': 'Овсяные хлопья, миндаль', 'allergens': ['Миндаль'],
            'energy_kcal': '420.25', 'protein_g': '12.50', 'fat_g': '15.10', 'carbs_g': '57.00',
            'net_weight_g': '250.00', 'shelf_life_days': 180, 'storage': 'В сухом помещении',
            'manufacturer_name': 'Демо изготовитель', 'manufacturer_address': 'Демо адрес',
            'facts_confirmed': True, 'source_note': 'Ручной тест'}


def test_virtual_partial_complete_decimal_cas_and_audit(client):
    login(client)
    sid = sku_id(client)
    endpoint = '/food-specs/' + sid
    empty = client.get(endpoint)
    assert empty.headers['cache-control'] == 'no-store'
    assert empty.json()['version'] == 0
    assert empty.json()['technical_complete'] is False
    assert 'allergens' in empty.json()['missing_fields']
    assert client.put(endpoint, json={'version': 1}).status_code == 409
    partial = client.put(endpoint, json={'version': 0, 'energy_kcal': 0, 'allergens': []}).json()
    assert partial['version'] == 1 and partial['energy_kcal'] == '0.00'
    assert 'energy_kcal' not in partial['missing_fields'] and 'allergens' not in partial['missing_fields']
    assert client.put(endpoint, json=complete()).status_code == 409
    response = client.put(endpoint, json=complete(1))
    assert response.status_code == 200
    data = response.json()
    assert data['version'] == 2 and data['technical_complete'] is True and data['legal_validation'] is False
    assert data['energy_kcal'] == '420.25' and data['net_weight_g'] == '250.00'
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(FoodSpecification)).all()) == 1
        audits = db.scalars(select(Audit).where(Audit.action == 'food_spec.updated')).all()
        assert len(audits) == 2
        assert set(audits[-1].detail) == {'sku_id', 'version', 'changed_fields'}
        assert 'Демо адрес' not in str(audits[-1].detail)
    cleared = client.put(endpoint, json={'version': 2, 'ingredients': '   '}).json()
    assert cleared['version'] == 3 and cleared['ingredients'] is None and not cleared['facts_confirmed']
    assert cleared['energy_kcal'] is None  # PUT is complete replacement, not PATCH.


@pytest.mark.parametrize('role', ROLES)
def test_food_spec_role_permissions(client, role):
    login(client, role)
    endpoint = '/food-specs/' + sku_id(client)
    assert client.get(endpoint).status_code == 200
    expected = 200 if 'catalog.write' in PERMISSIONS[role] else 403
    assert client.put(endpoint, json={'version': 0}).status_code == expected


@pytest.mark.parametrize('invalid', [
    {'version': -1}, {'energy_kcal': '-0.01'}, {'energy_kcal': 'NaN'}, {'energy_kcal': 'Infinity'},
    {'energy_kcal': '0.001'}, {'energy_kcal': 10001}, {'net_weight_g': 0}, {'net_weight_g': 10000001},
    {'protein_g': 100.01}, {'fat_g': -1}, {'carbs_g': 101}, {'shelf_life_days': 0},
    {'shelf_life_days': 3651}, {'shelf_life_days': 1.5}, {'allergens': ['']},
    {'allergens': ['Миндаль', ' миндаль ']}, {'allergens': ['a' * 121]}, {'allergens': ['a'] * 31},
    {'manufacturer_name': 'a' * 301}, {'ingredients': 'a' * 4001}, {'invented_field': True},
])
def test_food_spec_validation_no_partial_persist(client, invalid):
    login(client)
    endpoint = '/food-specs/' + sku_id(client)
    response = client.put(endpoint, json={'version': 0, **invalid})
    assert response.status_code == 422
    assert client.get(endpoint).json()['version'] == 0


def test_food_spec_tenant_archive_anonymous(client):
    assert client.get('/food-specs/anything').status_code == 401
    assert client.put('/food-specs/anything', json={'version': 0}).status_code == 401
    login(client)
    sid = sku_id(client)
    assert client.get('/food-specs/nonexistent').status_code == 404
    assert client.put('/food-specs/nonexistent', json={'version': 0}).status_code == 404
    client.put('/food-specs/' + sid, json=complete())
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head']}
    assert client.get('/food-specs/' + sid).status_code == 404
    assert client.put('/food-specs/' + sid, json=complete(1)).status_code == 404
    app.dependency_overrides.clear()
    with Session(app.state.engine) as db:
        sku = db.get(SKU, sid)
        sku.status = 'archived'
        db.commit()
    assert client.get('/food-specs/' + sid).json()['sku_status'] == 'archived'
    assert client.put('/food-specs/' + sid, json=complete(1)).status_code == 409
    assert client.get('/food-specs/' + sid).json()['version'] == 1
