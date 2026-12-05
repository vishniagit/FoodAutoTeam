"""Persist a webhook delivery lease and per-device push backoff."""
from alembic import op
import sqlalchemy as sa

revision = 'ext1f1a2b3c4'
down_revision = 'ext1a1b2c3d4'
branch_labels = depends_on = None


def upgrade():
    op.add_column('external_webhook_deliveries', sa.Column('lease_until', sa.DateTime(timezone=True)))
    op.add_column('external_push_devices', sa.Column('next_attempt_at', sa.DateTime(timezone=True)))
    op.add_column('external_push_devices', sa.Column('failure_since', sa.DateTime(timezone=True)))
    op.add_column('external_push_devices', sa.Column('failures', sa.Integer(), nullable=False, server_default='0'))
    # EXT1 counted request attempts in this field. Start the new streak from zero.
    op.execute('UPDATE external_webhooks SET failures = 0')
    op.execute("UPDATE external_webhook_deliveries SET status = 'failed' WHERE status = 'retry' AND attempts >= 6")


def downgrade():
    with op.batch_alter_table('external_push_devices') as device:
        device.drop_column('failures')
        device.drop_column('failure_since')
        device.drop_column('next_attempt_at')
    with op.batch_alter_table('external_webhook_deliveries') as delivery:
        delivery.drop_column('lease_until')
