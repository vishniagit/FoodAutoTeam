"""T15 task relations, recurrence and personal Telegram outbox."""
from alembic import op
import sqlalchemy as sa

revision = 't15a1b2c3d4e'
down_revision = 'x14a1b2c3d4e'
branch_labels = depends_on = None


def common():
    return [sa.Column('id', sa.String(), primary_key=True),
            sa.Column('tenant_id', sa.String(), nullable=False, index=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    for name, kind in [('parent_id', sa.String()), ('schedule_id', sa.String()), ('schedule_on', sa.Date())]:
        op.add_column('tasks', sa.Column(name, kind, nullable=True))
    op.create_index('ix_tasks_parent', 'tasks', ['tenant_id', 'parent_id'])
    op.create_index('uq_tasks_schedule_day', 'tasks', ['tenant_id', 'schedule_id', 'schedule_on'], unique=True)
    for name, kind, default, nullable in [('weekdays', sa.JSON(), '[]', False),
            ('interval_days', sa.Integer(), '1', False), ('anchor_on', sa.Date(), None, True),
            ('assignee_id', sa.String(), None, True)]:
        op.add_column('workspace_task_schedules', sa.Column(name, kind, server_default=default, nullable=nullable))
    op.create_table('task_dependencies', *common(),
        sa.Column('task_id', sa.String(), nullable=False), sa.Column('blocked_by_id', sa.String(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'task_id', 'blocked_by_id'))
    op.create_table('task_mentions', *common(),
        sa.Column('task_id', sa.String(), nullable=False), sa.Column('comment_id', sa.String(), nullable=False),
        sa.Column('employee_id', sa.String(), nullable=False), sa.UniqueConstraint('tenant_id', 'comment_id', 'employee_id'))
    op.create_table('task_telegram_deliveries', *common(),
        sa.Column('subject', sa.String(200), nullable=False), sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('window_key', sa.String(200), nullable=False), sa.Column('state', sa.String(20), nullable=False),
        sa.Column('task_id', sa.String(), nullable=True), sa.Column('text', sa.String(4000), nullable=False),
        sa.UniqueConstraint('tenant_id', 'subject', 'kind', 'window_key'))


def downgrade():
    for name in ('task_telegram_deliveries', 'task_mentions', 'task_dependencies'):
        op.drop_table(name)
    for name in ('assignee_id', 'anchor_on', 'interval_days', 'weekdays'):
        op.drop_column('workspace_task_schedules', name)
    op.drop_index('uq_tasks_schedule_day', table_name='tasks')
    op.drop_index('ix_tasks_parent', table_name='tasks')
    for name in ('schedule_on', 'schedule_id', 'parent_id'):
        op.drop_column('tasks', name)
