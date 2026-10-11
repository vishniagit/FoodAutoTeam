"""Tenant manual payout sources and immutable reconciliation evidence."""
from datetime import date,datetime
from uuid import uuid4
from sqlalchemy import BigInteger,CheckConstraint,Date,DateTime,DDL,Index,Integer,JSON,String,UniqueConstraint,event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base


PayoutBase=Base


class SourceFact:
    id:Mapped[str]=mapped_column(String(100),primary_key=True,default=lambda:str(uuid4()))
    tenant_id:Mapped[str]=mapped_column(String(100))
    amount_minor:Mapped[int]=mapped_column(BigInteger)
    allocated_minor:Mapped[int]=mapped_column(BigInteger,default=0)
    reconciliation_version:Mapped[int]=mapped_column(Integer,default=1)
    reference:Mapped[str]=mapped_column(String(200))
    source_ref:Mapped[str]=mapped_column(String(200))
    source_transaction_id:Mapped[str]=mapped_column(String(100))
    source_note:Mapped[str]=mapped_column(String(2000))
    source_hash:Mapped[str]=mapped_column(String(64))
    request_hash:Mapped[str]=mapped_column(String(64))
    idempotency_key:Mapped[str]=mapped_column(String(36))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    last_action:Mapped[str]=mapped_column(String(20),default='none')


def constraints(kind):
    return (CheckConstraint('amount_minor BETWEEN 1 AND 999999999999999999 AND allocated_minor BETWEEN 0 AND amount_minor',name=f'ck_{kind}_amount'),
        CheckConstraint('reconciliation_version BETWEEN 1 AND 1000000000',name=f'ck_{kind}_version'),
        CheckConstraint("last_action IN ('none','allocate','exception')",name=f'ck_{kind}_action'),
        CheckConstraint('length(reference) BETWEEN 1 AND 200 AND length(source_ref) BETWEEN 1 AND 200 AND length(source_transaction_id) BETWEEN 1 AND 100 AND length(source_note) BETWEEN 3 AND 2000',name=f'ck_{kind}_text'),
        CheckConstraint('length(source_hash)=64 AND length(request_hash)=64',name=f'ck_{kind}_hash'),
        UniqueConstraint('tenant_id','idempotency_key',name=f'uq_{kind}_key'),
        Index(f'ix_{kind}_page','tenant_id','created_at','id'))


class ExpectedPayout(SourceFact,PayoutBase):
    __tablename__='expected_payouts'
    __table_args__=(*constraints('expected_payout'),
        UniqueConstraint('tenant_id','channel','account','source_transaction_id',name='uq_expected_payout_source'),
        CheckConstraint("channel IN ('WB','Ozon')",name='ck_expected_payout_channel'),
        CheckConstraint('length(account) BETWEEN 1 AND 100',name='ck_expected_payout_account'),
        CheckConstraint('accepted_shortfall_minor BETWEEN 0 AND amount_minor-allocated_minor',name='ck_expected_payout_shortfall'))
    channel:Mapped[str]=mapped_column(String(10))
    account:Mapped[str]=mapped_column(String(100))
    expected_on:Mapped[date]=mapped_column(Date)
    accepted_shortfall_minor:Mapped[int]=mapped_column(BigInteger,default=0)
    import_association:Mapped[dict|None]=mapped_column(JSON,nullable=True)


class BankReceipt(SourceFact,PayoutBase):
    __tablename__='bank_receipts'
    __table_args__=(*constraints('bank_receipt'),
        UniqueConstraint('tenant_id','bank_account_label','source_transaction_id',name='uq_bank_receipt_source'),
        CheckConstraint("channel IS NULL OR channel IN ('WB','Ozon')",name='ck_bank_receipt_channel'),
        CheckConstraint('length(bank_account_label) BETWEEN 1 AND 100 AND (account IS NULL OR length(account) BETWEEN 1 AND 100)',name='ck_bank_receipt_labels'),
        CheckConstraint('(channel IS NULL AND account IS NULL) OR (channel IS NOT NULL AND account IS NOT NULL)',name='ck_bank_receipt_scope'))
    channel:Mapped[str|None]=mapped_column(String(10),nullable=True)
    account:Mapped[str|None]=mapped_column(String(100),nullable=True)
    bank_account_label:Mapped[str]=mapped_column(String(100))
    received_on:Mapped[date]=mapped_column(Date)


class PayoutReconciliationEvent(PayoutBase):
    __tablename__='payout_reconciliation_events'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key',name='uq_payout_reconciliation_key'),
        UniqueConstraint('tenant_id','expected_id','expected_version',name='uq_payout_reconciliation_expected_version'),
        UniqueConstraint('tenant_id','receipt_id','receipt_version',name='uq_payout_reconciliation_receipt_version'),
        CheckConstraint("action IN ('allocate','exception') AND allocation_minor BETWEEN 0 AND 999999999999999999",name='ck_payout_reconciliation_action'),
        CheckConstraint("(action='allocate' AND allocation_minor>0) OR (action='exception' AND allocation_minor=0)",name='ck_payout_reconciliation_allocation'),
        Index('ix_payout_reconciliation_page','tenant_id','created_at','id'))
    id:Mapped[str]=mapped_column(String(100),primary_key=True,default=lambda:str(uuid4()))
    tenant_id:Mapped[str]=mapped_column(String(100))
    expected_id:Mapped[str]=mapped_column(String(100))
    receipt_id:Mapped[str]=mapped_column(String(100))
    expected_version:Mapped[int]=mapped_column(Integer)
    receipt_version:Mapped[int]=mapped_column(Integer)
    action:Mapped[str]=mapped_column(String(20))
    allocation_minor:Mapped[int]=mapped_column(BigInteger)
    actor_hash:Mapped[str]=mapped_column(String(64))
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    snapshot_hash:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))


MUTABLE={'allocated_minor','reconciliation_version','last_action','accepted_shortfall_minor'}
def immutable_fact(_mapper,_connection,target):
    from sqlalchemy import inspect
    if any(attribute.history.has_changes() for attribute in inspect(target).attrs if attribute.key not in MUTABLE):
        raise ValueError('Payout source evidence is immutable')


def no_delete(*_):raise ValueError('Payout source evidence cannot be deleted')
def append_only(*_):raise ValueError('Payout reconciliation evidence is append-only')
for model in (ExpectedPayout,BankReceipt):
    event.listen(model,'before_update',immutable_fact);event.listen(model,'before_delete',no_delete)
    table=model.__tablename__
    columns=[column.name for column in model.__table__.columns if column.name not in MUTABLE]
    sqlite_changed=' OR '.join(f'NEW.{column} IS NOT OLD.{column}' for column in columns)
    postgres_changed=' OR '.join(f'NEW.{column} IS DISTINCT FROM OLD.{column}' if column!='import_association' else 'NEW.import_association::text IS DISTINCT FROM OLD.import_association::text' for column in columns)
    event.listen(model.__table__,'after_create',DDL(f"CREATE TRIGGER {table}_immutable_update BEFORE UPDATE ON {table} WHEN {sqlite_changed} OR NEW.reconciliation_version!=OLD.reconciliation_version+1 OR NEW.allocated_minor<OLD.allocated_minor BEGIN SELECT RAISE(ABORT,'Payout source evidence is immutable'); END").execute_if(dialect='sqlite'))
    event.listen(model.__table__,'after_create',DDL(f"CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT,'Payout source evidence cannot be deleted'); END").execute_if(dialect='sqlite'))
    if model is ExpectedPayout:
        event.listen(model.__table__,'after_create',DDL("CREATE TRIGGER expected_payout_association_size BEFORE INSERT ON expected_payouts WHEN length(CAST(NEW.import_association AS BLOB))>2048 BEGIN SELECT RAISE(ABORT,'Payout import association exceeds 2 KiB'); END").execute_if(dialect='sqlite'))
    insertion_guard="IF TG_OP='INSERT' THEN IF octet_length(NEW.import_association::text)>2048 THEN RAISE EXCEPTION 'Payout import association exceeds 2 KiB'; END IF; RETURN NEW; END IF;" if model is ExpectedPayout else ''
    event.listen(model.__table__,'after_create',DDL(f"""CREATE FUNCTION guard_{table}() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 {insertion_guard}
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Payout source evidence cannot be deleted'; END IF;
 IF {postgres_changed} OR NEW.reconciliation_version!=OLD.reconciliation_version+1 OR NEW.allocated_minor<OLD.allocated_minor THEN RAISE EXCEPTION 'Payout source evidence is immutable'; END IF;
 RETURN NEW;
END $$""").execute_if(dialect='postgresql'))
    event.listen(model.__table__,'after_create',DDL(f"CREATE TRIGGER {table}_immutable BEFORE {'INSERT OR ' if model is ExpectedPayout else ''}UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_{table}()").execute_if(dialect='postgresql'))
event.listen(PayoutReconciliationEvent,'before_update',append_only);event.listen(PayoutReconciliationEvent,'before_delete',append_only)
for verb in ('UPDATE','DELETE'):
    event.listen(PayoutReconciliationEvent.__table__,'after_create',DDL(f"CREATE TRIGGER payout_reconciliation_no_{verb.lower()} BEFORE {verb} ON payout_reconciliation_events BEGIN SELECT RAISE(ABORT,'Payout reconciliation evidence is append-only'); END").execute_if(dialect='sqlite'))
event.listen(PayoutReconciliationEvent.__table__,'after_create',DDL("CREATE TRIGGER payout_reconciliation_size BEFORE INSERT ON payout_reconciliation_events WHEN length(CAST(NEW.snapshot AS BLOB))>16384 BEGIN SELECT RAISE(ABORT,'Payout reconciliation snapshot exceeds 16 KiB'); END").execute_if(dialect='sqlite'))
event.listen(PayoutReconciliationEvent.__table__,'after_create',DDL("""CREATE FUNCTION guard_payout_reconciliation_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'Payout reconciliation evidence is append-only'; END IF;
 IF octet_length(NEW.snapshot::text)>16384 THEN RAISE EXCEPTION 'Payout reconciliation snapshot exceeds 16 KiB'; END IF;
 RETURN NEW;
END $$""").execute_if(dialect='postgresql'))
event.listen(PayoutReconciliationEvent.__table__,'after_create',DDL('CREATE TRIGGER payout_reconciliation_immutable BEFORE INSERT OR UPDATE OR DELETE ON payout_reconciliation_events FOR EACH ROW EXECUTE FUNCTION guard_payout_reconciliation_event()').execute_if(dialect='postgresql'))
