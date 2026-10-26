"""System assistant chat history (kept 30 days, owner-only)."""
from alembic import op
import sqlalchemy as sa
revision='p2e5f8a1c3d7'
down_revision='o1d2e3f4a5b6'
branch_labels=depends_on=None


def entity():
    return [sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
            sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('assistant_conversations',*entity(),sa.Column('owner_id',sa.String(200),nullable=False),sa.Column('title',sa.String(200),nullable=False))
    op.create_index('ix_assistant_conversations_tenant_id','assistant_conversations',['tenant_id'])
    op.create_index('ix_assistant_conversations_owner','assistant_conversations',['tenant_id','owner_id','updated_at'])
    op.create_table('assistant_messages',*entity(),sa.Column('conversation_id',sa.String(),nullable=False),sa.Column('role',sa.String(20),nullable=False),
                    sa.Column('text',sa.Text(),nullable=False),sa.Column('page',sa.String(200),nullable=True),sa.Column('sources',sa.JSON(),nullable=False),
                    sa.Column('call_id',sa.String(),nullable=True),sa.Column('rating',sa.Integer(),nullable=True))
    op.create_index('ix_assistant_messages_tenant_id','assistant_messages',['tenant_id'])
    op.create_index('ix_assistant_messages_conversation','assistant_messages',['tenant_id','conversation_id','created_at'])


def downgrade():
    # History is short-lived (30 days) and owner-only; dropping it loses no business record.
    op.drop_table('assistant_messages')
    op.drop_table('assistant_conversations')
