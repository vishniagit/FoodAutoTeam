"""Production needs current, attributable documents, rather than unchecked milestone text."""
from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import now
from apps.api.discovery_models import DevelopmentDossier
from apps.api.contract_models import SupplierContract
from apps.api.packaging_models import PackagingLabel
from apps.api.food_models import FoodSpecification
from apps.api.workspace_models import Supplier
from apps.api.security import actor
from apps.api.services import development, packaging
from apps.api.services.recurring_v2 import today
from test_api import client, login
from test_discovery_development import dossier


def prepared(client):
    login(client); row, _ = dossier(client)
    with Session(app.state.engine) as db:
        item = db.get(DevelopmentDossier, row['id']); item.stage = 'economics'; db.commit()
    return client.get('/v2/development/' + row['id']).json()


def manual_body(row, kind='contract', **changes):
    return {'version': row['version'], 'kind': kind, 'mode': 'manual', 'context_hash': row['context_hash'],
        'request_key': str(uuid4()), 'source_note': 'Проверены подпись и версия документа',
        'document_ref': 'Документ №1', 'document_version': '1', 'decided_by': 'Подписант документа',
        'observed_on': today().isoformat(), 'confirmed': True, **changes}


def post(client, row, body):
    return client.post('/v2/development/' + row['id'] + '/production-basis', json=body)


def test_bare_production_milestones_do_not_establish_contract_or_packaging(client):
    row = prepared(client)
    with Session(app.state.engine) as db:
        item = db.get(DevelopmentDossier, row['id']); item.stage = 'production'
        item.decisions = {'source_hash': development.evidence(db, item)[-1],
            'milestones': {key: {'source_note': 'Только текст'} for key in ('packaging', 'schedule', 'batch')}}
        db.commit()
    current = client.get('/v2/development/' + row['id']).json()
    assert all(v['state'] == 'missing' for v in current['production_basis'].values())
    assert 'подписанный договор' in current['blocker']
    result = client.post('/v2/development/' + row['id'] + '/actions', json={'version': current['version'], 'action': 'advance', 'note': 'Попытка пропустить документы'})
    assert result.status_code == 422
    assert client.get('/v2/development/' + row['id']).json()['stage'] == 'production'


def test_manual_receipt_is_explicit_versioned_and_idempotent(client):
    row = prepared(client); command = manual_body(row)
    result = post(client, row, command); assert result.status_code == 200, result.text
    current = result.json(); receipt = current['basis_receipt']
    assert current['production_basis']['contract']['state'] == 'current'
    assert receipt['mode'] == 'manual' and receipt['external_verified'] is False
    assert receipt['document_version'] == '1' and receipt['actor'] and receipt['record_hash']
    replay = post(client, row, command); assert replay.status_code == 200 and replay.json()['unchanged']
    assert replay.json()['version'] == current['version']
    assert post(client, row, {**command, 'document_version': '2'}).status_code == 409
    changed = post(client, current, manual_body(current, document_version='2')); assert changed.status_code == 200
    history = changed.json()['history']
    receipts = [e['basis_record']['document_version'] for e in history if e.get('basis_record')]
    assert receipts == ['1', '2']


@pytest.mark.parametrize('change', [{'confirmed': False}, {'document_version': ''}, {'decided_by': ''}, {'observed_on': None}, {'observed_on': (today()+timedelta(days=1)).isoformat()}])
def test_manual_confirmation_cannot_be_inferred(client, change):
    row = prepared(client)
    result = post(client, row, manual_body(row, **change)); assert result.status_code == 422
    assert client.get('/v2/development/' + row['id']).json()['version'] == row['version']


def test_changed_context_conflict_preserves_old_receipt_and_replay(client):
    row = prepared(client); command = manual_body(row)
    first = post(client, row, command).json()
    with Session(app.state.engine) as db:
        supplier = db.get(Supplier, row['supplier_id']); supplier.version += 1; db.commit()
    current = client.get('/v2/development/' + row['id']).json()
    assert current['production_basis']['contract']['state'] == 'stale'
    assert post(client, first, manual_body(first, 'packaging')).status_code == 409
    replay = post(client, row, command)
    assert replay.status_code == 200 and replay.json()['unchanged']
    assert replay.json()['production_basis']['contract']['state'] == 'stale'


def test_registered_contract_binds_version_supplier_and_status(client):
    row = prepared(client)
    with Session(app.state.engine) as db:
        contract = SupplierContract(tenant_id='demo', supplier_id=row['supplier_id'], reference='C-1', title='Подписанный договор',
            terms={}, source_text='Согласованные условия', deviations=[], status='signed', approved_by='head',
            signed_reference='Подписанный экземпляр C-1', signed_on=today(), version=1)
        db.add(contract); db.commit(); identity = contract.id
    command = manual_body(row, mode='registered', reference_id=identity, reference_version=1)
    result = post(client, row, command); assert result.status_code == 200, result.text
    assert result.json()['production_basis']['contract']['state'] == 'current'
    with Session(app.state.engine) as db:
        contract = db.get(SupplierContract, identity); contract.version = 2; contract.status = 'draft'; db.commit()
    assert client.get('/v2/development/' + row['id']).json()['production_basis']['contract']['state'] == 'stale'
    assert post(client, row, {**command, 'request_key': str(uuid4())}).status_code in (409, 422)


def test_registered_label_must_match_current_food_and_approved_version(client):
    row = prepared(client)
    with Session(app.state.engine) as db:
        db.add(FoodSpecification(tenant_id='demo', sku_id=row['sku_id'], ingredients='Овёс', allergens=[], energy_kcal=350,
            protein_g=10, fat_g=12, carbs_g=40, net_weight_g=250, shelf_life_days=180, storage='Сухое место',
            manufacturer_name='Изготовитель', manufacturer_address='Адрес изготовителя', facts_confirmed=True))
        db.flush()
        label = PackagingLabel(tenant_id='demo', sku_id=row['sku_id'], title='Упаковка запуска', width_mm=120, height_mm=200,
            svg='<svg/>', source_snapshot=packaging.source(db, 'demo', row['sku_id']), status='approved', approved_by='head', version=2)
        db.add(label); db.commit(); identity = label.id
    row = client.get('/v2/development/' + row['id']).json()
    command = manual_body(row, 'packaging', mode='registered', reference_id=identity, reference_version=2)
    result = post(client, row, command); assert result.status_code == 200, result.text
    assert result.json()['production_basis']['packaging']['state'] == 'current'
    with Session(app.state.engine) as db:
        food = db.query(FoodSpecification).filter_by(tenant_id='demo', sku_id=row['sku_id']).one(); food.ingredients = 'Новый состав'; db.commit()
    assert client.get('/v2/development/' + row['id']).json()['production_basis']['packaging']['state'] == 'stale'


def test_foreign_tenant_and_readonly_role_cannot_record_ground(client):
    row = prepared(client); command = manual_body(row)
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'tenant_id': 'other', 'roles': ['head'], 'demo': False}
    assert post(client, row, command).status_code == 404
    app.dependency_overrides.clear(); login(client, 'viewer')
    assert post(client, row, command).status_code == 403


def test_a_stale_form_cannot_replace_newer_document_ground(client):
    row = prepared(client); command = manual_body(row)
    first = post(client, row, command).json()
    stale = post(client, row, manual_body(row, document_version='2'))
    assert stale.status_code == 409
    current = client.get('/v2/development/' + row['id']).json()
    assert current['version'] == first['version']
    assert current['decisions']['production_basis']['contract']['document_version'] == '1'


def test_receipt_can_reconfirm_packaging_without_rewriting_completed_production(client):
    row = prepared(client)
    with Session(app.state.engine) as db:
        item = db.get(DevelopmentDossier, row['id']); item.stage = 'receipt'
        item.decisions = {'source_hash': development.evidence(db, item)[-1]}; db.commit()
    row = client.get('/v2/development/' + row['id']).json()
    result = post(client, row, manual_body(row, 'packaging'))
    assert result.status_code == 200, result.text
    assert result.json()['stage'] == 'receipt'
    assert result.json()['production_basis']['packaging']['state'] == 'current'
