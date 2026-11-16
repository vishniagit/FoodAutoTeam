"""Ordered task approvals with immutable prior rounds.

Revision ID: t1a2b3c4d5e6
Revises: w5b0merge0002
"""
from alembic import op
import sqlalchemy as sa

revision = 't1a2b3c4d5e6'
down_revision = 'w5b0merge0002'
branch_labels = None
depends_on = None


def entity():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.add_column('tasks', sa.Column('approval_state', sa.String(20), nullable=False, server_default='none'))
    op.create_table('task_approval_templates', *entity(), sa.Column('name', sa.String(150), nullable=False),
        sa.Column('steps', sa.JSON(), nullable=False), sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'))
    op.create_index('ix_task_approval_templates_tenant_id', 'task_approval_templates', ['tenant_id'])
    op.create_table('task_approvals', *entity(), sa.Column('task_id', sa.String(), nullable=False),
        sa.Column('round_no', sa.Integer(), nullable=False), sa.Column('step_order', sa.Integer(), nullable=False),
        sa.Column('approver_user_id', sa.String(), nullable=True), sa.Column('approver_role', sa.String(), nullable=True),
        sa.Column('label', sa.String(150), nullable=False), sa.Column('status', sa.String(20), nullable=False),
        sa.Column('requested_by', sa.String(), nullable=False), sa.Column('requested_role', sa.String(), nullable=False),
        sa.Column('decided_by', sa.String(), nullable=True), sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('comment', sa.String(4000), nullable=True), sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.UniqueConstraint('tenant_id', 'task_id', 'round_no', 'step_order', name='uq_task_approval_round_step'),
        sa.CheckConstraint('step_order BETWEEN 1 AND 6', name='ck_task_approval_order'),
        sa.CheckConstraint('(approver_user_id IS NULL) <> (approver_role IS NULL)', name='ck_task_approval_target'),
        sa.CheckConstraint("status IN ('waiting','pending','approved','rejected','skipped')", name='ck_task_approval_status'))
    op.create_index('ix_task_approvals_tenant_id', 'task_approvals', ['tenant_id'])
    op.create_index('ix_task_approvals_pending', 'task_approvals', ['tenant_id', 'status', 'task_id'])


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT count(*) FROM task_approvals')):
        raise RuntimeError('Сохраните историю согласований перед откатом T1')
    op.drop_table('task_approvals')
    op.drop_table('task_approval_templates')
    with op.batch_alter_table('tasks') as batch:
        batch.drop_column('approval_state')
