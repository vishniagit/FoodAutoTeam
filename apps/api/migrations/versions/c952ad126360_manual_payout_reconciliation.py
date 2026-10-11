"""Manual payout sources and immutable reconciliation, explicit frozen DDL."""
from alembic import op
import sqlalchemy as sa
revision='c952ad126360'
down_revision='c951fc015250'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('expected_payouts',
        sa.Column('channel',sa.String(10),nullable=False),
        sa.Column('account',sa.String(100),nullable=False),
        sa.Column('expected_on',sa.Date(),nullable=False),
        sa.Column('accepted_shortfall_minor',sa.BigInteger(),nullable=False),
        sa.Column('import_association',sa.JSON(),nullable=True),
        sa.Column('id',sa.String(100),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(100),nullable=False),
        sa.Column('amount_minor',sa.BigInteger(),nullable=False),
        sa.Column('allocated_minor',sa.BigInteger(),nullable=False),
        sa.Column('reconciliation_version',sa.Integer(),nullable=False),
        sa.Column('reference',sa.String(200),nullable=False),
        sa.Column('source_ref',sa.String(200),nullable=False),
        sa.Column('source_transaction_id',sa.String(100),nullable=False),
        sa.Column('source_note',sa.String(2000),nullable=False),
        sa.Column('source_hash',sa.String(64),nullable=False),
        sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('idempotency_key',sa.String(36),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('last_action',sa.String(20),nullable=False),
        sa.CheckConstraint('length(account) BETWEEN 1 AND 100',name='ck_expected_payout_account'),
        sa.CheckConstraint("last_action IN ('none','allocate','exception')",name='ck_expected_payout_action'),
        sa.CheckConstraint('amount_minor BETWEEN 1 AND 999999999999999999 AND allocated_minor BETWEEN 0 AND amount_minor',name='ck_expected_payout_amount'),
        sa.CheckConstraint("channel IN ('WB','Ozon')",name='ck_expected_payout_channel'),
        sa.CheckConstraint('length(source_hash)=64 AND length(request_hash)=64',name='ck_expected_payout_hash'),
        sa.CheckConstraint('accepted_shortfall_minor BETWEEN 0 AND amount_minor-allocated_minor',name='ck_expected_payout_shortfall'),
        sa.CheckConstraint('length(reference) BETWEEN 1 AND 200 AND length(source_ref) BETWEEN 1 AND 200 AND length(source_transaction_id) BETWEEN 1 AND 100 AND length(source_note) BETWEEN 3 AND 2000',name='ck_expected_payout_text'),
        sa.CheckConstraint('reconciliation_version BETWEEN 1 AND 1000000000',name='ck_expected_payout_version'),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_expected_payout_key'),
        sa.UniqueConstraint('tenant_id','channel','account','source_transaction_id',name='uq_expected_payout_source'))
    op.create_index('ix_expected_payout_page','expected_payouts',['tenant_id', 'created_at', 'id'])
    op.create_table('bank_receipts',
        sa.Column('channel',sa.String(10),nullable=True),
        sa.Column('account',sa.String(100),nullable=True),
        sa.Column('bank_account_label',sa.String(100),nullable=False),
        sa.Column('received_on',sa.Date(),nullable=False),
        sa.Column('id',sa.String(100),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(100),nullable=False),
        sa.Column('amount_minor',sa.BigInteger(),nullable=False),
        sa.Column('allocated_minor',sa.BigInteger(),nullable=False),
        sa.Column('reconciliation_version',sa.Integer(),nullable=False),
        sa.Column('reference',sa.String(200),nullable=False),
        sa.Column('source_ref',sa.String(200),nullable=False),
        sa.Column('source_transaction_id',sa.String(100),nullable=False),
        sa.Column('source_note',sa.String(2000),nullable=False),
        sa.Column('source_hash',sa.String(64),nullable=False),
        sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('idempotency_key',sa.String(36),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('last_action',sa.String(20),nullable=False),
        sa.CheckConstraint("last_action IN ('none','allocate','exception')",name='ck_bank_receipt_action'),
        sa.CheckConstraint('amount_minor BETWEEN 1 AND 999999999999999999 AND allocated_minor BETWEEN 0 AND amount_minor',name='ck_bank_receipt_amount'),
        sa.CheckConstraint("channel IS NULL OR channel IN ('WB','Ozon')",name='ck_bank_receipt_channel'),
        sa.CheckConstraint('length(source_hash)=64 AND length(request_hash)=64',name='ck_bank_receipt_hash'),
        sa.CheckConstraint('length(bank_account_label) BETWEEN 1 AND 100 AND (account IS NULL OR length(account) BETWEEN 1 AND 100)',name='ck_bank_receipt_labels'),
        sa.CheckConstraint('(channel IS NULL AND account IS NULL) OR (channel IS NOT NULL AND account IS NOT NULL)',name='ck_bank_receipt_scope'),
        sa.CheckConstraint('length(reference) BETWEEN 1 AND 200 AND length(source_ref) BETWEEN 1 AND 200 AND length(source_transaction_id) BETWEEN 1 AND 100 AND length(source_note) BETWEEN 3 AND 2000',name='ck_bank_receipt_text'),
        sa.CheckConstraint('reconciliation_version BETWEEN 1 AND 1000000000',name='ck_bank_receipt_version'),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_bank_receipt_key'),
        sa.UniqueConstraint('tenant_id','bank_account_label','source_transaction_id',name='uq_bank_receipt_source'))
    op.create_index('ix_bank_receipt_page','bank_receipts',['tenant_id', 'created_at', 'id'])
    op.create_table('payout_reconciliation_events',
        sa.Column('id',sa.String(100),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(100),nullable=False),
        sa.Column('expected_id',sa.String(100),nullable=False),
        sa.Column('receipt_id',sa.String(100),nullable=False),
        sa.Column('expected_version',sa.Integer(),nullable=False),
        sa.Column('receipt_version',sa.Integer(),nullable=False),
        sa.Column('action',sa.String(20),nullable=False),
        sa.Column('allocation_minor',sa.BigInteger(),nullable=False),
        sa.Column('actor_hash',sa.String(64),nullable=False),
        sa.Column('idempotency_key',sa.String(36),nullable=False),
        sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('snapshot_hash',sa.String(64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.CheckConstraint("action IN ('allocate','exception') AND allocation_minor BETWEEN 0 AND 999999999999999999",name='ck_payout_reconciliation_action'),
        sa.CheckConstraint("(action='allocate' AND allocation_minor>0) OR (action='exception' AND allocation_minor=0)",name='ck_payout_reconciliation_allocation'),
        sa.UniqueConstraint('tenant_id','expected_id','expected_version',name='uq_payout_reconciliation_expected_version'),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_payout_reconciliation_key'),
        sa.UniqueConstraint('tenant_id','receipt_id','receipt_version',name='uq_payout_reconciliation_receipt_version'))
    op.create_index('ix_payout_reconciliation_page','payout_reconciliation_events',['tenant_id', 'created_at', 'id'])
    bind=op.get_bind()
    if bind.dialect.name=='sqlite':
        op.execute("CREATE TRIGGER expected_payouts_immutable_update BEFORE UPDATE ON expected_payouts WHEN NEW.channel IS NOT OLD.channel OR NEW.account IS NOT OLD.account OR NEW.expected_on IS NOT OLD.expected_on OR NEW.import_association IS NOT OLD.import_association OR NEW.id IS NOT OLD.id OR NEW.tenant_id IS NOT OLD.tenant_id OR NEW.amount_minor IS NOT OLD.amount_minor OR NEW.reference IS NOT OLD.reference OR NEW.source_ref IS NOT OLD.source_ref OR NEW.source_transaction_id IS NOT OLD.source_transaction_id OR NEW.source_note IS NOT OLD.source_note OR NEW.source_hash IS NOT OLD.source_hash OR NEW.request_hash IS NOT OLD.request_hash OR NEW.idempotency_key IS NOT OLD.idempotency_key OR NEW.created_at IS NOT OLD.created_at OR NEW.reconciliation_version!=OLD.reconciliation_version+1 OR NEW.allocated_minor<OLD.allocated_minor BEGIN SELECT RAISE(ABORT,'Payout source evidence is immutable'); END")
        op.execute("CREATE TRIGGER expected_payouts_no_delete BEFORE DELETE ON expected_payouts BEGIN SELECT RAISE(ABORT,'Payout source evidence cannot be deleted'); END")
        op.execute("CREATE TRIGGER bank_receipts_immutable_update BEFORE UPDATE ON bank_receipts WHEN NEW.channel IS NOT OLD.channel OR NEW.account IS NOT OLD.account OR NEW.bank_account_label IS NOT OLD.bank_account_label OR NEW.received_on IS NOT OLD.received_on OR NEW.id IS NOT OLD.id OR NEW.tenant_id IS NOT OLD.tenant_id OR NEW.amount_minor IS NOT OLD.amount_minor OR NEW.reference IS NOT OLD.reference OR NEW.source_ref IS NOT OLD.source_ref OR NEW.source_transaction_id IS NOT OLD.source_transaction_id OR NEW.source_note IS NOT OLD.source_note OR NEW.source_hash IS NOT OLD.source_hash OR NEW.request_hash IS NOT OLD.request_hash OR NEW.idempotency_key IS NOT OLD.idempotency_key OR NEW.created_at IS NOT OLD.created_at OR NEW.reconciliation_version!=OLD.reconciliation_version+1 OR NEW.allocated_minor<OLD.allocated_minor BEGIN SELECT RAISE(ABORT,'Payout source evidence is immutable'); END")
        op.execute("CREATE TRIGGER bank_receipts_no_delete BEFORE DELETE ON bank_receipts BEGIN SELECT RAISE(ABORT,'Payout source evidence cannot be deleted'); END")
        op.execute("CREATE TRIGGER expected_payout_association_size BEFORE INSERT ON expected_payouts WHEN length(CAST(NEW.import_association AS BLOB))>2048 BEGIN SELECT RAISE(ABORT,'Payout import association exceeds 2 KiB'); END")
        op.execute("CREATE TRIGGER payout_reconciliation_no_update BEFORE UPDATE ON payout_reconciliation_events BEGIN SELECT RAISE(ABORT,'Payout reconciliation evidence is append-only'); END")
        op.execute("CREATE TRIGGER payout_reconciliation_no_delete BEFORE DELETE ON payout_reconciliation_events BEGIN SELECT RAISE(ABORT,'Payout reconciliation evidence is append-only'); END")
        op.execute("CREATE TRIGGER payout_reconciliation_size BEFORE INSERT ON payout_reconciliation_events WHEN length(CAST(NEW.snapshot AS BLOB))>16384 BEGIN SELECT RAISE(ABORT,'Payout reconciliation snapshot exceeds 16 KiB'); END")
    elif bind.dialect.name=='postgresql':
        op.execute("CREATE FUNCTION guard_expected_payouts() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF TG_OP='INSERT' THEN IF octet_length(NEW.import_association::text)>2048 THEN RAISE EXCEPTION 'Payout import association exceeds 2 KiB'; END IF; RETURN NEW; END IF; IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Payout source evidence cannot be deleted'; END IF; IF NEW.channel IS DISTINCT FROM OLD.channel OR NEW.account IS DISTINCT FROM OLD.account OR NEW.expected_on IS DISTINCT FROM OLD.expected_on OR NEW.import_association::text IS DISTINCT FROM OLD.import_association::text OR NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.amount_minor IS DISTINCT FROM OLD.amount_minor OR NEW.reference IS DISTINCT FROM OLD.reference OR NEW.source_ref IS DISTINCT FROM OLD.source_ref OR NEW.source_transaction_id IS DISTINCT FROM OLD.source_transaction_id OR NEW.source_note IS DISTINCT FROM OLD.source_note OR NEW.source_hash IS DISTINCT FROM OLD.source_hash OR NEW.request_hash IS DISTINCT FROM OLD.request_hash OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.reconciliation_version!=OLD.reconciliation_version+1 OR NEW.allocated_minor<OLD.allocated_minor THEN RAISE EXCEPTION 'Payout source evidence is immutable'; END IF; RETURN NEW; END $$")
        op.execute('CREATE TRIGGER expected_payouts_immutable BEFORE INSERT OR UPDATE OR DELETE ON expected_payouts FOR EACH ROW EXECUTE FUNCTION guard_expected_payouts()')
        op.execute("CREATE FUNCTION guard_bank_receipts() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Payout source evidence cannot be deleted'; END IF; IF NEW.channel IS DISTINCT FROM OLD.channel OR NEW.account IS DISTINCT FROM OLD.account OR NEW.bank_account_label IS DISTINCT FROM OLD.bank_account_label OR NEW.received_on IS DISTINCT FROM OLD.received_on OR NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.amount_minor IS DISTINCT FROM OLD.amount_minor OR NEW.reference IS DISTINCT FROM OLD.reference OR NEW.source_ref IS DISTINCT FROM OLD.source_ref OR NEW.source_transaction_id IS DISTINCT FROM OLD.source_transaction_id OR NEW.source_note IS DISTINCT FROM OLD.source_note OR NEW.source_hash IS DISTINCT FROM OLD.source_hash OR NEW.request_hash IS DISTINCT FROM OLD.request_hash OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.reconciliation_version!=OLD.reconciliation_version+1 OR NEW.allocated_minor<OLD.allocated_minor THEN RAISE EXCEPTION 'Payout source evidence is immutable'; END IF; RETURN NEW; END $$")
        op.execute('CREATE TRIGGER bank_receipts_immutable BEFORE UPDATE OR DELETE ON bank_receipts FOR EACH ROW EXECUTE FUNCTION guard_bank_receipts()')
        op.execute("CREATE FUNCTION guard_payout_reconciliation_event() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'Payout reconciliation evidence is append-only'; END IF; IF octet_length(NEW.snapshot::text)>16384 THEN RAISE EXCEPTION 'Payout reconciliation snapshot exceeds 16 KiB'; END IF; RETURN NEW; END $$")
        op.execute('CREATE TRIGGER payout_reconciliation_immutable BEFORE INSERT OR UPDATE OR DELETE ON payout_reconciliation_events FOR EACH ROW EXECUTE FUNCTION guard_payout_reconciliation_event()')
    else:raise RuntimeError("Unsupported payout database dialect")

def downgrade():
    bind=op.get_bind()
    if bind.dialect.name=='postgresql':op.execute('LOCK TABLE expected_payouts,bank_receipts,payout_reconciliation_events IN ACCESS EXCLUSIVE MODE')
    else:op.execute('UPDATE expected_payouts SET id=id WHERE 0=1')
    if any(bind.scalar(sa.text('SELECT COUNT(*) FROM '+table)) for table in ('expected_payouts','bank_receipts','payout_reconciliation_events')):
        raise RuntimeError('Cannot downgrade saved payout sources or reconciliation facts')
    op.drop_table('payout_reconciliation_events')
    op.drop_table('bank_receipts')
    op.drop_table('expected_payouts')
    if bind.dialect.name=='postgresql':
        op.execute('DROP FUNCTION guard_expected_payouts()')
        op.execute('DROP FUNCTION guard_bank_receipts()')
        op.execute('DROP FUNCTION guard_payout_reconciliation_event()')
