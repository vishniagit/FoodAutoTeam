"""Expense approval, recognition and immutable payment attribution."""
from alembic import op
import sqlalchemy as sa

revision='t6d0f2b5e7c4'
down_revision='s5c9e1a4d6b3'
branch_labels=depends_on=None


def common():
    return [sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('expense_requests',*common(),sa.Column('version',sa.Integer(),nullable=False),sa.Column('terms_version',sa.Integer(),nullable=False),sa.Column('status',sa.String(20),nullable=False),
        sa.Column('title',sa.String(200),nullable=False),sa.Column('counterparty',sa.String(300),nullable=False),sa.Column('amount',sa.Numeric(18,2),nullable=False),
        sa.Column('currency',sa.String(3),nullable=False),sa.Column('pnl_code',sa.String(60),nullable=False),sa.Column('allocations',sa.JSON(),nullable=False),
        sa.Column('payment_schedule',sa.JSON(),nullable=False),sa.Column('source_note',sa.String(2000),nullable=False),sa.Column('documents',sa.JSON(),nullable=False),
        sa.Column('is_payroll',sa.Boolean(),nullable=False),sa.Column('correction_of',sa.String(),nullable=True),sa.Column('approval_id',sa.String(),nullable=True),
        sa.Column('confirmed_version',sa.Integer(),nullable=True),sa.Column('created_by',sa.String(200),nullable=False))
    op.create_table('expense_revisions',*common(),sa.Column('request_id',sa.String(),nullable=False),sa.Column('revision',sa.Integer(),nullable=False),
        sa.Column('request_key',sa.String(36),nullable=False),sa.Column('request_hash',sa.String(64),nullable=False),sa.Column('action',sa.String(30),nullable=False),
        sa.Column('reason',sa.String(2000),nullable=False),sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('created_by',sa.String(200),nullable=False),sa.UniqueConstraint('tenant_id','request_key',name='uq_expense_revision_key'),
        sa.UniqueConstraint('tenant_id','request_id','revision',name='uq_expense_revision_version'))
    op.create_table('expense_accruals',*common(),sa.Column('request_id',sa.String(),nullable=False),sa.Column('request_version',sa.Integer(),nullable=False),
        sa.Column('period',sa.Date(),nullable=False),sa.Column('pnl_code',sa.String(60),nullable=False),sa.Column('amount',sa.Numeric(18,2),nullable=False),
        sa.Column('reference',sa.String(2000),nullable=False),sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('created_by',sa.String(200),nullable=False),sa.UniqueConstraint('tenant_id','request_id','request_version','period',name='uq_expense_accrual_period'))
    op.create_table('expense_payment_allocations',*common(),sa.Column('request_id',sa.String(),nullable=False),sa.Column('cash_entry_id',sa.String(),nullable=False),
        sa.Column('cash_version',sa.Integer(),nullable=False),sa.Column('cash_source_hash',sa.String(64),nullable=False),sa.Column('amount',sa.Numeric(18,2),nullable=False),
        sa.Column('paid_on',sa.Date(),nullable=False),sa.Column('stage_id',sa.String(60),nullable=True),sa.Column('reason',sa.String(2000),nullable=False),
        sa.Column('created_by',sa.String(200),nullable=False))
    op.create_table('expense_payment_voids',*common(),sa.Column('request_id',sa.String(),nullable=False),sa.Column('allocation_id',sa.String(),nullable=False),
        sa.Column('reason',sa.String(2000),nullable=False),sa.Column('created_by',sa.String(200),nullable=False),
        sa.UniqueConstraint('tenant_id','allocation_id',name='uq_expense_payment_void'))
    op.create_index('ix_expense_requests_page','expense_requests',['tenant_id','created_at','id'])
    op.create_index('ix_expense_accrual_period','expense_accruals',['tenant_id','period','pnl_code'])
    op.create_index('ix_expense_payment_cash','expense_payment_allocations',['tenant_id','cash_entry_id'])
    for table in ('expense_requests','expense_revisions','expense_accruals','expense_payment_allocations','expense_payment_voids'):
        op.create_index('ix_'+table+'_tenant_id',table,['tenant_id'])
        if table!='expense_requests':op.create_index('ix_'+table+'_request_id',table,['request_id'])
        if table=='expense_requests':continue
        if op.get_bind().dialect.name=='sqlite':
            for verb in ('UPDATE','DELETE'):op.execute(f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT, 'expense evidence is append-only'); END")
        else:
            op.execute("CREATE OR REPLACE FUNCTION reject_expense_evidence_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'expense evidence is append-only'; END $$")
            op.execute(f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_expense_evidence_mutation()')


def downgrade():
    for table in ('expense_requests','expense_revisions','expense_accruals','expense_payment_allocations','expense_payment_voids'):
        if op.get_bind().execute(sa.text(f'SELECT 1 FROM {table} LIMIT 1')).first():raise RuntimeError('Export expense evidence before downgrade')
    for table in ('expense_payment_voids','expense_payment_allocations','expense_accruals','expense_revisions','expense_requests'):op.drop_table(table)
    if op.get_bind().dialect.name=='postgresql':op.execute('DROP FUNCTION reject_expense_evidence_mutation()')
