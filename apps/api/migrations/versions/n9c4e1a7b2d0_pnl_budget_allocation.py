"""Monthly P&L plan lines and optional marketplace split of manual amounts."""
from alembic import op
import sqlalchemy as sa
revision='n9c4e1a7b2d0'
down_revision='l7ad153806bc'
branch_labels=depends_on=None


def upgrade():
    with op.batch_alter_table('pnl_months') as batch:batch.add_column(sa.Column('budget_version',sa.Integer(),nullable=False,server_default='0'))
    with op.batch_alter_table('pnl_manual_lines') as batch:batch.add_column(sa.Column('allocation',sa.JSON(),nullable=True))
    op.create_table('pnl_budget_lines',sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
                    sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
                    sa.Column('month_id',sa.String(),nullable=False),sa.Column('code',sa.String(60),nullable=False),sa.Column('amount',sa.Numeric(18,2),nullable=False),
                    sa.Column('created_by',sa.String(200),nullable=False),sa.UniqueConstraint('tenant_id','month_id','code',name='uq_pnl_budget_line'))
    op.create_index('ix_pnl_budget_lines_tenant_id','pnl_budget_lines',['tenant_id'])


def downgrade():
    conn=op.get_bind()
    if conn.dialect.name=='postgresql':conn.execute(sa.text('LOCK TABLE pnl_budget_lines,pnl_manual_lines IN ACCESS EXCLUSIVE MODE'))
    if conn.scalar(sa.text('SELECT COUNT(*) FROM pnl_budget_lines')) or conn.scalar(sa.text('SELECT COUNT(*) FROM pnl_manual_lines WHERE allocation IS NOT NULL')):
        raise RuntimeError('Saved P&L plans or marketplace splits require a verified backup to downgrade')
    op.drop_table('pnl_budget_lines')
    with op.batch_alter_table('pnl_manual_lines') as batch:batch.drop_column('allocation')
    with op.batch_alter_table('pnl_months') as batch:batch.drop_column('budget_version')
