"""Steps copied into every task a schedule sets (additive)."""
from alembic import op
import sqlalchemy as sa
revision = 'e3c9a7f1d2b4'
down_revision = 'd7a4e2b91c05'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('workspace_task_schedules') as batch:
        batch.add_column(sa.Column('checklist',sa.JSON(),nullable=False,server_default='[]'))


def downgrade():
    with op.batch_alter_table('workspace_task_schedules') as batch:
        batch.drop_column('checklist')
