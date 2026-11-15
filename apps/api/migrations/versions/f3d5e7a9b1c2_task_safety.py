"""F3: personal notifications, decision duties and calendar-aware schedules."""
from alembic import op
import sqlalchemy as sa

revision = 'f3d5e7a9b1c2'
down_revision = 'f3c4d5e6a7b8'
branch_labels = depends_on = None


def upgrade():
    op.add_column('notifications', sa.Column('subject', sa.String(200), nullable=True))
    op.add_column('approval_policies', sa.Column('forbid_self_decision', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE approval_policies SET forbid_self_decision=true WHERE object_type IN ('price_change','expense_request','purchase_order')")
    op.add_column('workspace_task_schedules', sa.Column('move_to_workday', sa.Boolean(), nullable=False, server_default=sa.false()))
    # Existing result events must stop broadcasting to the requester's roles.
    op.execute("UPDATE notifications SET subject=(SELECT requester FROM approvals WHERE approvals.id=notifications.object_ref AND approvals.tenant_id=notifications.tenant_id) WHERE kind='approval.result'")


def downgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT COUNT(*) FROM notifications WHERE subject IS NOT NULL")):
        raise RuntimeError('Export personal notifications before downgrade: role broadcast is unsafe')
    if bind.scalar(sa.text('SELECT COUNT(*) FROM workspace_task_schedules WHERE move_to_workday=true OR monthday <= 0 OR monthday > 28')):
        raise RuntimeError('Export calendar-aware schedules before downgrade')
    if bind.scalar(sa.text('SELECT COUNT(*) FROM approval_policies WHERE forbid_self_decision=true')):
        raise RuntimeError('Export decision duties before downgrade: self-decision would become possible')
    for table, column in (('workspace_task_schedules', 'move_to_workday'),
                           ('approval_policies', 'forbid_self_decision'), ('notifications', 'subject')):
        with op.batch_alter_table(table) as batch:
            batch.drop_column(column)
