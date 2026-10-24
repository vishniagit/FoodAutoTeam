"""Monthly P&L forms and immutable close/reopen history."""
from alembic import op
import sqlalchemy as sa
revision='k6fc042795ab'
down_revision='j5ebf31684fa'
branch_labels=depends_on=None
TABLES=('pnl_months','pnl_manual_lines','pnl_revisions')


def common():
    return [sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('pnl_months',*common(),sa.Column('month',sa.Date(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('status',sa.String(20),nullable=False),sa.Column('settings',sa.JSON(),nullable=False),sa.Column('closed_snapshot',sa.JSON(),nullable=True),sa.UniqueConstraint('tenant_id','month',name='uq_pnl_month'))
    op.create_table('pnl_manual_lines',*common(),sa.Column('month_id',sa.String(),nullable=False),sa.Column('code',sa.String(60),nullable=False),sa.Column('mode',sa.String(20),nullable=False),sa.Column('amount',sa.Numeric(18,2),nullable=True),sa.Column('source_note',sa.String(1000),nullable=False),sa.Column('verified',sa.Boolean(),nullable=False),sa.Column('created_by',sa.String(200),nullable=False),sa.UniqueConstraint('tenant_id','month_id','code',name='uq_pnl_manual_line'))
    op.create_table('pnl_revisions',*common(),sa.Column('month_id',sa.String(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('action',sa.String(20),nullable=False),sa.Column('reason',sa.String(1000),nullable=False),sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('fingerprint',sa.String(64),nullable=False),sa.Column('created_by',sa.String(200),nullable=False),sa.UniqueConstraint('tenant_id','month_id','version',name='uq_pnl_revision'))
    for table in TABLES:op.create_index('ix_'+table+'_tenant_id',table,['tenant_id'])
    op.create_index('ix_pnl_revision_month','pnl_revisions',['tenant_id','month_id','created_at'])
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):connection.execute(sa.text(f"CREATE TRIGGER pnl_revisions_no_{verb.lower()} BEFORE {verb} ON pnl_revisions BEGIN SELECT RAISE(ABORT,'P&L revisions are append-only'); END"))
    else:
        connection.execute(sa.text("CREATE FUNCTION reject_pnl_revision_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'P&L revisions are append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER pnl_revisions_immutable BEFORE UPDATE OR DELETE ON pnl_revisions FOR EACH ROW EXECUTE FUNCTION reject_pnl_revision_mutation()'))


def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE '+','.join(TABLES)+' IN ACCESS EXCLUSIVE MODE'))
    if any(connection.scalar(sa.text('SELECT COUNT(*) FROM '+table)) for table in TABLES):raise RuntimeError('Saved P&L requires a verified backup to downgrade')
    for table in reversed(TABLES):op.drop_table(table)
    if connection.dialect.name=='postgresql':connection.execute(sa.text('DROP FUNCTION reject_pnl_revision_mutation()'))
