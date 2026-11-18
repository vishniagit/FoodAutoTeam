"""Native checks use only an explicitly configured disposable PostgreSQL schema."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from uuid import uuid4
import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import HTTPException,Response
from sqlalchemy import select,text,func
from sqlalchemy.orm import Session
from test_postgres import postgres
from apps.api.models import SKU
from apps.api.workspace_models import Supplier
from apps.api.opex_models import OpexEntry,CashPayrollGrant
from apps.api.cash_audit_models import CashEntryRevision
from apps.api.supplier_sku_models import SKUProcurementParameter,SKUProcurementParameterHistory
from apps.api.domains.cash_ledger import Operation,Edit
from apps.api.domains.suppliers_parameters import BatchInput,save as save_parameters
from apps.api.services import cash_ledger
from apps.api.services.cash_audit import save_revision

USER={'tenant_id':'cash-native','id':'synthetic-real-finance','roles':['finance'],'demo':False}


def cash_body(**changes):
    return {'paid_on':date(2026,10,10),'period':date(2026,10,1),'account':'manual','direction':'out',
            'kind':'opex','category_code':'services','amount':'1234567890123456.78',**changes}


def test_native_cash_exact_cents_concurrent_cas_and_private_immutable_history(postgres):
    with Session(postgres) as db:
        row=cash_ledger.write(db,USER,Operation(**cash_body()));db.commit();identity=row.id
        assert row.amount==Decimal('1234567890123456.78')
        revision=db.scalar(select(CashEntryRevision).where(CashEntryRevision.entry_id==identity))
        assert revision.snapshot['amount']=='1234567890123456.78'
    def attempt(amount):
        with Session(postgres) as db:
            try:
                row=cash_ledger.write(db,USER,Edit(version=1,**cash_body(amount=amount)),identity)
                db.commit();return row.version
            except HTTPException as error:
                db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,['0.01','2.02']))
    assert sorted(results)==[2,409]
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(CashEntryRevision).where(CashEntryRevision.entry_id==identity))==2
        assert db.get(OpexEntry,identity).amount in {Decimal('0.01'),Decimal('2.02')}
        with pytest.raises(HTTPException) as error:cash_ledger.owned(db,{**USER,'tenant_id':'foreign'},identity)
        assert error.value.status_code==404
    for statement in ('UPDATE cash_entry_revisions SET actor_hash=actor_hash','DELETE FROM cash_entry_revisions'):
        with pytest.raises(Exception,match='append-only'):
            with postgres.begin() as connection:connection.execute(text(statement))


def test_native_payroll_revision_cannot_be_read_by_demo_or_foreign_identity(postgres):
    from hashlib import sha256
    with Session(postgres) as db:
        db.add(CashPayrollGrant(tenant_id=USER['tenant_id'],subject_hash=sha256(USER['id'].encode()).hexdigest(),source_ref='Synthetic authorization'))
        db.flush();row=cash_ledger.write(db,USER,Operation(**cash_body(kind='salary',category_code='salary',amount='100.01')))
        db.commit();identity=row.id
        assert cash_ledger.owned(db,USER,identity).id==identity
        for actor in ({**USER,'demo':True},{**USER,'id':'synthetic-other'},{**USER,'tenant_id':'foreign'}):
            with pytest.raises(HTTPException) as error:cash_ledger.owned(db,actor,identity)
            assert error.value.status_code==404
        with pytest.raises(HTTPException) as error:save_revision(db,{**USER,'tenant_id':'foreign'},row)
        assert error.value.status_code==404


def test_native_procurement_six_decimals_cas_and_sql_history(postgres):
    user={**USER,'roles':['head']}
    with Session(postgres) as db:
        sku=SKU(tenant_id=USER['tenant_id'],code='SYNTH-PARAM',name='Synthetic native item',category='Synthetic',stock=0,cost=0,price=0,version=1)
        supplier=Supplier(tenant_id=USER['tenant_id'],name='Synthetic native supplier',country='RU',language='Russian',status='active',lead_days=99,moq=999,pack_size=99,version=1)
        db.add_all([sku,supplier]);db.commit();sku_id,supplier_id=sku.id,supplier.id
    values={'sku_id':sku_id,'supplier_id':supplier_id,'version':0,'unit_price':'123456789012.123456','production_days':0,
            'delivery_days':2,'moq':10,'pack_units':5,'shelf_life_days':180,'safety_days':7,'source_ref':'Synthetic specification','effective_on':str(date.today())}
    with Session(postgres) as db:
        save_parameters(BatchInput(items=[values]),Response(),user,db)
        row=db.scalar(select(SKUProcurementParameter).where(SKUProcurementParameter.sku_id==sku_id))
        assert row.unit_price==Decimal('123456789012.123456')
    def attempt(moq):
        with Session(postgres) as db:
            try:return save_parameters(BatchInput(items=[{**values,'version':1,'moq':moq}]),Response(),user,db)['items'][0]['version']
            except HTTPException as error:return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,[20,30]))
    assert sorted(results)==[2,409]
    with Session(postgres) as db:assert db.scalar(select(func.count()).select_from(SKUProcurementParameterHistory))==2
    for statement in ('UPDATE sku_procurement_parameter_history SET version=version','DELETE FROM sku_procurement_parameter_history'):
        with pytest.raises(Exception,match='append-only'):
            with postgres.begin() as connection:connection.execute(text(statement))


def test_native_new_chain_roundtrip_frozen_legacy_backfill_and_alembic_check(postgres):
    config=Config('alembic.ini')
    head=ScriptDirectory.from_config(config).get_current_head()
    with postgres.connect() as connection:
        config.attributes['connection']=connection
        assert MigrationContext.configure(connection).get_current_revision()==head
        for revision in ('f2b8d0e351c7','e1c7a9d240b6','d5b0a2f83c71'):
            connection.commit()  # Alembic owns transactions for historical concurrent indexes.
            command.downgrade(config,revision)
            assert MigrationContext.configure(connection).get_current_revision()==revision
        for category in (' ЗП  команда 2 ','производство','перевод','реклама'):
            connection.execute(text('INSERT INTO opex_entries (id,tenant_id,created_at,updated_at,day,amount,category,note,version,created_by) VALUES (:id,:tenant,:at,:at,:day,:amount,:category,:note,1,:actor)'),
                {'id':str(uuid4()),'tenant':'native-legacy','at':'2026-10-10 00:00:00+00','day':'2026-10-10',
                 'amount':Decimal('1234567890123456.78'),'category':category,'note':'Synthetic note','actor':'synthetic'})
        for revision in ('e1c7a9d240b6','f2b8d0e351c7','g3c9e1f462d8'):
            connection.commit()
            command.upgrade(config,revision)
            assert MigrationContext.configure(connection).get_current_revision()==revision
        rows={r.category:r for r in connection.execute(text('SELECT category,kind,category_code,review,amount,day,period FROM opex_entries'))}
        assert rows[' ЗП  команда 2 '].kind=='salary' and rows[' ЗП  команда 2 '].category_code=='salary'
        assert rows['производство'].kind=='cogs_payment' and rows['производство'].review
        assert rows['перевод'].kind=='transfer' and rows['перевод'].review
        assert rows['реклама'].category_code=='ads'
        assert all(r.amount==Decimal('1234567890123456.78') and r.day==date(2026,10,10) and r.period is None for r in rows.values())
        connection.commit()
        command.upgrade(config,'head')
        assert MigrationContext.configure(connection).get_current_revision()==head
        command.check(config)
