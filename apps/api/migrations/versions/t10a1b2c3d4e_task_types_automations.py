"""Company task types, task stages, field scope and automations (release 10)."""
from alembic import op
import sqlalchemy as sa

revision = 't10a1b2c3d4e'
down_revision = 'v9a1b2c3d4e5'
branch_labels = depends_on = None


def base():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    with op.batch_alter_table('tasks') as batch:
        batch.add_column(sa.Column('stage', sa.String(60), nullable=True))
    with op.batch_alter_table('custom_fields') as batch:
        batch.add_column(sa.Column('scope', sa.String(40), nullable=True))
    op.create_table('company_task_types', *base(),
        sa.Column('code', sa.String(40), nullable=False), sa.Column('name', sa.String(120), nullable=False),
        sa.Column('role', sa.String(40), nullable=False), sa.Column('priority', sa.String(10), nullable=False),
        sa.Column('due_days', sa.Integer(), nullable=True), sa.Column('checklist', sa.JSON(), nullable=False),
        sa.Column('stages', sa.JSON(), nullable=False), sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False), sa.Column('created_by', sa.String(200), nullable=False),
        sa.UniqueConstraint('tenant_id', 'code', name='uq_company_task_type_code'))
    op.create_index('ix_company_task_types_tenant_id', 'company_task_types', ['tenant_id'])
    op.create_table('automations', *base(),
        sa.Column('name', sa.String(120), nullable=False), sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('trigger', sa.String(60), nullable=False), sa.Column('conditions', sa.JSON(), nullable=False),
        sa.Column('actions', sa.JSON(), nullable=False), sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.String(200), nullable=False), sa.Column('run_count', sa.Integer(), nullable=False),
        sa.Column('last_run_at', sa.DateTime(timezone=True), nullable=True), sa.Column('last_error', sa.String(500), nullable=True))
    op.create_index('ix_automations_tenant_id', 'automations', ['tenant_id'])
    op.create_table('automation_runs', *base(),
        sa.Column('automation_id', sa.String(), nullable=False), sa.Column('event_key', sa.String(120), nullable=False),
        sa.Column('status', sa.String(20), nullable=False), sa.Column('detail', sa.JSON(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'automation_id', 'event_key', name='uq_automation_event'))
    op.create_index('ix_automation_runs_tenant_id', 'automation_runs', ['tenant_id'])
    op.create_index('ix_automation_runs_recent', 'automation_runs', ['tenant_id', 'automation_id', 'created_at'])
    op.create_table('automation_cursors', *base(),
        sa.Column('source', sa.String(20), nullable=False), sa.Column('position_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('position_id', sa.String(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'source', name='uq_automation_cursor'))
    op.create_index('ix_automation_cursors_tenant_id', 'automation_cursors', ['tenant_id'])


def downgrade():
    conn = op.get_bind()
    for table in ('company_task_types', 'automations'):
        if conn.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')):
            raise RuntimeError('Export task types and automations before downgrade')
    if conn.scalar(sa.text('SELECT COUNT(*) FROM tasks WHERE stage IS NOT NULL')):
        raise RuntimeError('Tasks have stages; export them before downgrade')
    for table in ('automation_cursors', 'automation_runs', 'automations', 'company_task_types'):
        op.drop_table(table)
    with op.batch_alter_table('custom_fields') as batch:
        batch.drop_column('scope')
    with op.batch_alter_table('tasks') as batch:
        batch.drop_column('stage')
