"""Immutable design revision history and image assets."""
from alembic import op
import sqlalchemy as sa

revision = 'ef44ac902b31'
down_revision = 'd29483be7160'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('design_project_revisions',
        sa.Column('id',sa.String(100),primary_key=True),sa.Column('tenant_id',sa.String(100),nullable=False),
        sa.Column('project_id',sa.String(100),nullable=False),sa.Column('project_version',sa.Integer(),nullable=False),
        sa.Column('action',sa.String(30),nullable=False),sa.Column('actor',sa.String(1024),nullable=True),
        sa.Column('event_at',sa.DateTime(timezone=True),nullable=True),sa.Column('captured_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('source_state',sa.String(30),nullable=False),sa.Column('source_reasons',sa.JSON(),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('snapshot_hash',sa.String(64),nullable=False),
        sa.Column('previous_hash',sa.String(64),nullable=True),sa.Column('chain_hash',sa.String(64),nullable=False),
        sa.UniqueConstraint('tenant_id','project_id','project_version',name='uq_design_project_revision_version'),
        sa.CheckConstraint('project_version > 0',name='ck_design_revision_version'),
        sa.CheckConstraint("action IN ('observed_current','created','edited','submitted','approved','rejected')",name='ck_design_revision_action'),
        sa.CheckConstraint("action != 'observed_current' OR (actor IS NULL AND event_at IS NULL)",name='ck_design_revision_observed_unknown'),
        sa.CheckConstraint("source_state IN ('available','insufficient_sources')",name='ck_design_revision_source'),
        sa.CheckConstraint('length(snapshot_hash)=64 AND length(chain_hash)=64',name='ck_design_revision_hashes'),
        sa.CheckConstraint('length(id) BETWEEN 1 AND 100 AND length(tenant_id) BETWEEN 1 AND 100 AND length(project_id) BETWEEN 1 AND 100 AND (actor IS NULL OR length(actor) BETWEEN 1 AND 1024)',name='ck_design_revision_refs'))
    op.create_index('ix_design_revision_history','design_project_revisions',['tenant_id','project_id','captured_at','id'])
    bind=op.get_bind()
    if bind.dialect.name=='sqlite':
        for table,prefix in [('design_project_revisions','design_revision'),('design_assets','design_asset')]:
            for action in ['UPDATE','DELETE']:
                op.execute(f"CREATE TRIGGER {prefix}_no_{action.lower()} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'Design evidence is append-only'); END")
        op.execute("CREATE TRIGGER design_revision_snapshot_limit BEFORE INSERT ON design_project_revisions WHEN length(CAST(NEW.snapshot AS BLOB))>65536 OR length(CAST(NEW.source_reasons AS BLOB))>2048 BEGIN SELECT RAISE(ABORT,'Design revision source limits exceeded'); END")
    elif bind.dialect.name=='postgresql':
        op.execute("""CREATE FUNCTION slim_design_revision_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP != 'INSERT' THEN RAISE EXCEPTION 'Design evidence is append-only'; END IF;
          IF octet_length(NEW.snapshot::text)>65536 OR octet_length(NEW.source_reasons::text)>2048 THEN RAISE EXCEPTION 'Design revision source limits exceeded'; END IF;
          RETURN NEW;
        END $$""")
        op.execute('CREATE TRIGGER design_revision_immutable BEFORE INSERT OR UPDATE OR DELETE ON design_project_revisions FOR EACH ROW EXECUTE FUNCTION slim_design_revision_guard()')
        op.execute("CREATE FUNCTION slim_design_asset_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Design assets are append-only'; END $$")
        op.execute('CREATE TRIGGER design_asset_immutable BEFORE UPDATE OR DELETE ON design_assets FOR EACH ROW EXECUTE FUNCTION slim_design_asset_guard()')


def downgrade():
    bind=op.get_bind()
    # Acquire exclusion before checking, never discard captured evidence.
    if bind.dialect.name=='postgresql':op.execute('LOCK TABLE design_project_revisions IN ACCESS EXCLUSIVE MODE')
    elif bind.dialect.name=='sqlite':
        # A guaranteed no-row write establishes the SQLite writer lock without
        # firing row UPDATE guards; this transaction remains owned by Alembic.
        op.execute('UPDATE design_project_revisions SET id=id WHERE 1=0')
    if bind.scalar(sa.text('SELECT EXISTS(SELECT 1 FROM design_project_revisions)')):
        raise RuntimeError('Cannot downgrade populated design history')
    if bind.dialect.name=='sqlite':
        for name in ['design_asset_no_update','design_asset_no_delete']:op.execute(f'DROP TRIGGER {name}')
    elif bind.dialect.name=='postgresql':
        op.execute('DROP TRIGGER design_asset_immutable ON design_assets')
        op.execute('DROP FUNCTION slim_design_asset_guard()')
    op.drop_index('ix_design_revision_history',table_name='design_project_revisions')
    op.drop_table('design_project_revisions')
    if bind.dialect.name=='postgresql':op.execute('DROP FUNCTION slim_design_revision_guard()')

