"""Configuration CAS separate from rule runtime bookkeeping."""
from alembic import op
import sqlalchemy as sa

revision='c949da8f4030'
down_revision='c948cb7e3920'
branch_labels=None
depends_on=None


def upgrade():
    op.add_column('rules',sa.Column('config_version',sa.Integer(),nullable=False,server_default='1'))
    op.create_table('rule_config_evidence',
        sa.Column('id',sa.String(100),primary_key=True),
        sa.Column('tenant_id',sa.String(100),nullable=False),
        sa.Column('rule_id',sa.String(100),nullable=False),
        sa.Column('config_version',sa.Integer(),nullable=False),
        sa.Column('action',sa.String(30),nullable=False),
        sa.Column('actor_hash',sa.String(64),nullable=True),
        sa.Column('observed_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('configured_at',sa.DateTime(timezone=True),nullable=True),
        sa.Column('source_note',sa.String(2000),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('snapshot_hash',sa.String(64),nullable=False),
        sa.Column('payload_hash',sa.String(64),nullable=True),
        sa.Column('idempotency_key',sa.String(100),nullable=True),
        sa.UniqueConstraint('tenant_id','rule_id','config_version',name='uq_rule_config_version'),
        sa.UniqueConstraint('tenant_id','rule_id','idempotency_key',name='uq_rule_config_key'),
        sa.CheckConstraint('config_version > 0',name='ck_rule_config_version'),
        sa.CheckConstraint("action IN ('observed_current','configured')",name='ck_rule_config_action'),
        sa.CheckConstraint("action!='observed_current' OR (actor_hash IS NULL AND configured_at IS NULL AND config_version=1)",name='ck_rule_config_unknown_baseline'),
        sa.CheckConstraint('length(source_note) BETWEEN 3 AND 2000',name='ck_rule_config_note_length'),
        sa.CheckConstraint('length(snapshot_hash)=64 AND (payload_hash IS NULL OR length(payload_hash)=64) AND (actor_hash IS NULL OR length(actor_hash)=64)',name='ck_rule_config_hash_lengths'),
        sa.CheckConstraint('idempotency_key IS NULL OR length(idempotency_key) BETWEEN 1 AND 100',name='ck_rule_config_key_length'))
    op.create_index('ix_rule_config_history','rule_config_evidence',['tenant_id','rule_id','observed_at','id'])
    bind=op.get_bind()
    if bind.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            op.execute(f"CREATE TRIGGER rule_config_no_{verb.lower()} BEFORE {verb} ON rule_config_evidence BEGIN SELECT RAISE(ABORT,'Rule configuration evidence is append-only'); END")
        op.execute("CREATE TRIGGER rule_config_size BEFORE INSERT ON rule_config_evidence WHEN length(CAST(NEW.snapshot AS BLOB))>16384 BEGIN SELECT RAISE(ABORT,'Rule configuration snapshot exceeds 16 KiB'); END")
    elif bind.dialect.name=='postgresql':
        op.execute("""CREATE FUNCTION slim_rule_config_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'Rule configuration evidence is append-only'; END IF;
 IF octet_length(NEW.snapshot::text)>16384 THEN RAISE EXCEPTION 'Rule configuration snapshot exceeds 16 KiB'; END IF;
 RETURN NEW;
END $$""")
        op.execute('CREATE TRIGGER rule_config_immutable BEFORE INSERT OR UPDATE OR DELETE ON rule_config_evidence FOR EACH ROW EXECUTE FUNCTION slim_rule_config_guard()')
    else:raise RuntimeError('Unsupported rule configuration database dialect')


def downgrade():
    bind=op.get_bind()
    if bind.dialect.name=='postgresql':op.execute('LOCK TABLE rules,rule_config_evidence IN ACCESS EXCLUSIVE MODE')
    else:op.execute('UPDATE rules SET id=id WHERE 1=0')
    if bind.scalar(sa.text('SELECT EXISTS(SELECT 1 FROM rule_config_evidence)')) or bind.scalar(sa.text('SELECT EXISTS(SELECT 1 FROM rules WHERE config_version!=1)')):
        raise RuntimeError('Cannot downgrade used rule configuration history')
    op.drop_table('rule_config_evidence')
    if bind.dialect.name=='postgresql':op.execute('DROP FUNCTION slim_rule_config_guard()')
    with op.batch_alter_table('rules') as batch:batch.drop_column('config_version')
