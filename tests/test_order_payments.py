"""Standalone v51 internal readiness, partial manual facts and cash linkage."""
from datetime import datetime,timezone,date,timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,func,update,event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base
from apps.api.workspace_models import PurchaseOrder,CashEntry
from apps.api.order_payment_models import PaymentBase,OrderPaymentPlan as Plan,OrderPaymentStage as Stage,OrderPaymentEvidence as Evidence
from apps.api.services import order_payments as service
from apps.api.domains import order_payments as domain,paged_lists

AT=datetime(2026,10,6,12,tzinfo=timezone.utc)

def base(version=0,**changes):return {'version':version,'order_version':1,'idempotency_key':str(uuid4()),'source_ref':'Register 12','source_note':'Manually declared terms',**changes}
def terms(version=0,**changes):return base(version,**{'stages':[{'stage_id':'advance','label':'Advance payment','due_on':'2026-10-10','amount':'50.01'},{'stage_id':'balance','label':'Balance payment','due_on':'2026-10-20','amount':'50.01'}],**changes})

@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT);monkeypatch.setattr(paged_lists,'now',lambda:AT)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    PurchaseOrder.__table__.create(engine);CashEntry.__table__.create(engine);[model.__table__.create(engine) for model in (Plan,Stage,Evidence)]
    actor={'id':'head','tenant_id':'one','roles':['head'],'demo':True}
    with Session(engine) as db:
        for identity,tenant in [('order','one'),('foreign','other')]:db.add(PurchaseOrder(id=identity,tenant_id=tenant,supplier_id='supplier',sku_id='sku',quantity=2,unit_cost=Decimal('50.01'),expected_on=date(2026,10,20),status='approved',approved_by='registered-head',version=1))
        db.add(CashEntry(id='cash',tenant_id='one',day=date(2026,10,10),label='Declared same obligation',amount=Decimal('-50.01'),actual=False,created_at=AT));db.add(CashEntry(id='cash-foreign',tenant_id='other',day=date(2026,10,10),label='Foreign',amount=Decimal('-50.01'),actual=False,created_at=AT));db.commit()
    application=FastAPI();application.state.engine=engine;application.include_router(domain.router);application.dependency_overrides[security.actor]=lambda:actor
    with TestClient(application) as client:yield client,engine,actor
    engine.dispose()

def create(client,body=None):
    result=client.put('/order-payments/orders/order/terms',json=body or terms());assert result.status_code==200,result.text;return result.json()
def ready(client,body=None):
    created=create(client,body);result=client.post('/order-payments/orders/order/confirm',json=base(1));assert result.status_code==200,result.text;return created,result.json()
def current(client):return client.get('/order-payments/orders/order').json()['plan']

def test_shared_metadata_preserves_order_and_cash_sources(app):
    client,engine,_=app;assert PaymentBase is Base
    with Session(engine) as db:old=(db.get(PurchaseOrder,'order').version,db.get(PurchaseOrder,'order').updated_at)
    created,confirmed=ready(client);assert created['snapshot']['plan']['status']=='draft' and confirmed['snapshot']['plan']['status']=='ready'
    report=current(client);assert report['total']=='100.02' and report['paid']=='0.00' and report['internal_readiness_only'] and not report['bank_execution'] and not report['company_approval']
    with Session(engine) as db:assert (db.get(PurchaseOrder,'order').version,db.get(PurchaseOrder,'order').updated_at)==old and db.get(CashEntry,'cash').amount==Decimal('-50.01')

@pytest.mark.parametrize('role',['head','admin','buyer','finance','logistician','designer','marketplace_manager','product_manager','analyst','viewer'])
def test_role_matrix_read_proposal_finance_confirmation(app,role):
    client,_,actor=app;actor['roles']=[role];rights=security.permissions(actor)
    allowed='finance.read' in rights or role=='buyer'
    assert client.get('/order-payments/orders/order').status_code==(200 if allowed else 403)
    response=client.put('/order-payments/orders/order/terms',json=terms())
    assert response.status_code==(200 if rights&{'procurement.order.write','finance.write'} else 403)
    actor['roles']=['head']
    if response.status_code!=200:create(client)
    actor['roles']=[role]
    assert client.post('/order-payments/orders/order/confirm',json=base(1)).status_code==(200 if 'finance.write' in rights else 403)

@pytest.mark.parametrize('changes',[{'version':True},{'order_version':False},{'stages':[]},{'stages':[{'stage_id':'x','label':'Valid','due_on':'2026-10-10','amount':0.1}]},{'bank_execute':True},{'source_ref':'https://example.test/?token=abc'}])
def test_strict_invalid_inputs_have_no_partial_business_facts(app,changes):
    client,engine,_=app;body=terms();body.update(changes);assert client.put('/order-payments/orders/order/terms',json=body).status_code==422
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Plan))==0

def test_totals_stage_identity_and_draft_order_constraints(app):
    client,engine,_=app;body=terms();body['stages'][1]['amount']='50.00';assert client.put('/order-payments/orders/order/terms',json=body).status_code==422
    body=terms();body['stages'][1]['stage_id']='advance';assert client.put('/order-payments/orders/order/terms',json=body).status_code==422
    with engine.begin() as connection:connection.execute(update(PurchaseOrder).where(PurchaseOrder.id=='order').values(status='draft'))
    assert client.put('/order-payments/orders/order/terms',json=terms()).status_code==422
    assert client.get('/order-payments/orders/missing').status_code==404
    assert client.get('/order-payments/orders/foreign').status_code==404

def test_partial_payment_exact_uuid_replay_stale_source_and_overpayment(app):
    client,engine,_=app;ready(client);body=base(2,stage_id='advance',amount='30.00',paid_on='2026-10-06')
    first=client.post('/order-payments/orders/order/payments',json=body);assert first.status_code==200,first.text
    assert current(client)['stages'][0]['paid']=='30.00' and current(client)['stages'][0]['remaining']=='20.01'
    second=client.post('/order-payments/orders/order/payments',json=body);assert second.json()['unchanged'] and second.json()['id']==first.json()['id']
    assert client.post('/order-payments/orders/order/payments',json={**body,'amount':'31.00'}).status_code==409
    assert client.post('/order-payments/orders/order/payments',json=base(3,stage_id='advance',amount='20.02',paid_on='2026-10-06')).status_code==422
    assert client.post('/order-payments/orders/order/payments',json=base(3,stage_id='advance',amount='1.00',paid_on='2026-10-07')).status_code==422
    with engine.begin() as connection:connection.execute(update(PurchaseOrder).where(PurchaseOrder.id=='order').values(version=2))
    replay=client.post('/order-payments/orders/order/payments',json=body);assert replay.status_code==200 and replay.json()['unchanged'] and not replay.json()['source_current']
    assert client.post('/order-payments/orders/order/payments',json=base(3,order_version=2,stage_id='advance',amount='1.00',paid_on='2026-10-06')).status_code==409
    assert current(client)['paid']=='30.00'

def test_declared_cash_link_replaces_manual_gross_with_remaining_and_preserves_cash(app):
    client,engine,_=app;body=terms();body['stages'][0]['cash_entry_id']='cash';body['stages'][0]['cash_source_hash']=service.digest({'id':'cash','day':'2026-10-10','amount':'-50.01','label':'Declared same obligation','actual':False});ready(client,body)
    before=client.get('/order-payments/calendar',params={'start':'2026-10-05','opening':'100.02'}).json()
    assert before['suppressed_declared_manual_entries']==1 and before['weeks'][0]['movement']=='-50.01'
    paid=client.post('/order-payments/orders/order/payments',json=base(2,stage_id='advance',amount='30.00',paid_on='2026-10-06'));assert paid.status_code==200,paid.text
    after=client.get('/order-payments/calendar',params={'start':'2026-10-05'}).json();assert after['weeks'][0]['movement']=='-20.01' and after['weeks'][0]['balance'] is None and after['balance_missing_reason']=='opening_balance_not_supplied'
    with Session(engine) as db:assert db.get(CashEntry,'cash').amount==Decimal('-50.01')
    with engine.begin() as connection:connection.execute(update(CashEntry).where(CashEntry.id=='cash').values(amount=Decimal('-49.00')))
    changed=client.get('/order-payments/calendar',params={'start':'2026-10-05','opening':'100.00'}).json();assert not changed['complete'] and changed['weeks'][0]['balance'] is None and changed['source_warnings'][0]['reason']=='stale_declared_cash_link'

def test_unlinked_manual_doublecount_disclosure_unknown_balance_and_stale_plan(app):
    client,engine,_=app;ready(client)
    response=client.get('/order-payments/calendar',params={'start':'2026-10-05'});data=response.json();assert data['weeks'][0]['movement']=='-100.02' and data['weeks'][0]['gap'] is None and data['limitations']
    assert client.get('/order-payments/calendar',params={'start':'2026-10-06'}).status_code==422
    with engine.begin() as connection:connection.execute(update(PurchaseOrder).where(PurchaseOrder.id=='order').values(version=2))
    data=client.get('/order-payments/calendar',params={'start':'2026-10-05','opening':'100.00'}).json();assert not data['complete'] and data['balance_missing_reason']=='incomplete_sources'

@pytest.mark.parametrize('cash_id',['cash-foreign','missing'])
def test_foreign_cash_link_denied_and_no_plan_left(app,cash_id):
    client,engine,_=app;body=terms();body['stages'][0]['cash_entry_id']=cash_id;body['stages'][0]['cash_source_hash']=service.digest({'id':'cash','day':'2026-10-10','amount':'-50.01','label':'Declared same obligation','actual':False})
    assert client.put('/order-payments/orders/order/terms',json=body).status_code==404
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Plan))==0

def test_history_metadata_no_raw_snapshot_actor_refs_and_exact_tenant_acl(app):
    client,engine,actor=app;created,_=ready(client);sql=[]
    def observe(_c,_cu,statement,_p,_ctx,_m):sql.append(statement)
    event.listen(engine,'before_cursor_execute',observe)
    try:result=client.get('/order-payments/plans/'+created['plan_id']+'/history').json()
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert len(result['items'])==2 and all('snapshot' not in item for item in result['items']) and all('order_payment_evidence.snapshot' not in s.lower() for s in sql)
    exact=client.get('/order-payments/evidence/'+created['id']).json();assert exact['immutable'] and 'actor_hash' not in str(exact)
    actor['tenant_id']='other';assert client.get('/order-payments/evidence/'+created['id']).status_code==404

def test_failed_evidence_flush_rolls_back_terms_and_parent(app,monkeypatch):
    client,engine,actor=app
    with Session(engine) as db:
        old=db.get(PurchaseOrder,'order').updated_at;real=db.flush
        def failed(*args,**kwargs):
            if any(isinstance(row,Evidence) for row in db.new):raise RuntimeError('synthetic flush failure')
            return real(*args,**kwargs)
        monkeypatch.setattr(db,'flush',failed)
        with pytest.raises(RuntimeError):service.save(db,actor,'order',service.TermsInput(**terms()),'terms')
        db.rollback();monkeypatch.setattr(db,'flush',real)
        assert db.scalar(select(func.count()).select_from(Plan))==0 and db.scalar(select(func.count()).select_from(Stage))==0 and db.get(PurchaseOrder,'order').updated_at==old

def test_cash_link_db_unique_across_orders_and_cancel_no_bank_write(app):
    client,engine,_=app;body=terms();body['stages'][0]['cash_entry_id']='cash';body['stages'][0]['cash_source_hash']=service.digest({'id':'cash','day':'2026-10-10','amount':'-50.01','label':'Declared same obligation','actual':False});created,_=ready(client,body)
    with Session(engine) as db:db.add(PurchaseOrder(id='second',tenant_id='one',supplier_id='supplier',sku_id='sku',quantity=2,unit_cost=Decimal('50.01'),expected_on=date(2026,10,20),status='approved',version=1));db.commit()
    assert client.put('/order-payments/orders/second/terms',json=terms(stages=body['stages'])).status_code==409
    cancelled=client.post('/order-payments/orders/order/cancel',json=base(2));assert cancelled.status_code==200 and current(client)['status']=='cancelled'
    assert client.post('/order-payments/orders/order/payments',json=base(3,stage_id='advance',amount='1.00',paid_on='2026-10-06')).status_code==422
    assert client.get('/order-payments/evidence/'+created['id']).json()['snapshot']['plan']['status']=='draft'

def test_large_cent_arithmetic_is_integer_not_sqlite_float(app):
    client,engine,_=app
    # Existing order source is normal small Decimal; money helper and authored stages retain full cents.
    assert service.cents('9999999999999999.99')==999999999999999999
    assert service.money(999999999999999999)=='9999999999999999.99'
    for invalid in ('NaN','Infinity','0','1.001',True,0.1):
        with pytest.raises(ValueError):service.cents(invalid)
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Evidence))==0


def test_calendar_sql_batch_count_and_snapshot_caps(app):
    client,engine,_=app;ready(client);sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:assert client.get('/order-payments/calendar',params={'start':'2026-10-05'}).status_code==200
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert len(sql)<=8
    assert any('CASE WHEN' in statement and 'order_payment_evidence.snapshot' in statement for statement in sql)
    with engine.begin() as connection:connection.execute(update(Evidence).where(Evidence.sequence==2).values(snapshot={'oversized':'x'*32769}))
    assert client.get('/order-payments/calendar',params={'start':'2026-10-05'}).status_code==409


def test_tampered_payment_scalar_cannot_create_balance_without_current_snapshot(app):
    client,engine,_=app;ready(client)
    body=base(2,stage_id='advance',amount='30.00',paid_on='2026-10-06')
    assert client.post('/order-payments/orders/order/payments',json=body).status_code==200
    with engine.begin() as connection:connection.execute(update(Evidence).where(Evidence.action=='payment').values(payment_units=1000))
    assert client.get('/order-payments/orders/order').status_code==409
    assert client.get('/order-payments/calendar',params={'start':'2026-10-05'}).status_code==409


def test_source_sqlite_lease_before_plan_read_and_noop_parent_changes(tmp_path,monkeypatch):
    import sqlite3
    engine=create_engine('sqlite:///'+str(tmp_path/'payment.db'));PurchaseOrder.__table__.create(engine);CashEntry.__table__.create(engine);[model.__table__.create(engine) for model in (Plan,Stage,Evidence)]
    actor={'id':'head','tenant_id':'one','roles':['head']}
    with Session(engine) as db:db.add(PurchaseOrder(id='order',tenant_id='one',supplier_id='supplier',sku_id='sku',quantity=2,unit_cost=Decimal('50.01'),expected_on=date(2026,10,20),status='approved',version=1));db.commit()
    real=service.plan;attempts=[]
    def guarded(*args,**kwargs):
        with sqlite3.connect(tmp_path/'payment.db',timeout=0) as writer:
            with pytest.raises(sqlite3.OperationalError,match='locked'):writer.execute("UPDATE purchase_orders SET unit_cost=1 WHERE id='order'")
        attempts.append(True);return real(*args,**kwargs)
    monkeypatch.setattr(service,'plan',guarded)
    try:
        with Session(engine) as db:service.save(db,actor,'order',service.TermsInput(**terms()),'terms');db.commit()
        assert attempts
        with engine.begin() as connection:connection.execute(update(PurchaseOrder).values(unit_cost=Decimal('1.00'),version=2))
    finally:engine.dispose()


@pytest.mark.parametrize('populated',[False,True])
def test_explicit_draft_template_guards_and_populated_downgrade(populated,monkeypatch):
    from importlib.util import spec_from_file_location,module_from_spec
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.autogenerate import compare_metadata
    from sqlalchemy import text,inspect
    from sqlalchemy.exc import DatabaseError
    path=Path(__file__).resolve().parents[1]/'scripts/migration_templates/order_payments.py'
    spec=spec_from_file_location('payment_template',path);module=module_from_spec(spec);spec.loader.exec_module(module)
    engine=create_engine('sqlite://');PurchaseOrder.__table__.create(engine);CashEntry.__table__.create(engine);monkeypatch.setattr(service,'now',lambda:AT)
    try:
        with engine.begin() as connection:
            context=MigrationContext.configure(connection,opts={'include_object':lambda obj,name,kind,_reflected,_compare:(name if kind=='table' else getattr(getattr(obj,'table',None),'name','')) in ('order_payment_plans','order_payment_stages','order_payment_evidence')})
            with Operations.context(context):module.upgrade()
            assert compare_metadata(context,PaymentBase.metadata)==[]
        if populated:
            actor={'id':'head','tenant_id':'one','roles':['head']}
            with Session(engine) as db:
                db.add(PurchaseOrder(id='order',tenant_id='one',supplier_id='supplier',sku_id='sku',quantity=2,unit_cost=Decimal('50.01'),expected_on=date(2026,10,20),status='approved',version=1));db.commit()
                service.save(db,actor,'order',service.TermsInput(**terms()),'terms');db.commit()
            for statement in ('UPDATE order_payment_evidence SET fingerprint=fingerprint','DELETE FROM order_payment_evidence'):
                with pytest.raises(DatabaseError):
                    with engine.begin() as connection:connection.execute(text(statement))
            with engine.begin() as connection:
                with Operations.context(MigrationContext.configure(connection)):
                    with pytest.raises(RuntimeError):module.downgrade()
            assert inspect(engine).has_table('order_payment_plans')
        else:
            with engine.begin() as connection:
                with Operations.context(MigrationContext.configure(connection)):module.downgrade()
            assert not inspect(engine).has_table('order_payment_plans')
    finally:engine.dispose()


@pytest.mark.parametrize('role',['buyer','logistician'])
def test_calendar_and_cash_link_lookup_rejected_before_financial_queries(app,role):
    client,engine,actor=app;actor['roles']=[role];sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:
        assert client.get('/order-payments/calendar',params={'start':'2026-10-05'}).status_code==403
        for identity in ('cash','cash-foreign','missing'):
            body=terms();body['stages'][0]['cash_entry_id']=identity;body['stages'][0]['cash_source_hash']=service.digest({'id':'cash','day':'2026-10-10','amount':'-50.01','label':'Declared same obligation','actual':False})
            assert client.put('/order-payments/orders/order/terms',json=body).status_code==403
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert not sql


def test_buyer_plan_reads_redact_linked_cash_and_finance_fact_refs(app):
    client,engine,actor=app;body=terms();body['stages'][0]['cash_entry_id']='cash';body['stages'][0]['cash_source_hash']=service.digest({'id':'cash','day':'2026-10-10','amount':'-50.01','label':'Declared same obligation','actual':False});created,_=ready(client,body)
    paid=client.post('/order-payments/orders/order/payments',json=base(2,stage_id='advance',amount='1.00',paid_on='2026-10-06',source_ref='Private bank proof')).json()
    actor['roles']=['buyer'];sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:
        data=current(client);detail=client.get('/order-payments/evidence/'+created['id']).json();payment=client.get('/order-payments/evidence/'+paid['id']).json()
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert data['stages'][0]['cash_entry_id'] is None and data['stages'][0]['cash_link_current'] is None
    assert 'cash_source_hash' not in str(detail) and 'cash_entry_id' not in str(detail['snapshot']) and 'Private bank proof' not in str(payment)
    assert not any('cash_entries' in s.lower() for s in sql)
    assert client.put('/order-payments/orders/order/terms',json=body).status_code==403


def test_buyer_cannot_remove_preexisting_financial_cash_binding(app):
    client,_,actor=app;body=terms();body['stages'][0]['cash_entry_id']='cash';body['stages'][0]['cash_source_hash']=service.digest({'id':'cash','day':'2026-10-10','amount':'-50.01','label':'Declared same obligation','actual':False});create(client,body)
    actor['roles']=['buyer'];assert client.put('/order-payments/orders/order/terms',json=terms(1)).status_code==403
    actor['roles']=['head'];assert current(client)['version']==1


def test_cash_options_bounded_tenant_rights_and_selected_source_hash(app):
    client,engine,actor=app
    with Session(engine) as db:
        for i in range(26):db.add(CashEntry(id=f'cash-{i}',tenant_id='one',day=date(2026,10,10),label='Visible register',amount=Decimal('-10.00'),actual=False,created_at=AT))
        db.add(CashEntry(id='future-cash',tenant_id='one',day=date(2026,10,10),label='After snapshot',amount=Decimal('-10.00'),actual=False,created_at=AT+timedelta(seconds=1)))
        db.commit()
    first=client.get('/order-payments/cash-options?limit=25').json();assert len(first['items'])==25 and first['has_more']
    second=client.get('/order-payments/cash-options',params={'limit':25,'cursor':first['next_cursor']}).json();assert len(second['items'])==2 and not second['has_more']
    assert 'future-cash' not in {item['id'] for item in first['items']+second['items']}
    assert client.get('/order-payments/cash-options/cash-foreign').status_code==404
    selected=client.get('/order-payments/cash-options/cash').json();assert not selected['has_version'] and len(selected['source_hash'])==64
    body=terms();body['stages'][0].update(cash_entry_id=selected['id'],cash_source_hash=selected['source_hash'])
    with engine.begin() as connection:connection.execute(update(CashEntry).where(CashEntry.id=='cash').values(label='Changed source'))
    assert client.put('/order-payments/orders/order/terms',json=body).status_code==409
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Plan))==0
    actor['roles']=['buyer'];queries=[]
    def record(connection,cursor,statement,parameters,context,executemany):queries.append(statement)
    event.listen(engine,'before_cursor_execute',record)
    try:
        assert client.get('/order-payments/cash-options').status_code==403
        assert client.get('/order-payments/cash-options/cash').status_code==403
        assert not queries
    finally:event.remove(engine,'before_cursor_execute',record)
