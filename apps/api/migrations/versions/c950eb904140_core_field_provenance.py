"""Frozen core-field provenance schema and append-only guards."""
from alembic import op
import sqlalchemy as sa

revision='c950eb904140'
down_revision='c949da8f4030'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('core_field_provenance',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('sku_id',sa.String(),nullable=False),sa.Column('field_key',sa.String(40),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('sku_version',sa.Integer(),nullable=False),
        sa.Column('field_value_hash',sa.String(64),nullable=False),sa.Column('captured_value',sa.JSON(),nullable=True),
        sa.Column('owner_role',sa.String(40),nullable=True),sa.Column('source_system',sa.String(40),nullable=True),
        sa.Column('source_ref',sa.String(200),nullable=True),sa.Column('effective_on',sa.Date(),nullable=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','sku_id','field_key',name='uq_core_field_binding'))
    op.create_index('ix_core_field_provenance_tenant_id','core_field_provenance',['tenant_id'])
    op.create_table('core_field_history',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('sku_id',sa.String(),nullable=False),sa.Column('field_key',sa.String(40),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('sku_version',sa.Integer(),nullable=False),
        sa.Column('field_value_hash',sa.String(64),nullable=False),sa.Column('owner_role',sa.String(40),nullable=True),
        sa.Column('source_system',sa.String(40),nullable=True),sa.Column('effective_on',sa.Date(),nullable=True),
        sa.Column('idempotency_key',sa.String(36),nullable=False),sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('previous_hash',sa.String(64),nullable=True),sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','sku_id','field_key','version',name='uq_core_field_history_version'),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_core_field_request'))
    op.create_index('ix_core_field_history_tenant_id','core_field_history',['tenant_id'])
    op.create_index('ix_core_field_history_page','core_field_history',['tenant_id','sku_id','field_key','created_at','id'])
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER core_field_history_no_{verb.lower()} BEFORE {verb} ON core_field_history BEGIN SELECT RAISE(ABORT,'core-field history is append-only'); END"))
    elif connection.dialect.name=='postgresql':
        connection.execute(sa.text("CREATE FUNCTION reject_core_field_history_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'core-field history is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER core_field_history_immutable BEFORE UPDATE OR DELETE ON core_field_history FOR EACH ROW EXECUTE FUNCTION reject_core_field_history_mutation()'))
    else:raise RuntimeError('Unsupported database')

def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE core_field_provenance,core_field_history IN ACCESS EXCLUSIVE MODE'))
    else:connection.execute(sa.text('UPDATE skus SET id=id WHERE 0=1'))
    if any(connection.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')) for table in ('core_field_provenance','core_field_history')):
        raise RuntimeError('Cannot downgrade saved field provenance; restore verified backup')
    if connection.dialect.name=='sqlite':
        for verb in ('update','delete'):connection.execute(sa.text(f'DROP TRIGGER core_field_history_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER core_field_history_immutable ON core_field_history'))
        connection.execute(sa.text('DROP FUNCTION reject_core_field_history_mutation()'))
    op.drop_table('core_field_history');op.drop_table('core_field_provenance')
