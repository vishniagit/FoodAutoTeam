"""Store external read tokens, webhook delivery state and push devices."""
from alembic import op
import sqlalchemy as sa

revision = 'ext1a1b2c3d4'
down_revision = 'aig1a1b2c3d4'
branch_labels = depends_on = None


def entity(name, *columns):
    op.create_table(
        name,
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        *columns,
    )
    op.create_index(f'ix_{name}_tenant_id', name, ['tenant_id'])


def webhook_ref():
    return sa.Column('webhook_id', sa.String(), sa.ForeignKey('external_webhooks.id', ondelete='CASCADE'), nullable=False)


def upgrade():
    entity('external_read_tokens',
           sa.Column('name', sa.String(100), nullable=False),
           sa.Column('prefix', sa.String(6), nullable=False),
           sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
           sa.Column('owner_id', sa.String(), nullable=False),
           sa.Column('owner_roles', sa.JSON(), nullable=False),
           sa.Column('scopes', sa.JSON(), nullable=False),
           sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
           sa.Column('last_used_at', sa.DateTime(timezone=True)),
           sa.Column('revoked_at', sa.DateTime(timezone=True)),
           sa.Column('request_times', sa.JSON(), nullable=False))
    entity('external_webhooks',
           sa.Column('name', sa.String(100), nullable=False),
           sa.Column('url', sa.String(2048), nullable=False),
           sa.Column('events', sa.JSON(), nullable=False),
           sa.Column('secret', sa.String(80), nullable=False),
           sa.Column('enabled', sa.Boolean(), nullable=False),
           sa.Column('failures', sa.Integer(), nullable=False))
    entity('external_webhook_deliveries', webhook_ref(),
           sa.Column('event', sa.String(80), nullable=False),
           sa.Column('payload', sa.JSON(), nullable=False),
           sa.Column('status', sa.String(20), nullable=False),
           sa.Column('attempts', sa.Integer(), nullable=False),
           sa.Column('next_at', sa.DateTime(timezone=True), nullable=False),
           sa.Column('last_at', sa.DateTime(timezone=True)),
           sa.Column('code', sa.Integer()),
           sa.Column('error', sa.String(30)))
    op.create_index('ix_external_webhook_due', 'external_webhook_deliveries', ['status', 'next_at'])
    op.create_index('ix_external_webhook_history', 'external_webhook_deliveries', ['tenant_id', 'webhook_id', 'created_at'])
    entity('external_webhook_attempts', webhook_ref(),
           sa.Column('delivery_id', sa.String(), sa.ForeignKey('external_webhook_deliveries.id', ondelete='CASCADE'), nullable=False),
           sa.Column('status', sa.String(20), nullable=False),
           sa.Column('code', sa.Integer()),
           sa.Column('error', sa.String(30)))
    op.create_index('ix_external_webhook_attempts_delivery_id', 'external_webhook_attempts', ['delivery_id'])
    op.create_index('ix_external_webhook_attempt_log', 'external_webhook_attempts', ['tenant_id', 'webhook_id', 'created_at'])
    entity('external_push_devices',
           sa.Column('subject', sa.String(), nullable=False),
           sa.Column('roles', sa.JSON(), nullable=False),
           sa.Column('endpoint', sa.String(2048), nullable=False),
           sa.Column('endpoint_hash', sa.String(64), nullable=False),
           sa.Column('p256dh', sa.String(100), nullable=False),
           sa.Column('auth', sa.String(32), nullable=False),
           sa.Column('user_agent', sa.String(400), nullable=False),
           sa.Column('last_delivered_at', sa.DateTime(timezone=True)),
           sa.Column('last_attempt_at', sa.DateTime(timezone=True)),
           sa.UniqueConstraint('endpoint_hash', name='uq_external_push_endpoint'))
    op.create_index('ix_external_push_devices_subject', 'external_push_devices', ['subject'])
    op.create_table(
        'external_push_receipts',
        sa.Column('device_id', sa.String(), sa.ForeignKey('external_push_devices.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('notification_id', sa.String(), sa.ForeignKey('notifications.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('event_count', sa.Integer(), nullable=False),
    )
    op.create_index('ix_external_push_receipts_notification_id', 'external_push_receipts', ['notification_id'])
    entity('external_push_preferences',
           sa.Column('subject', sa.String(), nullable=False),
           sa.Column('quiet_enabled', sa.Boolean(), nullable=False),
           sa.UniqueConstraint('tenant_id', 'subject', name='uq_external_push_preference'))


def downgrade():
    for table in ('external_push_preferences', 'external_push_receipts', 'external_push_devices', 'external_webhook_attempts',
                  'external_webhook_deliveries', 'external_webhooks', 'external_read_tokens'):
        op.drop_table(table)
