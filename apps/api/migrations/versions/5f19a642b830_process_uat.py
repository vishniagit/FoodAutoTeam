"""v36 immutable manual role UAT plans and attestations."""
from alembic import op
import sqlalchemy as sa

revision = '5f19a642b830'
down_revision = '94b783d52a10'
branch_labels = None
depends_on = None
TABLES = ('process_uat_plans', 'process_uat_evidence')


def upgrade():
    op.create_table('process_uat_plans',
        sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('map_id', sa.String(), nullable=False), sa.Column('map_version_id', sa.String(), nullable=False),
        sa.Column('map_number', sa.Integer(), nullable=False), sa.Column('map_head_version', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(40), nullable=False), sa.Column('title', sa.String(200), nullable=False),
        sa.Column('source_note', sa.String(500), nullable=False), sa.Column('plan_fingerprint', sa.String(64), nullable=False),
        sa.Column('source_hash', sa.String(64), nullable=False), sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('bindings', sa.JSON(), nullable=False), sa.Column('idempotency_key', sa.String(100), nullable=False),
        sa.Column('payload_hash', sa.String(64), nullable=False), sa.Column('actor', sa.String(200), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('tenant_id', 'idempotency_key', name='uq_process_uat_plan_key'))
    op.create_index('ix_process_uat_plans_tenant_id', 'process_uat_plans', ['tenant_id'])
    op.create_index('ix_process_uat_plan_history', 'process_uat_plans', ['tenant_id', 'role', 'created_at', 'id'])
    op.create_table('process_uat_evidence',
        sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('plan_id', sa.String(), nullable=False), sa.Column('case_id', sa.String(120), nullable=False),
        sa.Column('sequence', sa.Integer(), nullable=False), sa.Column('verdict', sa.String(20), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=False), sa.Column('evidence_fingerprint', sa.String(64), nullable=False),
        sa.Column('idempotency_key', sa.String(100), nullable=False), sa.Column('payload_hash', sa.String(64), nullable=False),
        sa.Column('actor', sa.String(200), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('tenant_id', 'idempotency_key', name='uq_process_uat_evidence_key'),
        sa.UniqueConstraint('tenant_id', 'plan_id', 'case_id', 'sequence', name='uq_process_uat_case_sequence'))
    op.create_index('ix_process_uat_evidence_tenant_id', 'process_uat_evidence', ['tenant_id'])
    op.create_index('ix_process_uat_evidence_history', 'process_uat_evidence', ['tenant_id', 'plan_id', 'created_at', 'id'])
    op.create_index('ix_process_uat_case_history', 'process_uat_evidence', ['tenant_id', 'plan_id', 'case_id', 'sequence'])
    connection = op.get_bind()
    for table in TABLES:
        if connection.dialect.name == 'sqlite':
            for verb in ('UPDATE', 'DELETE'):
                connection.execute(sa.text(f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT, 'manual UAT evidence is append-only'); END"))
        else:
            connection.execute(sa.text(f"CREATE FUNCTION reject_{table}_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'manual UAT evidence is append-only'; END $$"))
            connection.execute(sa.text(f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_{table}_mutation()'))


def downgrade():
    connection = op.get_bind()
    if connection.dialect.name == 'postgresql':
        connection.execute(sa.text('LOCK TABLE process_uat_plans, process_uat_evidence IN ACCESS EXCLUSIVE MODE'))
    else:
        connection.execute(sa.text('UPDATE process_maps SET id=id WHERE 0=1'))
    if any(connection.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')) for table in TABLES):
        raise RuntimeError('Cannot downgrade saved manual UAT plans or evidence; restore a verified backup')
    for table in reversed(TABLES):
        if connection.dialect.name == 'sqlite':
            for verb in ('update', 'delete'): connection.execute(sa.text(f'DROP TRIGGER {table}_no_{verb}'))
        else:
            connection.execute(sa.text(f'DROP TRIGGER {table}_immutable ON {table}'))
            connection.execute(sa.text(f'DROP FUNCTION reject_{table}_mutation()'))
        op.drop_table(table)
