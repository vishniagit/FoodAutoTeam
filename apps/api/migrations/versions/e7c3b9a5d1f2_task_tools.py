"""P16 tenant task templates and fixed signal-rule assignees."""
from alembic import op
import sqlalchemy as sa

revision = 'e7c3b9a5d1f2'
down_revision = 'd6b2a8f4c0e1'
branch_labels = depends_on = None


def upgrade():
    op.add_column('workspace_signal_rules', sa.Column('assignee_id', sa.String(), nullable=True))
    op.create_table('workspace_task_templates',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('code', sa.String(80), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('checklist', sa.JSON(), nullable=False),
        sa.Column('business_minutes', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'code', name='uq_workspace_task_template'))
    op.create_index('ix_workspace_task_templates_tenant_id', 'workspace_task_templates', ['tenant_id'])


def downgrade():
    op.drop_table('workspace_task_templates')
    op.drop_column('workspace_signal_rules', 'assignee_id')
