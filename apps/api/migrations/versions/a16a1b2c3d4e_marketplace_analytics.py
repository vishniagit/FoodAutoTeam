"""A16 stock days, analytics snapshots and reconciliation controls."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'a16a1b2c3d4e'
down_revision = 't15a1b2c3d4e'
branch_labels = depends_on = None

J = sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')


def common():
    return [
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False, index=True),
        sa.Column('provider', sa.String(10), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade():
    op.create_table('marketplace_stock_days', *common(),
        sa.Column('account_id', sa.String(), nullable=False),
        sa.Column('offer_key', sa.String(200), nullable=False), sa.Column('sku_id', sa.String()),
        sa.Column('day', sa.Date(), nullable=False), sa.Column('stock_end', sa.Integer(), nullable=False),
        sa.Column('in_stock', sa.Boolean(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'account_id', 'offer_key', 'day', name='uq_marketplace_stock_day'))
    op.create_index('ix_marketplace_stock_days_period', 'marketplace_stock_days', ['tenant_id', 'provider', 'day'])
    op.create_table('marketplace_analytics_snapshots', *common(),
        sa.Column('snapshot_date', sa.Date(), nullable=False), sa.Column('view', sa.String(24), nullable=False),
        sa.Column('rows', J, nullable=False), sa.Column('summary', J, nullable=False),
        sa.Column('params_version', sa.Integer(), nullable=False),
        sa.Column('computed_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('tenant_id', 'provider', 'snapshot_date', 'view', name='uq_marketplace_analytics_snapshot'))
    op.create_table('marketplace_analytics_controls', *common(),
        sa.Column('sheet_id', sa.String(120), nullable=False), sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('last_run_at', sa.DateTime(timezone=True)), sa.Column('last_error', sa.String(120)),
        sa.Column('version', sa.Integer(), nullable=False), sa.Column('requested_at', sa.DateTime(timezone=True)),
        sa.Column('last_stock_day', sa.Date()),
        sa.UniqueConstraint('tenant_id', 'provider', name='uq_marketplace_analytics_control'))


def downgrade():
    op.drop_table('marketplace_analytics_controls')
    op.drop_table('marketplace_analytics_snapshots')
    op.drop_index('ix_marketplace_stock_days_period', table_name='marketplace_stock_days')
    op.drop_table('marketplace_stock_days')
