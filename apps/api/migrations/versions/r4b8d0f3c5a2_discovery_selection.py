"""Candidate assessment revisions and their links to ideas."""
from alembic import op
import sqlalchemy as sa

revision = 'r4b8d0f3c5a2'
down_revision = 'q3a7c9e2b4f1'
branch_labels = depends_on = None


def common():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table('discovery_assessments', *common(),
        sa.Column('candidate_id', sa.String(36), nullable=False), sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('request_key', sa.String(100), nullable=False), sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('source_hash', sa.String(64), nullable=False), sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.String(200), nullable=False),
        sa.UniqueConstraint('tenant_id', 'candidate_id', 'revision'), sa.UniqueConstraint('tenant_id', 'request_key'))
    op.create_table('discovery_idea_links', *common(),
        sa.Column('candidate_id', sa.String(36), nullable=False), sa.Column('idea_id', sa.String(36), nullable=False),
        sa.Column('assessment_id', sa.String(36), nullable=False), sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'candidate_id'))
    op.create_index('ix_discovery_assessment_candidate', 'discovery_assessments', ['tenant_id', 'candidate_id', 'revision'])
    for table in ('discovery_assessments', 'discovery_idea_links'):
        op.create_index('ix_' + table + '_tenant_id', table, ['tenant_id'])
        if op.get_bind().dialect.name == 'sqlite':
            for verb in ('UPDATE', 'DELETE'):
                op.execute(f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT, 'discovery evidence is append-only'); END")
        else:
            op.execute("CREATE OR REPLACE FUNCTION reject_discovery_evidence_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'discovery evidence is append-only'; END $$")
            op.execute(f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_discovery_evidence_mutation()')


def downgrade():
    connection = op.get_bind()
    for table in ('discovery_assessments', 'discovery_idea_links'):
        if connection.execute(sa.text(f'SELECT 1 FROM {table} LIMIT 1')).first():
            raise RuntimeError('Export discovery evidence before downgrade')
    op.drop_table('discovery_idea_links')
    op.drop_table('discovery_assessments')
    if connection.dialect.name == 'postgresql':
        op.execute('DROP FUNCTION reject_discovery_evidence_mutation()')
