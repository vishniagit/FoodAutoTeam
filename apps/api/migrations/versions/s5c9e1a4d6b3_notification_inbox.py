"""Personal notification receipts and business-event chronology."""
from alembic import op
import sqlalchemy as sa

revision='s5c9e1a4d6b3'
down_revision='r4b8d0f3c5a2'
branch_labels=depends_on=None


def upgrade():
    op.add_column('notifications',sa.Column('last_event_at',sa.DateTime(timezone=True),nullable=True))
    op.execute('UPDATE notifications SET last_event_at=created_at')
    with op.batch_alter_table('notifications') as batch:
        batch.alter_column('last_event_at',existing_type=sa.DateTime(timezone=True),nullable=False,server_default=sa.text('CURRENT_TIMESTAMP'))
    op.create_index('ix_notifications_tenant_event_id','notifications',['tenant_id','last_event_at','id'])
    op.create_table('notification_reads',sa.Column('id',sa.String(),primary_key=True),
        sa.Column('tenant_id',sa.String(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.Column('subject',sa.String(200),nullable=False),
        sa.Column('notification_id',sa.String(),nullable=False),sa.Column('seen_event_count',sa.Integer(),nullable=False),
        sa.Column('read_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','subject','notification_id',name='uq_notification_read_subject'),
        sa.CheckConstraint('seen_event_count >= 1',name='ck_notification_read_count'))
    op.create_index('ix_notification_reads_tenant_id','notification_reads',['tenant_id'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM notification_reads LIMIT 1')).first():
        raise RuntimeError('Export personal notification receipts before downgrade')
    op.drop_table('notification_reads')
    op.drop_index('ix_notifications_tenant_event_id',table_name='notifications')
    with op.batch_alter_table('notifications') as batch:batch.drop_column('last_event_at')
