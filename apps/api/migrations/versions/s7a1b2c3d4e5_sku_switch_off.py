"""SKU switch-off: paused status with reason, note, return date and history."""
from alembic import op
import sqlalchemy as sa

revision = 's7a1b2c3d4e5'
down_revision = 't1a2b3c4d5e6'
branch_labels = depends_on = None


def upgrade():
    with op.batch_alter_table('skus') as batch:
        batch.add_column(sa.Column('status_reason', sa.String(30), nullable=True))
        batch.add_column(sa.Column('status_note', sa.String(500), nullable=True))
        batch.add_column(sa.Column('resume_on', sa.Date(), nullable=True))
    op.create_table('sku_status_events',
        sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('sku_id', sa.String(), nullable=False), sa.Column('from_status', sa.String(20), nullable=False),
        sa.Column('to_status', sa.String(20), nullable=False), sa.Column('reason', sa.String(30), nullable=True),
        sa.Column('note', sa.String(500), nullable=True), sa.Column('resume_on', sa.Date(), nullable=True),
        sa.Column('actor', sa.String(200), nullable=False), sa.Column('actor_name', sa.String(200), nullable=False, server_default=''))
    op.create_index('ix_sku_status_events_tenant_id', 'sku_status_events', ['tenant_id'])
    op.create_index('ix_sku_status_events_sku', 'sku_status_events', ['tenant_id', 'sku_id', 'created_at'])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM skus WHERE status = :status"), {"status": "paused"}):
        raise RuntimeError('Resume or archive paused products before downgrade')
    op.drop_table('sku_status_events')
    with op.batch_alter_table('skus') as batch:
        batch.drop_column('resume_on'); batch.drop_column('status_note'); batch.drop_column('status_reason')
