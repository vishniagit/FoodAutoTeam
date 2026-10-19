from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from test_postgres import postgres
from apps.api.models import now
from apps.api.autopilot_models import AutopilotControl as Control, AutopilotPolicy as Policy, AutopilotAction as Action, AutopilotEvidence as Evidence
from apps.api.autopilot_schemas import Settings
from apps.api.services.autopilot_worker import reserve


def test_shared_budget_concurrent_reservations_and_append_only_evidence(postgres):
    with Session(postgres) as db:
        db.add(Control(tenant_id='one', paused=False, daily_budget=100))
        policy = Policy(id='policy', tenant_id='one', kind='purchase', provider='wb', creator='head',
            actor_roles=['head'], mode='auto', settings=Settings(daily_budget='100').model_dump(mode='json'), observed_since=now())
        db.add(policy)
        for key in ('first', 'second'):
            db.add(Action(id=key, tenant_id='one', policy_id='policy', policy_version=1, kind='purchase', provider='wb',
                target_ref=key, title='Order', status='queued', reason='ready', source_hash='h', source_snapshot={},
                payload={}, request_key=key, result={'requested_budget': '60'}, next_attempt_at=now()))
        db.commit()
    def attempt(identity):
        with Session(postgres) as db:
            db.execute(text("SET LOCAL statement_timeout='10s'"))
            control = db.scalar(select(Control).where(Control.tenant_id == 'one').with_for_update())
            policy = db.scalar(select(Policy).where(Policy.id == 'policy').with_for_update())
            action = db.scalar(select(Action).where(Action.id == identity).with_for_update())
            result = reserve(db, policy, action, control, now())
            db.commit()
            return result
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ('first', 'second')))
    assert sum(results) == 1
    with Session(postgres) as db:
        assert db.scalar(select(func.sum(Action.reserved_amount))) == Decimal('60.00')
        assert db.scalar(select(func.count()).select_from(Evidence)) == 2
    import pytest
    with pytest.raises(Exception, match='append-only'):
        with postgres.begin() as conn:
            conn.execute(text("UPDATE autopilot_evidence SET actor='forged'"))


def test_fbw_fbo_demand_excludes_fbs_with_native_json_filters(postgres):
    from datetime import timedelta
    from apps.api.models import SKU
    from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact
    from apps.api.services.autopilot_readiness import offer_state
    with Session(postgres) as db:
        sku = SKU(id='sku', tenant_id='one', code='SKU', name='Product', category='Food', stock=0, price=0, cost=0, status='active')
        account = Account(id='account', tenant_id='one', provider='ozon', account_key='seller', label='Ozon', secret_ref='env:ozon')
        offer = Offer(tenant_id='one', account_id='account', external_sku='42', article='SKU', name='Product',
            sku_id='sku', unit_factor=1, packaging='single', confirmed_by='head')
        db.add_all([sku, account, offer])
        for identity, schema, quantity in (('fbo', 'FBO', 28), ('fbs', 'fbs', 1000), ('unknown', '', 1000)):
            db.add(Fact(tenant_id='one', account_id='account', kind='sales', source_id=identity, external_sku='42',
                day=now().date()-timedelta(days=1), category='sale', amount=100, quantity=quantity,
                raw={'posting': {'delivery_schema': schema}}, payload_hash=identity, job_id='synthetic'))
        db.commit()
        state = offer_state(db, 'one', sku, account, offer, Settings())
        assert state['daily'] == '1.000000'
