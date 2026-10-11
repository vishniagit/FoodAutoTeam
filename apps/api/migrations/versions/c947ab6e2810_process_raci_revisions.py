"""Explicit immutable RACI assignments, without process activation."""
from alembic import op
import sqlalchemy as sa

revision='c947ab6e2810'
down_revision='c846fd392e71'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('process_raci_revisions',
        sa.Column('id',sa.String(100),primary_key=True),
        sa.Column('tenant_id',sa.String(100),nullable=False),
        sa.Column('map_id',sa.String(100),nullable=False),
        sa.Column('map_version_id',sa.String(100),nullable=False),
        sa.Column('map_number',sa.Integer(),nullable=False),
        sa.Column('revision',sa.Integer(),nullable=False),
        sa.Column('actor',sa.String(1024),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('effective_on',sa.Date(),nullable=False),
        sa.Column('source_note',sa.String(2000),nullable=False),
        sa.Column('source_hash',sa.String(64),nullable=False),
        sa.Column('snapshot_hash',sa.String(64),nullable=False),
        sa.Column('payload_hash',sa.String(64),nullable=False),
        sa.Column('idempotency_key',sa.String(100),nullable=False),
        sa.Column('state',sa.String(20),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.UniqueConstraint('tenant_id','map_version_id','revision',name='uq_process_raci_revision'),
        sa.UniqueConstraint('tenant_id','map_version_id','idempotency_key',name='uq_process_raci_key'),
        sa.CheckConstraint('revision > 0 AND map_number > 0',name='ck_process_raci_versions'),
        sa.CheckConstraint("state IN ('complete','incomplete')",name='ck_process_raci_state'),
        sa.CheckConstraint('length(source_hash)=64 AND length(snapshot_hash)=64 AND length(payload_hash)=64',name='ck_process_raci_hashes'),
        sa.CheckConstraint('length(id) BETWEEN 1 AND 100 AND length(tenant_id) BETWEEN 1 AND 100 AND length(map_id) BETWEEN 1 AND 100 AND length(map_version_id) BETWEEN 1 AND 100 AND length(actor) BETWEEN 1 AND 1024 AND length(source_note) BETWEEN 3 AND 2000 AND length(idempotency_key) BETWEEN 3 AND 100',name='ck_process_raci_text_bounds'))
    op.create_index('ix_process_raci_history','process_raci_revisions',['tenant_id','map_version_id','created_at','id'])
    bind=op.get_bind()
    if bind.dialect.name=='sqlite':
        for operation in ('UPDATE','DELETE'):
            op.execute(f"CREATE TRIGGER process_raci_no_{operation.lower()} BEFORE {operation} ON process_raci_revisions BEGIN SELECT RAISE(ABORT,'RACI revisions are append-only'); END")
        op.execute("CREATE TRIGGER process_raci_source_limit BEFORE INSERT ON process_raci_revisions WHEN length(CAST(NEW.snapshot AS BLOB))>2097152 BEGIN SELECT RAISE(ABORT,'RACI snapshot exceeds 2 MiB'); END")
    elif bind.dialect.name=='postgresql':
        op.execute("""CREATE FUNCTION slim_process_raci_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'RACI revisions are append-only'; END IF;
 IF octet_length(NEW.snapshot::text)>2097152 THEN RAISE EXCEPTION 'RACI snapshot exceeds 2 MiB'; END IF;
 RETURN NEW;
END $$""")
        op.execute('CREATE TRIGGER process_raci_immutable BEFORE INSERT OR UPDATE OR DELETE ON process_raci_revisions FOR EACH ROW EXECUTE FUNCTION slim_process_raci_guard()')
    else:raise RuntimeError('Unsupported RACI database dialect')


def downgrade():
    bind=op.get_bind()
    if bind.dialect.name=='postgresql':op.execute('LOCK TABLE process_raci_revisions IN ACCESS EXCLUSIVE MODE')
    elif bind.dialect.name=='sqlite':op.execute('UPDATE process_raci_revisions SET id=id WHERE 1=0')
    if bind.scalar(sa.text('SELECT EXISTS(SELECT 1 FROM process_raci_revisions)')):
        raise RuntimeError('Cannot downgrade populated RACI history')
    op.drop_table('process_raci_revisions')
    if bind.dialect.name=='postgresql':op.execute('DROP FUNCTION slim_process_raci_guard()')
