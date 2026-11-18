"""IR23: market research of a product idea — history of runs; idea category and target buyer."""
from alembic import op
import sqlalchemy as sa

revision = 'i23a1b2c3d4e'
down_revision = 't21a1b2c3d4e'
branch_labels = depends_on = None


def upgrade():
    with op.batch_alter_table('ideas') as batch:
        batch.add_column(sa.Column('category', sa.String(100), nullable=False, server_default=''))
        batch.add_column(sa.Column('audience', sa.String(300), nullable=False, server_default=''))
    op.create_table(
        'idea_research_runs',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('idea_id', sa.String(), nullable=False),
        sa.Column('idea_version', sa.Integer(), nullable=False),
        sa.Column('job_id', sa.String(), nullable=False),
        sa.Column('requested_by', sa.String(200), nullable=False),
        sa.Column('finance', sa.Boolean(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('model', sa.String(100), nullable=True),
        sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('report', sa.JSON(), nullable=True),
        sa.Column('sources', sa.JSON(), nullable=False),
        sa.Column('finance_numbers', sa.JSON(), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('tenant_id', 'job_id', name='uq_idea_research_runs_job'),
    )
    op.create_index('ix_idea_research_runs_tenant_id', 'idea_research_runs', ['tenant_id'])
    op.create_index('ix_idea_research_runs_idea', 'idea_research_runs', ['tenant_id', 'idea_id', 'created_at'])


def downgrade():
    op.drop_index('ix_idea_research_runs_idea', table_name='idea_research_runs')
    op.drop_index('ix_idea_research_runs_tenant_id', table_name='idea_research_runs')
    op.drop_table('idea_research_runs')
    with op.batch_alter_table('ideas') as batch:
        batch.drop_column('audience')
        batch.drop_column('category')
