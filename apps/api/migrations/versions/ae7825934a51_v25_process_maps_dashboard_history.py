"""v25 immutable process versions and personal dashboard observations."""
from alembic import op
import sqlalchemy as sa

revision = 'ae7825934a51'
down_revision = 'dbe14c7c2a10'
branch_labels = None
depends_on = None
TABLES = ('process_maps', 'process_map_versions', 'dashboard_snapshots')
IMMUTABLE = ('process_map_versions', 'dashboard_snapshots')


def upgrade():
    # Fixed definitions generated from v25 metadata; do not import mutable models.
    op.create_table('process_maps',
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('current_version', sa.Integer(), nullable=False),
    sa.Column('creator', sa.String(), nullable=False),
    sa.Column('idempotency_key', sa.String(length=100), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'idempotency_key')
    )
    op.create_index(op.f('ix_process_maps_tenant_id'), 'process_maps', ['tenant_id'], unique=False)
    op.create_table('process_map_versions',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('map_id', sa.String(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('source_xml', sa.Text(), nullable=False),
    sa.Column('source_sha256', sa.String(length=64), nullable=False),
    sa.Column('source_note', sa.String(length=2000), nullable=False),
    sa.Column('normalized', sa.JSON(), nullable=False),
    sa.Column('lane_roles', sa.JSON(), nullable=False),
    sa.Column('mappings', sa.JSON(), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('idempotency_key', sa.String(length=100), nullable=False),
    sa.Column('created_by', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'map_id', 'idempotency_key'),
    sa.UniqueConstraint('tenant_id', 'map_id', 'number')
    )
    op.create_index(op.f('ix_process_map_versions_map_id'), 'process_map_versions', ['map_id'], unique=False)
    op.create_index(op.f('ix_process_map_versions_tenant_id'), 'process_map_versions', ['tenant_id'], unique=False)
    op.create_table('dashboard_snapshots',
    sa.Column('actor', sa.String(length=200), nullable=False),
    sa.Column('roles', sa.JSON(), nullable=False),
    sa.Column('permissions', sa.JSON(), nullable=False),
    sa.Column('scope_hash', sa.String(length=64), nullable=False),
    sa.Column('as_of', sa.DateTime(timezone=True), nullable=False),
    sa.Column('period_start', sa.Date(), nullable=False),
    sa.Column('period_end', sa.Date(), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('source_hash', sa.String(length=64), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.Column('idempotency_key', sa.String(length=100), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'actor', 'idempotency_key', name='uq_dashboard_snapshot_key')
    )
    op.create_index('ix_dashboard_scope_asof', 'dashboard_snapshots', ['tenant_id', 'actor', 'scope_hash', 'as_of', 'id'], unique=False)
    op.create_index(op.f('ix_dashboard_snapshots_tenant_id'), 'dashboard_snapshots', ['tenant_id'], unique=False)

    connection = op.get_bind()
    if connection.dialect.name == 'sqlite':
        for name in IMMUTABLE:
            for verb in ('UPDATE', 'DELETE'):
                connection.execute(sa.text(f"CREATE TRIGGER {name}_no_{verb.lower()} BEFORE {verb} ON {name} BEGIN SELECT RAISE(ABORT, 'v25 evidence is append-only'); END"))
    else:
        connection.execute(sa.text("CREATE FUNCTION reject_v25_evidence_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'v25 evidence is append-only'; END $$"))
        for name in IMMUTABLE:
            connection.execute(sa.text(f'CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION reject_v25_evidence_mutation()'))


def downgrade():
    connection = op.get_bind()
    # Check every table before dropping any guard/table. Evidence is never erased.
    for name in TABLES:
        if connection.scalar(sa.text(f'SELECT COUNT(*) FROM {name}')):
            raise RuntimeError('Cannot downgrade saved v25 records; restore a verified backup')
    if connection.dialect.name == 'sqlite':
        for name in IMMUTABLE:
            for verb in ('update', 'delete'):
                connection.execute(sa.text(f'DROP TRIGGER {name}_no_{verb}'))
    else:
        for name in IMMUTABLE:
            connection.execute(sa.text(f'DROP TRIGGER {name}_immutable ON {name}'))
        connection.execute(sa.text('DROP FUNCTION reject_v25_evidence_mutation()'))
    for name in reversed(TABLES):
        op.drop_table(name)
