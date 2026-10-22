"""Real transactional sources and deterministic transport, no business credentials."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
import httpx
from fastapi import HTTPException
from sqlalchemy import create_engine, select, func, text, inspect
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.main import app
from apps.api.models import Base, SKU, now, Task
from apps.api.workspace_models import Employee, ProductPolicy, Review
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplaceFact as Fact
from apps.api.autopilot_models import AutopilotPolicy as Policy, AutopilotControl as Control, AutopilotAction as Action, AutopilotEvidence as Evidence, AutopilotFinanceEntry as Entry
from apps.api.autopilot_schemas import PolicyInput, Settings, EconomicsInput, DecisionInput
from apps.api.services import autopilot as service
from apps.api.services.autopilot_readiness import minimum_price, offer_state, report
from apps.api.services.autopilot_worker import claim, execute, tick
from apps.api.connectors.autopilot import MarketplaceExecutor, ExecutionError

USER = {'id': 'head', 'tenant_id': 'one', 'roles': ['head']}


@pytest.fixture
def engine(monkeypatch):
    for key in ('AUTOPILOT_LIVE_WRITES', 'AUTOPILOT_LIVE_KINDS', 'MARKETPLACE_TENANT_ID', 'WB_API_TOKEN', 'OZON_API_KEY', 'OZON_CLIENT_ID'):
        monkeypatch.delenv(key, raising=False)
    value = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(value)
    with Session(value) as db:
        db.add(Employee(tenant_id='one', subject='head', name='Owner', roles=['head'], active=True))
        db.add(SKU(id='sku', tenant_id='one', code='SKU', name='Product', category='Food', stock=50,
                   price=100, cost=40, status='active'))
        db.add(ProductPolicy(tenant_id='one', sku_id='sku', price_floor=100, price_ceiling=500,
            min_margin_pct=20, max_price_step_pct=20, shelf_life_days=180))
        db.add(Account(id='account', tenant_id='one', provider='wb', account_key='primary', label='WB', secret_ref='env:wb'))
        db.add(Offer(id='offer', tenant_id='one', account_id='account', external_sku='42', article='SKU',
            name='Product', sku_id='sku', unit_factor=2, packaging='pack', confirmed_by='head'))
        for kind in ('prices', 'stocks', 'catalog'):
            db.add(Stream(tenant_id='one', account_id='account', kind=kind, interval_minutes=60, last_success_at=now()))
        db.add(Job(id='history', tenant_id='one', account_id='account', stream_id='sales', kind='sales',
            since=now().date()-timedelta(days=31), until=now().date(), status='done', next_attempt_at=now()))
        db.add(Fact(id='price', tenant_id='one', account_id='account', kind='prices', source_id='42',
            external_sku='42', day=now().date(), category='price', amount=100, quantity=None,
            raw={'nmID': 42, 'discount': 0, 'sizes': [{'price': 100, 'discountedPrice': 100}]}, payload_hash='p', job_id='p'))
        db.add(Fact(id='stock', tenant_id='one', account_id='account', kind='stocks', source_id='42',
            external_sku='42', day=now().date(), category='quantity', amount=None, quantity=50,
            raw={}, payload_hash='s', job_id='s'))
        db.commit()
        service.save_economics(db, USER, 'sku', 'wb', economics())
        db.commit()
    yield value
    value.dispose()


def economics(**changes):
    values = {'version': 0, 'unit_cost': '50.00', 'logistics': '10.00', 'storage': '5.00', 'fees_pct': '10',
        'ads_pct': '5', 'returns_pct': '2', 'tax_pct': '3', 'valid_from': str(now().date()-timedelta(days=1)),
        'valid_until': str(now().date()+timedelta(days=30)), 'source_ref': 'Confirmed invoice and rates'}
    return EconomicsInput.model_validate({**values, **changes})


def policy(db, kind='price', mode='observe', **settings):
    row = service.configure(db, USER, kind, 'wb', PolicyInput(version=0, mode=mode,
        settings=Settings(**settings)))
    db.commit()
    return row


def ready_action(db, kind='price'):
    row = policy(db, kind)
    row.observed_since = now()-timedelta(days=8)
    row.observation_days = [str(now().date()-timedelta(days=i)) for i in range(1, 8)]
    db.commit()
    row = service.configure(db, USER, kind, 'wb', PolicyInput(version=row.version, mode='auto', settings=Settings()))
    result = service.run(db, row)
    assert result['created'] == 1
    db.commit()
    action = db.scalar(select(Action).where(Action.policy_id == row.id))
    # The first increase is above the 5% step: explicitly approve it.
    if action.status == 'awaiting_approval':
        service.decide(db, USER, action.id, DecisionInput(version=action.version, note='Review of complete sources'), True)
        db.commit()
    return row, action


def live(monkeypatch):
    monkeypatch.setenv('AUTOPILOT_LIVE_WRITES', 'true')
    monkeypatch.setenv('AUTOPILOT_LIVE_KINDS', 'price,reply')
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', 'one')
    monkeypatch.setenv('WB_API_TOKEN', 'test-secret')


def test_exact_economics_includes_pack_returns_taxes_and_rounding():
    value = economics().model_dump(mode='json')
    assert minimum_price(value, 2, Decimal('20')) == Decimal('191.67')
    assert minimum_price(value, 1, Decimal('80')) is None
    with pytest.raises(ValueError):
        economics(unit_cost=1.25)
    with pytest.raises(ValueError):
        economics(valid_until='2000-01-01')


def test_observe_journals_once_and_never_executes(engine):
    with Session(engine) as db:
        row = policy(db)
        assert service.run(db, row)['created'] == 1
        assert service.run(db, row)['created'] == 0
        db.commit()
        action = db.scalar(select(Action))
        assert action.status == 'observed'
        assert claim(engine, action.id, now()) is None
        assert db.scalar(select(func.count()).select_from(Evidence)) == 1


def test_shadow_period_and_config_change_cannot_bypass_observation(engine):
    with Session(engine) as db:
        row = policy(db)
        with pytest.raises(HTTPException) as error:
            service.configure(db, USER, 'price', 'wb', PolicyInput(version=row.version, mode='auto', settings=Settings()))
        assert error.value.status_code == 409
        row.observed_since = now()-timedelta(days=8)
        db.commit()
        with pytest.raises(HTTPException):
            service.configure(db, USER, 'price', 'wb', PolicyInput(version=row.version, mode='auto', settings=Settings()))
        with pytest.raises(HTTPException):
            service.configure(db, USER, 'price', 'wb', PolicyInput(version=row.version, mode='auto', settings=Settings(fresh_minutes=60)))


def test_readiness_does_not_treat_missing_or_stale_stock_as_zero(engine):
    with Session(engine) as db:
        sku, account, offer = db.get(SKU, 'sku'), db.get(Account, 'account'), db.get(Offer, 'offer')
        assert offer_state(db, 'one', sku, account, offer, Settings())['price_reasons'] == []
        assert offer_state(db, 'one', sku, account, offer, Settings())['snapshot']['thresholds']['price_floor'] == '200.00'
        db.get(Fact, 'stock').updated_at = now()-timedelta(hours=3)
        db.commit()
        assert 'stocks_stale' in offer_state(db, 'one', sku, account, offer, Settings())['price_reasons']
        db.delete(db.get(Fact, 'stock'))
        db.commit()
        state = offer_state(db, 'one', sku, account, offer, Settings())
        assert state['stock'] is None and 'stock_unknown' in state['price_reasons']


def test_price_keeps_an_already_profitable_price(engine):
    with Session(engine) as db:
        fact = db.get(Fact, 'price')
        fact.amount, fact.raw = 250, {'nmID': 42, 'discount': 0, 'sizes': [{'price': 250}]}
        row = policy(db)
        service.run(db, row)
        db.commit()
        action = db.scalar(select(Action))
        assert action.reason == 'price_unchanged'
        assert action.status == 'observed'


def test_live_disabled_and_owner_revocation_block_before_sending(engine):
    with Session(engine) as db:
        _, action = ready_action(db)
        identity = action.id
    assert claim(engine, identity, now()) is None
    with Session(engine) as db:
        assert db.get(Action, identity).reason == 'live_executor_disabled'
        employee = db.scalar(select(Employee))
        employee.active = False
        action = db.get(Action, identity)
        action.status = 'queued'
        db.commit()
    assert claim(engine, identity, now()) is None
    with Session(engine) as db:
        assert db.get(Action, identity).reason == 'authority_revoked'


def test_source_change_invalidates_an_approved_decision(engine, monkeypatch):
    live(monkeypatch)
    with Session(engine) as db:
        _, action = ready_action(db)
        identity = action.id
        db.get(Offer, 'offer').unit_factor = 3
        db.commit()
    assert claim(engine, identity, now()) is None
    with Session(engine) as db:
        assert db.get(Action, identity).status == 'superseded'


def test_timeout_is_reconciled_without_second_write(engine, monkeypatch):
    live(monkeypatch)
    with Session(engine) as db:
        _, action = ready_action(db)
        identity, desired = action.id, action.payload['price']
    calls = []
    def handle(request):
        calls.append(request.method)
        if request.method == 'POST':
            raise httpx.ReadTimeout('private source text', request=request)
        current = desired if 'POST' in calls else '100'
        return httpx.Response(200, json={'data': {'listGoods': [{'nmID': 42, 'discount': 0, 'sizes': [{'price': current}]}]}})
    factory = lambda provider, kind, tenant: MarketplaceExecutor(provider, kind, tenant, transport=httpx.MockTransport(handle))
    job = claim(engine, identity, now())
    assert job
    execute(engine, job, factory)
    with Session(engine) as db:
        action = db.get(Action, identity)
        assert action.status == 'uncertain' and action.submitted_at is not None
        assert 'private' not in str(action.result)
        action.next_attempt_at = now()-timedelta(seconds=1)
        db.get(Account, 'account').next_request_at = now()-timedelta(seconds=1)
        db.commit()
    job = claim(engine, identity, now())
    execute(engine, job, factory)
    with Session(engine) as db:
        assert db.get(Action, identity).status == 'succeeded'
    assert calls.count('POST') == 1


def test_fenced_old_worker_cannot_overwrite_new_attempt(engine, monkeypatch):
    live(monkeypatch)
    with Session(engine) as db:
        _, action = ready_action(db)
        identity = action.id
    old = claim(engine, identity, now())
    with Session(engine) as db:
        db.get(Action, identity).lease_until = now()-timedelta(seconds=1)
        db.get(Account, 'account').next_request_at = now()-timedelta(seconds=1)
        db.commit()
    fresh = claim(engine, identity, now())
    assert old['token'] != fresh['token']
    from apps.api.services.autopilot_worker import persist
    assert not persist(engine, old, state='succeeded', reason='stale_attempt')


def test_tenant_isolation_and_pagination_include_unmapped_skus(engine):
    with Session(engine) as db:
        for i in range(27):
            db.add(SKU(tenant_id='one', code='X'+str(i), name='Unmapped', category='Food', stock=0, price=0, cost=0, status='active'))
        db.add(SKU(tenant_id='foreign', code='Secret', name='Secret', category='Food', stock=0, price=0, cost=0, status='active'))
        db.commit()
        first = report(db, 'one')
        second = report(db, 'one', offset=25)
        assert first['pagination']['total'] == 28
        assert len(first['items']) == 25 and len(second['items']) == 3
        assert all(i['name'] != 'Secret' for i in first['items'] + second['items'])


def test_safety_reviews_and_fabricated_custom_claims_never_queue(engine):
    from apps.api.services.review_replies_v2 import factual_reply, DEFAULTS
    assert not factual_reply('Мы передали информацию на склад и вернули деньги')
    assert factual_reply('Спасибо за отзыв!')
    assert all(factual_reply(text) for _, _, text in DEFAULTS)
    with Session(engine) as db:
        db.add(Review(tenant_id='one', source_id='r', channel='WB', sku_id='sku', text='Плохое качество', rating=1, safety_flag=True))
        row = policy(db, 'reply')
        service.run(db, row)
        db.commit()
        action = db.scalar(select(Action))
        assert action.status == 'blocked' and action.reason == 'safety_review'


def test_financial_classification_revision_excludes_old_entries(engine):
    from apps.api.services.autopilot_finance import report as ledger
    with Session(engine) as db:
        db.add(Fact(id='finance', tenant_id='one', account_id='account', kind='finance', source_id='f',
            external_sku='42', day=now().date(), category='fee', amount=Decimal('-10.11'), raw={}, payload_hash='v1', job_id='f'))
        row = policy(db, 'finance', mode='approval', finance_map={'fee': 'commission'})
        service.run(db, row)
        db.commit()
        action = db.scalar(select(Action))
        service.decide(db, USER, action.id, DecisionInput(version=action.version, note='Checked source'), True)
        db.commit()
        identity = action.id
    claim(engine, identity, now())
    with Session(engine) as db:
        assert ledger(db, 'one', now().date(), now().date())['articles']['commission'] == '-10.11'
        row = db.scalar(select(Policy).where(Policy.kind == 'finance'))
        service.configure(db, USER, 'finance', 'wb', PolicyInput(version=row.version, mode='disabled',
            settings=Settings.model_validate(row.settings)))
        db.commit()
        assert ledger(db, 'one', now().date(), now().date())['articles']['commission'] == '-10.11'
        fact = db.get(Fact, 'finance')
        fact.revision += 1
        fact.amount = Decimal('-12.12')
        db.commit()
        result = ledger(db, 'one', now().date(), now().date())
        assert result['unclassified'] == 1 and result['articles'] == {} and result['profit'] is None


def test_append_only_evidence_rejects_raw_sql(engine):
    with Session(engine) as db:
        row = policy(db)
        service.run(db, row)
        db.commit()
    with engine.begin() as conn:
        with pytest.raises(Exception, match='append-only'):
            conn.execute(text("UPDATE autopilot_evidence SET actor='forged'"))


def test_shared_daily_budget_reserves_atomically_across_policies(engine):
    from apps.api.services.autopilot_worker import reserve
    with Session(engine) as db:
        row = policy(db, 'purchase', mode='approval', daily_budget='100')
        control = db.scalar(select(Control))
        control.daily_budget = Decimal('100')
        def action(key):
            return Action(tenant_id='one', policy_id=row.id, policy_version=row.version, kind='purchase', provider='wb',
                target_ref=key, title='Order', status='queued', reason='ready', source_hash='h', source_snapshot={}, payload={},
                request_key=key, result={'requested_budget': '60'}, next_attempt_at=now())
        a, b = action('a'), action('b')
        db.add_all([a, b]); db.flush()
        assert reserve(db, row, a, control, now())
        db.flush()
        assert not reserve(db, row, b, control, now())
        assert b.reason == 'daily_budget_exceeded'


def test_migration_matches_metadata_and_protects_populated_downgrade(tmp_path):
    from apps.api.database import migrate
    from alembic.config import Config
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from pathlib import Path
    value = create_engine('sqlite:///' + str(tmp_path / 'migration.db'))
    migrate(value)
    with value.connect() as conn:
        from alembic.script import ScriptDirectory
        assert conn.execute(text('SELECT version_num FROM alembic_version')).scalar() == ScriptDirectory.from_config(Config('alembic.ini')).get_current_head()
        diffs = compare_metadata(MigrationContext.configure(conn, opts={'compare_type': True}), Base.metadata)
        assert diffs == []
    with Session(value) as db:
        db.add(Control(tenant_id='one', paused=True, daily_budget=0))
        db.commit()
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    with value.begin() as conn:
        config.attributes['connection'] = conn
        with pytest.raises(RuntimeError, match='contains decisions'):
            command.downgrade(config, 'a1e7d9c5b4f3')
    value.dispose()


def test_raw_ozon_operation_is_classified_into_all_components(engine):
    from apps.api.services.autopilot_finance import report as ledger
    with Session(engine) as db:
        db.add(Account(id='ozon', tenant_id='one', provider='ozon', account_key='ozon', label='Ozon', secret_ref='env:ozon'))
        db.add(Fact(id='raw-ozon', tenant_id='one', account_id='ozon', kind='finance', source_id='ozon-row', external_sku='',
            day=now().date(), category='unclassified', amount=None, payload_hash='raw-hash', job_id='f', raw={
                'total_amount': {'amount': '87.00', 'currency': 'RUB'}, 'posting': {'products': [{'sku': 42, 'quantity': 1,
                    'commission': {'sale_amount': {'amount': '100.00'}, 'sale_commission': {'amount': '-10.00'}},
                    'delivery': {'services': [{'type_id': 2, 'accrued': {'amount': '-3.00'}}]}}]}}))
        row = service.configure(db, USER, 'finance', 'ozon', PolicyInput(version=0, mode='approval',
            settings=Settings(finance_map={'revenue': 'revenue', 'commission': 'commission', 'logistics': 'logistics'})))
        db.commit()
        service.run(db, row)
        db.commit()
        action = db.scalar(select(Action).where(Action.policy_id == row.id))
        assert len(action.payload['entries']) == 3
        service.decide(db, USER, action.id, DecisionInput(version=action.version, note='Confirmed operation components'), True)
        db.commit()
        identity = action.id
    claim(engine, identity, now())
    with Session(engine) as db:
        result = ledger(db, 'one', now().date(), now().date())
        assert result['known_net'] == '87.00'
        assert db.scalar(select(func.count()).select_from(Entry)) == 3


def test_purchase_creates_one_order_without_claiming_supplier_delivery(engine):
    from apps.api.workspace_models import Supplier, Quote, PurchaseOrder
    from apps.api.food_models import FoodSpecification
    from apps.api.supplier_sku_models import SupplierSKUCondition
    with Session(engine) as db:
        db.get(SKU, 'sku').stock = 0
        db.add(FoodSpecification(tenant_id='one', sku_id='sku', facts_confirmed=True, shelf_life_days=180))
        db.get(Fact, 'stock').quantity = 0
        db.add(Supplier(id='supplier', tenant_id='one', name='Approved supplier', country='RU', language='ru',
            status='active', lead_days=10, moq=10, pack_size=2))
        db.add(SupplierSKUCondition(id='binding', tenant_id='one', sku_id='sku', supplier_id='supplier',
            version=1, sku_version=1, supplier_version=1, assignment='primary', state='active', lead_days=10,
            moq=10, pack_units=2, conditions='Confirmed terms', source_ref='Contract', effective_on=now().date(),
            head_hash='h', created_at=now(), updated_at=now()))
        db.add(Quote(tenant_id='one', sku_id='sku', supplier_id='supplier', quantity=56, unit_price=20,
            shipping=0, duties=0, tax=0, certification=0, currency='RUB', exchange_rate=1,
            rate_date=now().date(), source='Confirmed quotation'))
        db.add(Fact(tenant_id='one', account_id='account', kind='sales', source_id='sale', external_sku='42',
            day=now().date()-timedelta(days=1), category='sale', amount=2800, quantity=28,
            raw={'warehouseType': 'Склад WB'}, payload_hash='sold', job_id='history'))
        db.add(Fact(tenant_id='one', account_id='account', kind='sales', source_id='fbs-sale', external_sku='42',
            day=now().date()-timedelta(days=1), category='sale', amount=100000, quantity=1000,
            raw={'warehouseType': 'Склад продавца'}, payload_hash='fbs-sold', job_id='history'))
        row = policy(db, 'purchase', mode='approval', daily_budget='2000')
        db.scalar(select(Control)).daily_budget = 2500
        service.run(db, row)
        db.commit()
        action = db.scalar(select(Action).where(Action.policy_id == row.id))
        assert action.payload['quantity'] == 56, action.reason
        service.decide(db, USER, action.id, DecisionInput(version=action.version, note='Purchase reviewed'), True)
        db.commit()
        identity = action.id
    claim(engine, identity, now())
    claim(engine, identity, now())
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PurchaseOrder)) == 1
        action = db.get(Action, identity)
        assert action.status == 'succeeded' and action.result['supplier_notified'] is False


def test_resolved_mapping_retires_the_previous_blocked_target(engine):
    with Session(engine) as db:
        db.get(Offer, 'offer').sku_id = None
        row = policy(db)
        service.run(db, row)
        db.commit()
        old = db.scalar(select(Action))
        assert old.status == 'blocked'
        db.get(Offer, 'offer').sku_id = 'sku'
        service.run(db, row)
        db.commit()
        db.refresh(old)
        assert old.status == 'superseded'


def test_reply_revalidation_reaches_beyond_the_first_hundred_open_reviews(engine):
    from apps.api.services.autopilot_worker import current_proposal
    with Session(engine) as db:
        for i in range(101):
            identity = f'r{i:03}'
            db.add(Review(id=identity, tenant_id='one', source_id=identity, channel='WB', sku_id='sku',
                text='Спасибо, вкусно', rating=5, safety_flag=False))
            db.add(Fact(tenant_id='one', account_id='account', kind='reviews', source_id=identity,
                external_sku='42', day=now().date(), category='review', amount=None, quantity=5,
                raw={}, payload_hash=identity, job_id='reviews'))
        row = policy(db, 'reply', mode='approval')
        assert service.run(db, row)['has_more']
        assert not service.run(db, row)['has_more']
        db.commit()
        action = db.scalar(select(Action).where(Action.target_ref == 'r100'))
        assert current_proposal(db, row, action, now())


def test_draft_purchase_blocks_a_second_order_until_the_first_is_decided(engine):
    from apps.api.workspace_models import PurchaseOrder
    with Session(engine) as db:
        db.add(PurchaseOrder(tenant_id='one', sku_id='sku', supplier_id='supplier', quantity=10,
            unit_cost=10, expected_on=now().date(), status='draft'))
        row = policy(db, 'purchase')
        service.run(db, row)
        db.commit()
        assert db.scalar(select(Action)).reason == 'purchase_approval_pending'
        assert db.scalar(select(func.count()).select_from(PurchaseOrder)) == 1


def test_wb_return_reduces_revenue_and_reverses_commission():
    from types import SimpleNamespace
    from apps.api.services.autopilot_finance import components
    fact = SimpleNamespace(amount=None, external_sku='42', raw={
        'currency': 'RUB', 'sellerOperName': 'Возврат', 'docTypeName': 'Возврат',
        'quantity': 1, 'retailPriceWithDisc': '100.00', 'forPay': '90.00'})
    rows = components(fact, 'wb')
    assert rows[0][-1] == Decimal('-100.00')
    assert rows[1][-1] == Decimal('10.00')
    fact.raw['currency'] = 'USD'
    assert components(fact, 'wb') == []


def test_content_requires_food_facts_and_new_approval_after_sources_change(engine):
    from apps.api.workspace_models import ContentCard, QualityDocument
    from apps.api.food_models import FoodSpecification
    with Session(engine) as db:
        row = policy(db, 'content')
        card = ContentCard(tenant_id='one', sku_id='sku', channel='WB', title='Approved', description='Description',
            facts={}, status='approved', approved_by='head')
        db.add(card)
        db.commit()
        service.run(db, row)
        db.commit()
        assert db.scalar(select(Action).where(Action.status == 'blocked')).reason == 'food_facts_unconfirmed'
        db.add(FoodSpecification(tenant_id='one', sku_id='sku', facts_confirmed=True))
        db.add(QualityDocument(tenant_id='one', sku_id='sku', kind='declaration', number='DOC',
            valid_from=now().date()-timedelta(days=1), valid_until=now().date()+timedelta(days=30), file_ref='registered-document'))
        db.commit()
        service.run(db, row)
        db.commit()
        assert db.scalar(select(Action).where(Action.status == 'blocked')).reason == 'content_sources_newer_than_approval'


def test_domain_permission_revoked_after_preflight_prevents_submission(engine, monkeypatch):
    from apps.api.services import autopilot_worker as worker
    live(monkeypatch)
    allowed = [True]
    original = worker.can_operate
    monkeypatch.setattr(worker, 'can_operate', lambda user, kind: allowed[0] and original(user, kind))
    with Session(engine) as db:
        _, action = ready_action(db)
        identity = action.id
    job = claim(engine, identity, now())
    calls = []
    def handle(request):
        calls.append(request.method)
        allowed[0] = False
        return httpx.Response(200, json={'data': {'listGoods': [{'nmID': 42, 'discount': 0, 'sizes': [{'price': 100}]}]}})
    factory = lambda provider, kind, tenant: MarketplaceExecutor(provider, kind, tenant, transport=httpx.MockTransport(handle))
    execute(engine, job, factory)
    with Session(engine) as db:
        action = db.get(Action, identity)
        assert action.status == 'blocked' and action.submitted_at is None
    assert calls == ['GET']


def test_shipment_creates_one_plan_and_assigns_booking_to_logistician(engine):
    from apps.api.workspace_models import Supplier, PurchaseOrder, Receipt
    from apps.api.supplier_sku_models import SupplierSKUCondition
    from apps.api.food_models import FoodSpecification
    from apps.api.shipment_models import ShipmentPlan
    with Session(engine) as db:
        db.get(SKU, 'sku').stock = 100
        db.get(Fact, 'stock').quantity = 0
        db.add(FoodSpecification(tenant_id='one', sku_id='sku', facts_confirmed=True, shelf_life_days=180))
        db.add(Supplier(id='supplier', tenant_id='one', name='Approved supplier', country='RU', language='ru',
            status='active', lead_days=10, moq=10, pack_size=2))
        db.add(SupplierSKUCondition(id='binding', tenant_id='one', sku_id='sku', supplier_id='supplier',
            version=1, sku_version=1, supplier_version=1, assignment='primary', state='active', lead_days=10,
            moq=10, pack_units=2, conditions='Confirmed terms', source_ref='Contract', effective_on=now().date(),
            head_hash='h', created_at=now(), updated_at=now()))
        db.add(PurchaseOrder(id='received', tenant_id='one', sku_id='sku', supplier_id='supplier', quantity=100,
            unit_cost=20, expected_on=now().date(), status='received'))
        db.add(Receipt(tenant_id='one', order_id='received', remaining=100, received=100, defective=0,
            expires_on=now().date()+timedelta(days=90), lot='LOT', note='Confirmed receipt'))
        db.add(Fact(tenant_id='one', account_id='account', kind='sales', source_id='shipment-sales', external_sku='42',
            day=now().date()-timedelta(days=1), category='sale', amount=2800, quantity=28,
            raw={'warehouseType': 'Склад WB'}, payload_hash='sold', job_id='history'))
        row = policy(db, 'shipment', mode='approval', origin_label='Свой склад', destination_label='Склад WB')
        service.run(db, row)
        db.commit()
        action = db.scalar(select(Action).where(Action.policy_id == row.id))
        assert action.payload['quantity'] == 56, action.reason
        service.decide(db, USER, action.id, DecisionInput(version=action.version, note='Shipment plan checked'), True)
        db.commit()
        identity = action.id
    claim(engine, identity, now())
    claim(engine, identity, now())
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ShipmentPlan)) == 1
        action = db.get(Action, identity)
        assert action.status == 'succeeded' and action.result['marketplace_slot_booked'] is False
        task = db.get(Task, action.result['slot_task_id'])
        assert task.role == 'logistician' and task.object_ref == action.result['plan_id']


@pytest.mark.parametrize('raw', [
    {'sellerOperName': 'Продажа', 'docTypeName': 'Продажа', 'quantity': 2,
     'retailPriceWithDisc': '100', 'forPay': '150', 'acquiringFee': '5', 'deliveryService': '10'},
    {'sellerOperName': 'Возврат', 'docTypeName': 'Возврат', 'quantity': 1,
     'retailPriceWithDisc': '100', 'forPay': '80', 'acquiringFee': '3'},
    {'sellerOperName': 'Компенсация', 'forPay': '30', 'additionalPayment': '2'},
    {'sellerOperName': 'Возмещение перевозки', 'rebillLogisticCost': '100'},
    {'paidAcceptance': '10', 'paidStorage': '4', 'deduction': '-2'},
])
def test_wb_classification_uses_shared_payout(raw):
    from types import SimpleNamespace
    from apps.api.services.autopilot_finance import components
    from apps.api.services.wb_finance_math import split
    from apps.api.services.money_v2 import wb_operations
    raw = {**raw, 'currency': 'RUB', 'nmId': 42}
    parts = components(SimpleNamespace(amount=None, external_sku='42', raw=raw), 'wb')
    assert sum((part[-1] for part in parts), Decimal(0)) == split(raw)['payout'] == wb_operations(raw)[0]
    assert all(key.startswith('wb2:') and category.startswith('wb:v2:') for key, _, category, _ in parts)


@pytest.mark.parametrize('extra', [{'currency': 'USD'}, {'installmentCofinancingAmount': '1'},
    {'paymentSchedule': '1'}, {'forPay': True}, {'forPay': 'NaN'}, {'forPay': '0.001'}])
def test_wb_classification_blocks_unverified_contract(extra):
    from types import SimpleNamespace
    from apps.api.services.autopilot_finance import components
    raw = {'currency': 'RUB', 'sellerOperName': 'Продажа', 'docTypeName': 'Продажа',
           'quantity': 1, 'retailPriceWithDisc': '100', 'forPay': '80', **extra}
    assert components(SimpleNamespace(amount=None, external_sku='42', raw=raw), 'wb') == []


def test_wb_legacy_entries_are_preserved_but_excluded_from_current_totals(engine):
    from apps.api.autopilot_models import AutopilotFinanceEntry
    from apps.api.services import autopilot_finance as finance
    with Session(engine) as db:
        row = policy(db, 'finance', finance_map={'wb:v2:revenue': 'revenue', 'wb:v2:commission': 'commission'})
        fact = Fact(id='raw-wb', tenant_id='one', account_id='account', kind='finance', source_id='raw-wb', category='settlement',
            external_sku='42', day=now().date(), amount=None, raw={'nmId': 42, 'currency': 'RUB',
            'sellerOperName': 'Продажа', 'docTypeName': 'Продажа', 'quantity': 1,
            'retailPriceWithDisc': '100', 'forPay': '80'}, payload_hash='new', job_id='f')
        db.add(fact); db.flush()
        db.add(AutopilotFinanceEntry(tenant_id='one', fact_id=fact.id, fact_revision=fact.revision,
            policy_id=row.id, policy_version=row.configuration_version, component_key='retailAmount',
            account_id='account', day=fact.day, article='revenue', amount=Decimal('999'), source_hash='old'))
        db.commit()
        result = finance.report(db, 'one', fact.day, fact.day)
        assert result['known_net'] == '0' and result['unclassified'] == 1
        service.run(db, row); db.commit()
        action = db.scalar(select(Action).where(Action.kind == 'finance'))
        assert action.source_snapshot['math_version'] == finance.WB_MATH_VERSION
        assert finance.apply(db, action)['entries'] == 2
        db.commit()
        result = finance.report(db, 'one', fact.day, fact.day)
        assert Decimal(result['known_net']) == 80 and result['unclassified'] == 0
        assert db.scalar(select(func.count()).select_from(AutopilotFinanceEntry)) == 3
        assert finance.apply(db, action)['entries'] == 2
        assert db.scalar(select(func.count()).select_from(AutopilotFinanceEntry)) == 3


def test_batch_readiness_preserves_single_offer_sources_and_bounded_query_count(engine):
    from sqlalchemy import event
    from apps.api.services.autopilot_readiness import load_page
    at = now()
    with Session(engine) as db:
        sku, account, offer = db.get(SKU, 'sku'), db.get(Account, 'account'), db.get(Offer, 'offer')
        settings = Settings()
        individual = offer_state(db, 'one', sku, account, offer, settings, at)
        page = load_page(db, 'one', [sku], [account], [settings], at)
        assert offer_state(db, 'one', sku, account, offer, settings, at, page=page) == individual
        # Tenant scoping also applies when the IDs happen to be known.
        other = load_page(db, 'two', [sku], [account], [settings], at)
        assert not other['offers'] and not other['facts'] and not other['economics']
        for i in range(1, 30):
            db.add(SKU(id=f'batch-{i}', tenant_id='one', code=f'B{i:03}', name='Batch', category='Food',
                stock=0, price=1, cost=0, status='active'))
        db.commit()
        queries = []
        def record(_conn, _cursor, statement, *_args):
            if statement.lstrip().upper().startswith('SELECT'): queries.append(statement)
        event.listen(engine, 'before_cursor_execute', record)
        try:
            first = report(db, 'one', limit=1)
            small = len(queries); queries.clear()
            whole = report(db, 'one', limit=100)
            assert len(queries) == small <= 17
            assert len(whole['items']) == 30 and len(first['items']) == 1
        finally:
            event.remove(engine, 'before_cursor_execute', record)
