"""Cash revisions use synthetic records, isolated databases and no bank fixtures."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine,select,text,func
from sqlalchemy.orm import Session
from alembic import command
from alembic.config import Config
from test_api import client
from apps.api.main import app
from apps.api.models import now
from apps.api.opex_models import OpexEntry
from apps.api.cash_audit_models import CashEntryRevision
from apps.api.services.cash_audit import save_revision

USER={'tenant_id':'demo','id':'synthetic-real-user','roles':['head']}


def operation(tenant='demo'):
    return OpexEntry(tenant_id=tenant,day=date(2026,10,10),period=date(2026,10,1),amount=Decimal('123.45'),
        category='Synthetic services',category_code='services',account='manual',kind='opex',direction='out',note='Synthetic receipt',created_by='synthetic')


def test_revision_preserves_all_monetary_fields_and_idempotent_version(client):
    with Session(app.state.engine) as db:
        row=operation();db.add(row)
        first=save_revision(db,USER,row);db.commit();identity=row.id
        assert first.entry_version==1 and first.actor_hash==sha256(USER['id'].encode()).hexdigest()
        assert first.snapshot['amount']=='123.45' and first.snapshot['period']=='2026-10-01'
        assert first.snapshot['deleted_at'] is None and 'synthetic-real-user' not in str(first.snapshot)
        assert save_revision(db,USER,row).id==first.id
        row.amount=Decimal('200.01');row.version+=1
        second=save_revision(db,USER,row);db.commit()
        assert first.snapshot['amount']=='123.45' and second.snapshot['amount']=='200.01'
        row.deleted_at=now();row.version+=1
        deleted=save_revision(db,USER,row);db.commit()
        assert deleted.snapshot['deleted_at'] is not None
        assert save_revision(db,USER,row).id==deleted.id
        assert db.scalar(select(func.count()).select_from(CashEntryRevision).where(CashEntryRevision.entry_id==identity))==3


def test_revision_conflicts_and_foreign_tenant_never_write(client):
    with Session(app.state.engine) as db:
        foreign=operation('other');db.add(foreign);db.flush()
        with pytest.raises(HTTPException) as error:save_revision(db,USER,foreign)
        assert error.value.status_code==404
        assert db.scalar(select(func.count()).select_from(CashEntryRevision))==0
        row=operation();db.add(row);save_revision(db,USER,row);db.commit()
        row.amount=Decimal('999')
        with pytest.raises(HTTPException) as error:save_revision(db,USER,row)
        assert error.value.status_code==409
        db.rollback()


def test_revision_detaches_nested_source_and_links_before_commit(client):
    with Session(app.state.engine) as db:
        row=operation();row.source={'origin':{'line':7}};row.links={'purchase_order_id':'synthetic-order'};db.add(row)
        revision=save_revision(db,USER,row)
        row.source['origin']['line']=8;row.links['purchase_order_id']='changed-order'
        assert revision.snapshot['source']['origin']['line']==7
        assert revision.snapshot['links']['purchase_order_id']=='synthetic-order'
        db.rollback()


def test_revision_is_immutable_through_orm_and_sql(client):
    with Session(app.state.engine) as db:
        row=operation();db.add(row);revision=save_revision(db,USER,row);db.commit();identity=revision.id
        revision.snapshot={**revision.snapshot,'amount':'999.99'}
        with pytest.raises(ValueError,match='append-only'):db.flush()
        db.rollback()
        revision=db.get(CashEntryRevision,identity);db.delete(revision)
        with pytest.raises(ValueError,match='append-only'):db.flush()
        db.rollback()
    for statement in ('UPDATE cash_entry_revisions SET actor_hash=actor_hash','DELETE FROM cash_entry_revisions'):
        with app.state.engine.begin() as connection:
            with pytest.raises(Exception,match='append-only'):connection.execute(text(statement))


def test_frozen_migration_protects_legacy_salary_and_retains_values(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config=Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection']=connection;command.upgrade(config,'d5b0a2f83c71')
        for category in ('  ЗП   команда 2  ','производство','перевод','реклама','Неизвестная статья'):
            connection.execute(text('INSERT INTO opex_entries (id,tenant_id,created_at,updated_at,day,amount,category,note,version,created_by) VALUES (:id,:tenant,:at,:at,:day,123.45,:category,:note,1,:actor)'),
                {'id':str(uuid4()),'tenant':'synthetic','at':'2026-10-10 00:00:00','day':'2026-10-10','category':category,'note':'Synthetic note','actor':'synthetic'})
        command.upgrade(config,'e1c7a9d240b6')
        rows={r.category:r for r in connection.execute(text('SELECT category,kind,category_code,review,amount,note,day,period FROM opex_entries'))}
        salary=rows['  ЗП   команда 2  '];assert salary.kind=='salary' and salary.category_code=='salary'
        assert salary.period is None and salary.day=='2026-10-10' and Decimal(str(salary.amount))==Decimal('123.45')
        assert rows['производство'].kind=='cogs_payment' and rows['производство'].review
        assert rows['перевод'].kind=='transfer' and rows['перевод'].review
        assert rows['реклама'].category_code=='ads' and rows['Неизвестная статья'].kind=='opex'
        assert all(r.note=='Synthetic note' for r in rows.values())
        command.downgrade(config,'d5b0a2f83c71')
        assert connection.scalar(text('SELECT count(*) FROM opex_entries'))==5
    engine.dispose()
