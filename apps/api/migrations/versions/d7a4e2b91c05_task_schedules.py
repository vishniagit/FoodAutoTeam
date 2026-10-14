"""Recurring task schedules (additive)."""
from alembic import op
import sqlalchemy as sa
revision = 'd7a4e2b91c05'
down_revision = 'c3e71a9b5d20'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('workspace_task_schedules',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('title',sa.String(200),nullable=False),sa.Column('role',sa.String(40),nullable=False),sa.Column('priority',sa.String(10),nullable=False),
        sa.Column('every',sa.String(10),nullable=False),sa.Column('weekday',sa.Integer(),nullable=True),sa.Column('monthday',sa.Integer(),nullable=True),
        sa.Column('due_days',sa.Integer(),nullable=False),sa.Column('sku_id',sa.String(),nullable=True),sa.Column('active',sa.Boolean(),nullable=False),
        sa.Column('next_on',sa.Date(),nullable=False),sa.Column('author',sa.String(200),nullable=False),sa.Column('last_task_id',sa.String(),nullable=True),
        sa.Column('version',sa.Integer(),nullable=False))
    op.create_index('ix_workspace_task_schedules_tenant_id','workspace_task_schedules',['tenant_id'])


def downgrade():
    op.drop_index('ix_workspace_task_schedules_tenant_id',table_name='workspace_task_schedules')
    op.drop_table('workspace_task_schedules')
