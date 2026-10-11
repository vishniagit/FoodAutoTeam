"""Frozen additive access-policy declarations; actor integration is separate."""
revision='c960258aebe0'
down_revision='c9591479dad0'
branch_labels=None
depends_on=None
from alembic import op
import sqlalchemy as sa

def upgrade():
    op.create_table('access_policies',
        sa.Column('id',sa.String(),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('subject_hash',sa.String(length=64),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('configuration',sa.JSON(),nullable=False),
        sa.Column('configuration_hash',sa.String(length=64),nullable=False),
        sa.Column('identity_source',sa.JSON(),nullable=False),
        sa.Column('source_ref',sa.String(length=200),nullable=False),
        sa.Column('source_note',sa.String(length=2000),nullable=False),
        sa.Column('head_hash',sa.String(length=64),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','subject_hash',name='uq_access_policy_subject'),
    )
    op.create_index('ix_access_policies_page','access_policies',['tenant_id', 'created_at', 'id'],unique=False)
    op.create_index('ix_access_policies_tenant_id','access_policies',['tenant_id'],unique=False)
    op.create_table('access_policy_evidence',
        sa.Column('id',sa.String(),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('policy_id',sa.String(),nullable=False),
        sa.Column('subject_hash',sa.String(length=64),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('idempotency_key',sa.String(length=36),nullable=False),
        sa.Column('request_hash',sa.String(length=64),nullable=False),
        sa.Column('previous_hash',sa.String(length=64),nullable=True),
        sa.Column('fingerprint',sa.String(length=64),nullable=False),
        sa.Column('actor_hash',sa.String(length=64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_access_policy_evidence_request'),
        sa.UniqueConstraint('tenant_id','policy_id','version',name='uq_access_policy_evidence_version'),
    )
    op.create_index('ix_access_policy_evidence_tenant_id','access_policy_evidence',['tenant_id'],unique=False)
    op.create_index('ix_access_policy_history_page','access_policy_evidence',['tenant_id', 'policy_id', 'created_at', 'id'],unique=False)
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER access_policy_evidence_no_{verb.lower()} BEFORE {verb} ON access_policy_evidence BEGIN SELECT RAISE(ABORT,'access evidence is append-only'); END"))
    elif connection.dialect.name=='postgresql':
        connection.execute(sa.text("CREATE FUNCTION reject_access_policy_evidence_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'access evidence is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER access_policy_evidence_immutable BEFORE UPDATE OR DELETE ON access_policy_evidence FOR EACH ROW EXECUTE FUNCTION reject_access_policy_evidence_mutation()'))
    else:raise RuntimeError('Unsupported dialect')

def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE access_policies,access_policy_evidence IN ACCESS EXCLUSIVE MODE'))
    elif connection.dialect.name=='sqlite':connection.execute(sa.text('UPDATE access_policies SET id=id WHERE 0=1'))
    else:raise RuntimeError('Unsupported dialect')
    if any(connection.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')) for table in ('access_policies','access_policy_evidence')):raise RuntimeError('Cannot drop saved access policies; restore a verified backup')
    if connection.dialect.name=='sqlite':
        for verb in ('update','delete'):connection.execute(sa.text(f'DROP TRIGGER access_policy_evidence_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER access_policy_evidence_immutable ON access_policy_evidence'))
        connection.execute(sa.text('DROP FUNCTION reject_access_policy_evidence_mutation()'))
    op.drop_table('access_policy_evidence')
    op.drop_table('access_policies')
