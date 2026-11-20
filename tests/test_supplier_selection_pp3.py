"""PP3 routes exercise real transactions, approval gates and procurement on SQLite."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.orm import Session

from apps.api.committee_models import CommitteeCondition
from apps.api.discovery_models import DiscoveryCandidate, ManufacturerProfile
from apps.api.domains import approvals, samples, supply
from apps.api.domains.platform_v3 import supplier_offers, supplier_selection
from apps.api.food_models import FoodSpecification
from apps.api.models import Approval, Audit, Notification, Task
from apps.api.rfq_models import RFQEvent, RFQRequest
from apps.api.sample_models import SupplierSample
from apps.api.services import discovery, supplier_idea_offers, supplier_selection as service
from apps.api.supplier_offer_models import SupplierIdeaRFQ, SupplierOfferVersion
from apps.api.supplier_selection_models import SupplierSelectionDecision
from apps.api.supplier_sku_models import SupplierSKUCondition, SupplierSKUConditionHistory
from apps.api.workspace_models import Quote, Supplier
from supplier_selection_fixture import managed_plan, seed_selection
from test_assortment_committee_ideas import API, auth, client, get, person, send, ticket  # noqa: F401
from test_assortment_committee_launch import make_sku
from test_platform_ops import offline  # noqa: F401

ROOT = '/v3/supplier-research'
SELECT = ROOT + '/selections'
SAMPLES = ROOT + '/samples'


@pytest.fixture
def stand(client):
    client.app.include_router(supplier_selection.router, prefix='/v3')
    client.app.include_router(supplier_offers.router, prefix='/v3')
    for routes in (approvals, supply, samples):
        client.app.include_router(routes.router)
    return client


def prepare(stand, *, managed=False, limits=None, conditions=()):
    with Session(stand.app.state.engine) as db:
        idea, offers = seed_selection(db, person('chair'), 'pp3')
        plan = managed_plan(db, person('chair'), idea, 'author', limits=limits) if managed else None
        for requirement in conditions:
            description, kind, values = requirement
            db.add(CommitteeCondition(tenant_id='test', decision_id=plan.decision_id,
                requirement={'description': description, 'stage': 'before_purchase',
                             'assignee_id': 'buyer', 'verifier_id': 'finance',
                             'due_on': str(supplier_idea_offers.today() + timedelta(days=20)),
                             'supplier_rule': {'kind': kind, **values}}))
        result = (idea.id, idea.version, [offer.id for offer in offers], plan.id if plan else None)
        db.commit()
        return result


def selection_input(idea, offer, version, **fields):
    return {'idea_id': idea, 'expected_version': version, 'offer_id': offer, **fields}


def preview(stand, data, who='buyer'):
    return send(stand, SELECT + '/preview', data, who)


def select_supplier(stand, data, *, status=201):
    change = preview(stand, data)
    body = {**data, 'request_key': str(uuid4()), 'fingerprint': change['fingerprint']}
    return send(stand, SELECT, body, 'buyer', status=status), body


def request(stand, offer, *, amount='30.00', kind='sample', status=201):
    with Session(stand.app.state.engine) as db:
        version = db.get(SupplierOfferVersion, offer).version
    body = ticket(version, offer_id=offer, kind=kind, quantity=3, amount=amount,
                  due_on=str(supplier_idea_offers.today() + timedelta(days=7)))
    return send(stand, SAMPLES, body, 'buyer', status=status), body


def sample_step(stand, sample, action, who='buyer', status=200, **fields):
    return send(stand, f"{SAMPLES}/{sample['id']}/commands",
                ticket(sample['version'], action=action, **fields), who, status=status)


def accept_sample(stand, sample):
    sample = sample_step(stand, sample, 'assign', quality_id='buyer', tasters=['manager'])
    sample = sample_step(stand, sample, 'shipped', tracking='Поставка 100')
    sample = sample_step(stand, sample, 'received', lot='Партия 11')
    sample = sample_step(stand, sample, 'evaluate', scores=[{'criterion': key, 'score': 4, 'comment': 'Соответствует ТЗ'}
                         for key in ('characteristics', 'labeling', 'documents')])
    get(stand, f"{SAMPLES}/{sample['id']}", 'observer', status=403)
    sample = sample_step(stand, sample, 'evaluate', 'manager', scores=[
        {'criterion': 'tasting', 'score': 5, 'comment': 'Дегустация прошла'}])
    assert sample['status'] == 'evaluated'
    return sample_step(stand, sample, 'accepted', reason='Образец соответствует требованиям')


def test_empty_permissions_tenant_versions_and_legacy_selection(stand):
    idea, version, offers, _ = prepare(stand)
    data = selection_input(idea, offers[0], version)
    assert get(stand, f'{SAMPLES}?offer_id={offers[0]}', 'finance') == []
    send(stand, SELECT + '/preview', data, 'manager', status=403)
    send(stand, SELECT + '/preview', data, 'buyer', status=404, tenant='elsewhere')
    send(stand, SELECT + '/preview', {**data, 'expected_version': 2}, 'buyer', status=409)
    proposal = preview(stand, data, 'finance')
    assert proposal['can_apply'] and proposal['current'] is None and proposal['estimate_confirmed'] is None
    send(stand, SELECT, {**data, 'fingerprint': proposal['fingerprint'], 'request_key': str(uuid4())}, 'finance', status=403)
    result, body = select_supplier(stand, data)
    assert result['sku_id'] is None and result['binding_id'] is None
    assert send(stand, SELECT, body, 'buyer', status=201) == result
    send(stand, SELECT, {**body, 'reason': 'Ключ уже использован'}, 'buyer', status=409)
    failure, _ = select_supplier(stand, data, status=422)
    assert 'уже выбрано' in str(failure)
    get(stand, SELECT + '/' + result['id'] + '/order-preview', 'buyer', tenant='elsewhere', status=404)


def test_duplicates_blocked_missing_and_stale_sources(stand):
    idea, version, offers, _ = prepare(stand)
    data = selection_input(idea, offers[0], version)
    with Session(stand.app.state.engine) as db:
        directory = Supplier(id='factory', tenant_id='test', name='Производство', country='Россия', language='Русский',
                             lead_days=8, moq=6, pack_size=6, status='blocked')
        db.add(directory)
        db.add(ManufacturerProfile(tenant_id='test', supplier_id=directory.id,
            legal_key=discovery.manufacturer_legal_key('Россия', '7700000001'), details={}, history=[]))
        db.commit()
    result = preview(stand, data)
    assert [(item['id'], item['reason']) for item in result['matches']] == [('factory', 'registration')]
    assert not result['can_apply']
    blocked, _ = select_supplier(stand, {**data, 'supplier_id': 'factory'}, status=422)
    assert 'заблокирован' in str(blocked)
    with Session(stand.app.state.engine) as db:
        db.get(Supplier, 'factory').status = 'active'
        db.get(Supplier, 'factory').version += 1
        db.commit()
    linked = {**data, 'supplier_id': 'factory'}
    result = preview(stand, linked)
    assert result['can_apply']
    with Session(stand.app.state.engine) as db:
        candidate = db.get(DiscoveryCandidate, 'pp3-candidate-1')
        candidate.version += 1
        db.commit()
    send(stand, SELECT, {**linked, 'request_key': str(uuid4()), 'fingerprint': result['fingerprint']}, 'buyer', status=409)
    result, _ = select_supplier(stand, linked)
    assert result['supplier_id'] == 'factory'
    with Session(stand.app.state.engine) as db:
        row = db.get(SupplierOfferVersion, offers[1])
        row.terms = {**row.terms, 'valid_until': str(supplier_idea_offers.today() - timedelta(days=1))}
        db.commit()
    expired = preview(stand, selection_input(idea, offers[1], version, reason='Новая фабрика'))
    assert 'КП просрочено' in expired['missing']


def test_concurrent_primary_and_history(stand):
    idea, version, offers, _ = prepare(stand)
    keys = []
    for offer in offers:
        data = selection_input(idea, offer, version)
        keys.append({**data, 'request_key': str(uuid4()), 'fingerprint': preview(stand, data)['fingerprint']})
    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(lambda body: stand.post(SELECT, headers=auth('buyer'), json=body), keys))
    assert sorted(res.status_code for res in responses) == [201, 409]
    winning = next(res.json() for res in responses if res.status_code == 201)
    other = next(offer for offer in offers if offer != winning['offer_id'])
    chosen, _ = select_supplier(stand, selection_input(idea, other, version, reason='Новая производственная площадка'))
    assert chosen['version'] == 2
    with Session(stand.app.state.engine) as db:
        entries = list(db.scalars(select(SupplierSelectionDecision).order_by(SupplierSelectionDecision.version)))
        assert [entry.is_current for entry in entries] == [False, True]
        assert entries[1].previous_id == entries[0].id and entries[1].reason


def test_committee_rejection_and_sample_overage(stand):
    idea, version, offers, plan = prepare(stand, managed=True, conditions=[
        ('Образец должен быть принят', 'sample_accepted', {}), ('Стоимость не выше порога', 'max_unit_tco', {'max_unit_tco': '13'}),
    ])
    request(stand, offers[0], status=422)
    data = selection_input(idea, offers[1], version)
    failure, body = select_supplier(stand, data, status=422)
    assert {'Образец должен быть принят', 'Стоимость не выше порога'} <= set(failure['detail']['reasons'])
    send(stand, SELECT, body, 'buyer', status=422)
    with Session(stand.app.state.engine) as db:
        tasks = list(db.scalars(select(Task).where(Task.source == 'committee_launch_pp3_new_decision')))
        assert len(tasks) == 1 and tasks[0].assignee_id == 'author'
        assert db.scalar(select(Notification.subject).where(Notification.object_ref == tasks[0].id)) == 'author'
        assert not db.scalar(select(SupplierSelectionDecision))
        assert not db.scalar(select(Supplier))
    path = API + '/launches/' + plan
    launch_data = get(stand, path)
    draft = send(stand, path + '/estimate', ticket(launch_data['version'],
                 limits={'samples': '10', 'design': '100', 'documents': '100', 'batch': '5000',
                         'logistics': '100', 'promotion': '100'}, basis='Локальная смета'), method='PUT')
    send(stand, path + '/estimate/confirm', ticket(draft['version']), 'finance')
    sample, payload = request(stand, offers[0])
    assert not sample['funded']
    assert send(stand, SAMPLES, payload, 'buyer', status=201) == sample
    sample_step(stand, sample, 'shipped', tracking='Трек 11', status=422)
    sample_step(stand, sample, 'fund', status=409)
    with Session(stand.app.state.engine) as db:
        approval = db.scalar(select(Approval).where(Approval.object_type == 'launch_budget_overage'))
        assert approval and approval.status == 'pending'
        identity = approval.id
    send(stand, '/approvals/' + identity + '/decision', {'decision': 'approve', 'version': 1}, 'chair')
    sample = sample_step(stand, sample, 'fund')
    assert sample['funded']
    sample = accept_sample(stand, sample)
    assert sample['lot'] == 'Партия 11' and sample['status'] == 'accepted'
    selected, _ = select_supplier(stand, selection_input(idea, offers[0], version, sample_id=sample['id']))
    assert selected['sample_status'] == 'accepted'
    public = get(stand, path, 'author')
    assert public['supplier_selections'][0]['id'] == selected['id']
    assert not {'amount', 'unit_cost', 'basis'} & public['supplier_selections'][0].keys()


@pytest.mark.parametrize('step', ['quote', 'binding', 'milestone'])
def test_atomic_transfer_and_purchase(stand, monkeypatch, step):
    idea, version, offers, plan = prepare(stand, managed=True, limits={'samples': '100'})
    sample = accept_sample(stand, request(stand, offers[0])[0])
    data = selection_input(idea, offers[0], version, sample_id=sample['id'])
    path = API + '/launches/' + plan
    sku = make_sku(stand, get(stand, path))
    review = preview(stand, data)
    body = {**data, 'request_key': str(uuid4()), 'fingerprint': review['fingerprint']}
    engine = stand.app.state.engine

    def assert_untouched():
        with Session(engine) as db:
            assert all(not db.scalar(select(model).limit(1)) for model in (
                Supplier, Quote, RFQRequest, RFQEvent, SupplierSKUCondition, SupplierSKUConditionHistory, SupplierSelectionDecision))
            assert db.get(SupplierSample, sample['id']).status == 'accepted'
            assert db.get(SupplierOfferVersion, offers[0]).linked_supplier_quote_id is None
            assert not db.scalar(select(Audit.id).where(Audit.action == 'discovery.promoted'))

    def broken(*args, **kwargs):
        raise RuntimeError('PP3 injected transaction failure')

    with monkeypatch.context() as patch:
        if step == 'binding':
            patch.setattr(service.bindings, 'save', broken)
        elif step == 'milestone':
            patch.setattr(service.launch, 'set_milestone', broken)
        else:
            patch.setattr(service, 'quote_totals', broken)
        with pytest.raises(RuntimeError, match='injected'):
            stand.post(SELECT, headers=auth('buyer'), json=body)
    assert_untouched()
    result = send(stand, SELECT, body, 'buyer', status=201)
    assert result['sku_id'] == sku and result['binding_id']
    with Session(engine) as db:
        row = db.get(SupplierOfferVersion, offers[0])
        assert db.get(Quote, row.linked_supplier_quote_id).unit_price == 12
        header = db.get(SupplierIdeaRFQ, row.idea_rfq_id)
        assert db.get(RFQRequest, header.linked_rfq_id).source_snapshot['idea_rfq_id'] == header.id
        assert not db.scalar(select(RFQEvent.id))
        assert db.scalar(select(SupplierSKUConditionHistory).where(SupplierSKUConditionHistory.binding_id == result['binding_id']))
    check = get(stand, SELECT + f"/{result['id']}/order-preview", 'buyer')
    assert check['order']['quantity'] == 120 and check['order']['unit_cost'] == '12.00'
    order = {**check['order'], 'supplier_selection_id': result['id']}
    send(stand, '/purchase-orders', {**order, 'quantity': 126}, 'buyer', status=422)
    send(stand, '/purchase-orders', {**order, 'unit_cost': '13.00'}, 'buyer', status=422)
    draft = send(stand, '/purchase-orders', order, 'buyer', status=201)
    assert draft['status'] == 'draft'
    with Session(engine) as db:
        db.add(FoodSpecification(tenant_id='test', sku_id=sku, ingredients='Пектин и яблоки'))
        db.commit()
    changed = get(stand, SELECT + f"/{result['id']}/order-preview", 'buyer')
    assert any('изменились состав' in change for change in changed['changes']) and not changed['order']
    send(stand, '/purchase-orders/' + draft['id'], {'action': 'approve', 'version': 1}, method='PATCH', status=422)


def test_selection_waits_for_sku_and_trial_uses_samples_budget(stand):
    idea, version, offers, plan = prepare(stand, managed=True, limits={'samples': '100'})
    path = API + '/launches/' + plan
    first, _ = select_supplier(stand, selection_input(idea, offers[0], version))
    assert first['binding_id'] is None
    sku = make_sku(stand, get(stand, path))
    transferred, _ = select_supplier(stand, selection_input(idea, offers[0], version, action='transfer'))
    assert transferred['sku_id'] == sku and transferred['binding_id']
    get(stand, SELECT + f"/{first['id']}/order-preview", 'buyer', status=409)
    trial, _ = request(stand, offers[0], amount='60', kind='trial')
    create = {**trial['trial_order'], 'trial_sample_id': trial['id']}
    draft = send(stand, '/purchase-orders', create, 'buyer', status=201)
    send(stand, '/purchase-orders', create, 'buyer', status=409)
    order = send(stand, '/purchase-orders/' + draft['id'], {'action': 'approve', 'version': 1}, method='PATCH')
    assert order['status'] == 'approved'
    assert get(stand, SAMPLES + '/' + trial['id'], 'buyer')['funded']
    view = get(stand, path)
    assert view['budget']['orders'][0]['article'] == 'samples'
    assert next(line for line in view['budget']['lines'] if line['article'] == 'samples')['committed'] == '60.00'


def test_migration_head_roundtrip(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "pp3.sqlite"}')
    config = Config('alembic.ini')
    with engine.connect() as conn:
        config.attributes['connection'] = conn
        command.upgrade(config, 'pp2a1b2c3d4e')
        conn.commit()
        previous = set(inspect(conn).get_table_names())
        command.upgrade(config, 'pp3a1b2c3d4e')  # this revision, not head: later waves add their own tables
        conn.commit()
        assert set(inspect(conn).get_table_names()) - previous == {
            'supplier_selection_decisions', 'supplier_sample_sourcing', 'supplier_selection_commands'}
        # Schema-vs-models check runs at head in the latest wave's migration test.
        assert next(c for c in inspect(conn).get_columns('supplier_samples') if c['name'] == 'sku_id')['nullable']
        command.downgrade(config, 'pp2a1b2c3d4e')
        conn.commit()
        assert set(inspect(conn).get_table_names()) == previous
        assert not next(c for c in inspect(conn).get_columns('supplier_samples') if c['name'] == 'sku_id')['nullable']
    engine.dispose()


def test_trial_can_supply_required_sample_before_selection(stand):
    idea, version, offers, plan = prepare(stand, managed=True, limits={'samples': '300'}, conditions=[
        ('До серии нужен принятый образец', 'sample_accepted', {}),
    ])
    path = API + '/launches/' + plan
    make_sku(stand, get(stand, path))
    trial, _ = request(stand, offers[0], kind='trial', amount='150')
    assert trial['trial_order'] is None and trial['actions'] == ['prepare_trial']
    card = trial['suggested_card']
    trial = sample_step(stand, trial, 'prepare_trial', card=card)
    assert trial['trial_order']['quantity'] == 3 and not trial['funded']
    with Session(stand.app.state.engine) as db:
        assert not db.scalar(select(SupplierSelectionDecision))
    order = send(stand, '/purchase-orders', {**trial['trial_order'], 'trial_sample_id': trial['id']}, 'buyer', status=201)
    send(stand, '/purchase-orders/' + order['id'], {'action': 'approve', 'version': 1}, method='PATCH')
    trial = accept_sample(stand, get(stand, f"{SAMPLES}/{trial['id']}", 'buyer'))
    choice, _ = select_supplier(stand, selection_input(idea, offers[0], version, sample_id=trial['id']))
    assert choice['sample_status'] == 'accepted'


def test_recheck_changed_order_shows_expired_document_and_price(stand):
    idea, version, offers, plan = prepare(stand, managed=True, limits={'batch': '1440'}, conditions=[
        ('Действующая декларация', 'valid_document', {}),
    ])
    path = API + '/launches/' + plan
    make_sku(stand, get(stand, path))
    body = selection_input(idea, offers[0], version)
    assert 'Действующая декларация' in preview(stand, body)['violations']
    with Session(stand.app.state.engine) as db:
        verification = db.scalar(select(CommitteeCondition))
        verification.status = 'verified'
        verification.evidence = {'valid_until': str(supplier_idea_offers.today() + timedelta(days=2))}
        db.commit()
    chosen, _ = select_supplier(stand, body)
    changed = {**body, 'action': 'order', 'supplier_id': chosen['supplier_id'], 'unit_cost': '15.00', 'target': {
        'units': 126, 'packing': 'Новая фасовка', 'delivery_point': 'Склад Владимир', 'vat': 'net',
    }}
    with Session(stand.app.state.engine) as db:
        rule = db.scalar(select(CommitteeCondition))
        rule.evidence = {'valid_until': str(supplier_idea_offers.today() - timedelta(days=1))}
        rule.version += 1
        db.commit()
    report = preview(stand, changed)
    assert len(report['changes']) >= 2
    assert set(report['violations']) >= {'Стоимость партии выше лимита сметы запуска', 'Действующая декларация'}
    assert not report['order']
    select_supplier(stand, changed, status=422)
