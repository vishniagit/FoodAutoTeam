"""Add persistent task and approval discussions."""
from alembic import op
import sqlalchemy as sa
revision = 'c961369bfcf1'
down_revision = 'c960258aebe0'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('discussion_messages',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('object_type', sa.String(16), nullable=False),
        sa.Column('object_id', sa.String(), nullable=False),
        sa.Column('actor', sa.String(), nullable=False),
        sa.Column('actor_label', sa.String(120), nullable=False),
        sa.Column('text', sa.String(4000), nullable=False),
        sa.Column('request_id', sa.String(36), nullable=False),
        sa.UniqueConstraint('tenant_id', 'actor', 'request_id', name='uq_discussion_request'))
    op.create_index('ix_discussion_messages_tenant_id', 'discussion_messages', ['tenant_id'])
    op.create_index('ix_discussion_thread', 'discussion_messages', ['tenant_id', 'object_type', 'object_id', 'created_at', 'id'])

def downgrade():
    if op.get_bind().scalar(sa.text('SELECT COUNT(*) FROM discussion_messages')):
        raise RuntimeError('Cannot drop saved discussion messages')
    op.drop_table('discussion_messages')
