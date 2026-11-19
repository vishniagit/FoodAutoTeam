"""PP1: versioned supplier research, source evidence and shortlist snapshots."""

from alembic import op
import sqlalchemy as sa

revision = 'pp1a1b2c3d4e'
down_revision = 't24a1b2c3d4e'
branch_labels = depends_on = None


def upgrade():
    op.create_table('supplier_research_briefs',
        sa.Column('idea_id', sa.String(), nullable=False),
        sa.Column('idea_version', sa.Integer(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('market_research_ref', sa.String(), nullable=True),
        sa.Column('created_by', sa.String(length=200), nullable=False),
        sa.Column('confirmed_by', sa.String(length=200), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('public_search_brief', sa.JSON(), nullable=False),
        sa.Column('internal_rfq_brief', sa.JSON(), nullable=False),
        sa.Column('content_hash', sa.String(length=64), nullable=False),
        sa.Column('request_key', sa.String(length=80), nullable=False),
        sa.Column('request_hash', sa.String(length=64), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['idea_id'], ['ideas.id']),
        sa.ForeignKeyConstraint(['market_research_ref'], ['idea_research_runs.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'idea_id', 'revision', name='uq_supplier_brief_revision'),
        sa.UniqueConstraint('tenant_id', 'request_key', name='uq_supplier_brief_request'),
    )
    op.create_index('ix_supplier_research_briefs_tenant_id', 'supplier_research_briefs', ['tenant_id'])
    op.create_table('supplier_research_runs',
        sa.Column('brief_id', sa.String(), nullable=False),
        sa.Column('search_id', sa.String(), nullable=False),
        sa.Column('job_id', sa.String(), nullable=False),
        sa.Column('request_key', sa.String(length=80), nullable=False),
        sa.Column('request_hash', sa.String(length=64), nullable=False),
        sa.Column('schema_version', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('phase', sa.String(length=20), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('notes', sa.JSON(), nullable=False),
        sa.Column('metrics', sa.JSON(), nullable=False),
        sa.Column('limits', sa.JSON(), nullable=False),
        sa.Column('leads', sa.JSON(), nullable=False),
        sa.Column('refresh_reason', sa.String(length=500), nullable=True),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['brief_id'], ['supplier_research_briefs.id']),
        sa.ForeignKeyConstraint(['job_id'], ['ai_jobs.id']),
        sa.ForeignKeyConstraint(['search_id'], ['discovery_searches.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('job_id', name='uq_supplier_run_job'),
        sa.UniqueConstraint('search_id', name='uq_supplier_run_discovery'),
        sa.UniqueConstraint('tenant_id', 'request_key', name='uq_supplier_run_request'),
    )
    op.create_index('ix_supplier_research_runs_tenant_id', 'supplier_research_runs', ['tenant_id'])
    op.create_index('ix_supplier_run_brief', 'supplier_research_runs', ['brief_id', 'created_at'])
    op.create_index('ix_supplier_run_quota', 'supplier_research_runs', ['tenant_id', 'created_at'])
    op.create_table('supplier_research_sources',
        sa.Column('run_id', sa.String(), nullable=False),
        sa.Column('requested_url', sa.String(length=1000), nullable=False),
        sa.Column('url', sa.String(length=1000), nullable=True),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('status', sa.String(length=30), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('retrieved_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('content_hash', sa.String(length=64), nullable=True),
        sa.Column('fragments', sa.JSON(), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['run_id'], ['supplier_research_runs.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('run_id', 'requested_url', name='uq_supplier_source_url'),
    )
    op.create_index('ix_supplier_research_sources_tenant_id', 'supplier_research_sources', ['tenant_id'])
    op.create_table('supplier_candidate_evidence',
        sa.Column('candidate_id', sa.String(), nullable=False),
        sa.Column('source_id', sa.String(), nullable=True),
        sa.Column('field', sa.String(length=30), nullable=False),
        sa.Column('value', sa.String(length=500), nullable=True),
        sa.Column('excerpt', sa.String(length=600), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('confidence', sa.String(length=10), nullable=True),
        sa.Column('what_to_check', sa.String(length=350), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['candidate_id'], ['discovery_candidates.id']),
        sa.ForeignKeyConstraint(['source_id'], ['supplier_research_sources.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_supplier_candidate_evidence_tenant_id', 'supplier_candidate_evidence', ['tenant_id'])
    op.create_index('ix_supplier_evidence_candidate', 'supplier_candidate_evidence', ['candidate_id'])
    op.create_table('supplier_research_shortlists',
        sa.Column('idea_id', sa.String(), nullable=False),
        sa.Column('idea_version', sa.Integer(), nullable=False),
        sa.Column('brief_id', sa.String(), nullable=False),
        sa.Column('brief_version', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.String(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.String(length=200), nullable=False),
        sa.Column('request_key', sa.String(length=80), nullable=False),
        sa.Column('request_hash', sa.String(length=64), nullable=False),
        sa.Column('entries', sa.JSON(), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['brief_id'], ['supplier_research_briefs.id']),
        sa.ForeignKeyConstraint(['idea_id'], ['ideas.id']),
        sa.ForeignKeyConstraint(['run_id'], ['supplier_research_runs.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'idea_id', 'revision', name='uq_supplier_shortlist_revision'),
        sa.UniqueConstraint('tenant_id', 'request_key', name='uq_supplier_shortlist_request'),
    )
    op.create_index('ix_supplier_research_shortlists_tenant_id', 'supplier_research_shortlists', ['tenant_id'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM supplier_research_briefs LIMIT 1')).scalar():
        raise RuntimeError('Нельзя удалить сохранённые исследования поставщиков')
    # Drop dependent evidence before the run and brief tables.
    op.drop_table('supplier_research_shortlists')
    op.drop_table('supplier_candidate_evidence')
    op.drop_table('supplier_research_sources')
    op.drop_table('supplier_research_runs')
    op.drop_table('supplier_research_briefs')
