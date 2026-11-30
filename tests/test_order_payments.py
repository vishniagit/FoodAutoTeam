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

def current(client):return client.get('/v3/finance/advanced/order-payments/orders/order').json()['plan']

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

def test_large_cent_arithmetic_is_integer_not_sqlite_float(app):
    client,engine,_=app
    # Existing order source is normal small Decimal; money helper and authored stages retain full cents.
    assert service.cents('9999999999999999.99')==999999999999999999
    assert service.money(999999999999999999)=='9999999999999999.99'
    for invalid in ('NaN','Infinity','0','1.001',True,0.1):
        with pytest.raises(ValueError):service.cents(invalid)
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Evidence))==0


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
