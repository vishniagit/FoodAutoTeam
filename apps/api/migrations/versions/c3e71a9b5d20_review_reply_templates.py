"""Review answer templates (additive)."""
from alembic import op
import sqlalchemy as sa
revision = 'c3e71a9b5d20'
down_revision = 'a8f201c4d620'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('workspace_reply_templates',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('code',sa.String(40),nullable=False),sa.Column('title',sa.String(200),nullable=False),sa.Column('text',sa.String(4000),nullable=False),
        sa.Column('active',sa.Boolean(),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.UniqueConstraint('tenant_id','code',name='uq_workspace_reply_template'))
    op.create_index('ix_workspace_reply_templates_tenant_id','workspace_reply_templates',['tenant_id'])


def downgrade():
    op.drop_index('ix_workspace_reply_templates_tenant_id',table_name='workspace_reply_templates')
    op.drop_table('workspace_reply_templates')
