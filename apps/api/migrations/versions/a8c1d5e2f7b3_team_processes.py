"""Team processes as steps with responsible roles, and their launches (additive)."""
from alembic import op
import sqlalchemy as sa
revision = 'a8c1d5e2f7b3'
down_revision = 'e3c9a7f1d2b4'
branch_labels = None
depends_on = None


def base():
    return [sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
            sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('workspace_processes',*base(),
        sa.Column('title',sa.String(200),nullable=False),sa.Column('purpose',sa.String(2000),nullable=False),sa.Column('trigger',sa.String(500),nullable=False),
        sa.Column('owner_role',sa.String(40),nullable=False),sa.Column('steps',sa.JSON(),nullable=False),sa.Column('active',sa.Boolean(),nullable=False),
        sa.Column('author',sa.String(200),nullable=False),sa.Column('version',sa.Integer(),nullable=False))
    op.create_index('ix_workspace_processes_tenant_id','workspace_processes',['tenant_id'])
    op.create_table('workspace_process_runs',*base(),
        sa.Column('process_id',sa.String(),nullable=False),sa.Column('title',sa.String(200),nullable=False),sa.Column('started_on',sa.Date(),nullable=False),
        sa.Column('started_by',sa.String(200),nullable=False),sa.Column('steps',sa.JSON(),nullable=False),sa.Column('cancelled',sa.Boolean(),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False))
    op.create_index('ix_workspace_process_runs_tenant_id','workspace_process_runs',['tenant_id'])
    op.create_index('ix_workspace_process_runs_process_id','workspace_process_runs',['process_id'])


def downgrade():
    op.drop_index('ix_workspace_process_runs_process_id',table_name='workspace_process_runs')
    op.drop_index('ix_workspace_process_runs_tenant_id',table_name='workspace_process_runs')
    op.drop_table('workspace_process_runs')
    op.drop_index('ix_workspace_processes_tenant_id',table_name='workspace_processes')
    op.drop_table('workspace_processes')
