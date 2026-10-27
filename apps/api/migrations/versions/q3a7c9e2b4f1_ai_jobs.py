"""Queue of model runs (Codex through the AI gateway)."""
from alembic import op
import sqlalchemy as sa
revision='q3a7c9e2b4f1'
down_revision='p2e5f8a1c3d7'
branch_labels=depends_on=None


def upgrade():
    op.create_table('ai_jobs',sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
                    sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
                    sa.Column('task_code',sa.String(60),nullable=False),sa.Column('subject_type',sa.String(40),nullable=False),
                    sa.Column('subject_id',sa.String(200),nullable=False),sa.Column('requested_by',sa.String(200),nullable=False),
                    sa.Column('roles',sa.JSON(),nullable=False),sa.Column('idempotency_key',sa.String(120),nullable=False),
                    sa.Column('status',sa.String(20),nullable=False),sa.Column('attempts',sa.Integer(),nullable=False),
                    sa.Column('lease_until',sa.DateTime(timezone=True),nullable=True),sa.Column('finished_at',sa.DateTime(timezone=True),nullable=True),
                    sa.Column('call_id',sa.String(),nullable=True),sa.Column('result',sa.JSON(),nullable=True),sa.Column('error',sa.Text(),nullable=True),
                    sa.Column('decision',sa.String(20),nullable=True),sa.Column('rating',sa.Integer(),nullable=True),
                    sa.UniqueConstraint('tenant_id','idempotency_key'))
    op.create_index('ix_ai_jobs_tenant_id','ai_jobs',['tenant_id'])
    op.create_index('ix_ai_jobs_queue','ai_jobs',['status','created_at'])
    op.create_index('ix_ai_jobs_subject','ai_jobs',['tenant_id','task_code','subject_id','created_at'])


def downgrade():
    # Results are drafts awaiting a person's decision; accepted text already lives in its business record.
    op.drop_table('ai_jobs')
