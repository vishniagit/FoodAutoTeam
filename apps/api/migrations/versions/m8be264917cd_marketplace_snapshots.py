"""Successful marketplace price and stock observations."""
from alembic import op
import sqlalchemy as sa

revision = 'm8be264917cd'
down_revision = 'l7ad153806bc'
branch_labels = depends_on = None


def upgrade():
    op.create_table('marketplace_snapshots',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('account_id', sa.String(), nullable=False),
        sa.Column('job_id', sa.String(), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('captured_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'job_id', name='uq_marketplace_snapshot_job'))
    op.create_index('ix_marketplace_snapshots_tenant_id', 'marketplace_snapshots', ['tenant_id'])
    op.create_index('ix_marketplace_snapshot_period', 'marketplace_snapshots', ['tenant_id', 'account_id', 'kind', 'captured_at'])


def downgrade():
    conn = op.get_bind()
    if conn.dialect.name == 'postgresql':
        conn.execute(sa.text('LOCK TABLE marketplace_snapshots IN ACCESS EXCLUSIVE MODE'))
    if conn.scalar(sa.text('SELECT COUNT(*) FROM marketplace_snapshots')):
        raise RuntimeError('Saved observations require a verified backup to downgrade')
    op.drop_table('marketplace_snapshots')
