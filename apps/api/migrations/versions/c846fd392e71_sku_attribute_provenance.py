"""Versioned operational annotations and immutable provenance history."""
from alembic import op
import sqlalchemy as sa

revision='c846fd392e71'
down_revision='ad4502e39170'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('sku_attributes',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('sku_id',sa.String(),nullable=False),sa.Column('key',sa.String(80),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('sku_version',sa.Integer(),nullable=False),
        sa.Column('value',sa.JSON(),nullable=False),sa.Column('owner_role',sa.String(40),nullable=False),
        sa.Column('source_kind',sa.String(40),nullable=False),sa.Column('source_ref',sa.String(200),nullable=False),
        sa.Column('effective_on',sa.Date(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','sku_id','key',name='uq_sku_attribute_key'))
    op.create_index('ix_sku_attributes_tenant_id','sku_attributes',['tenant_id'])
    op.create_table('sku_attribute_history',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('sku_id',sa.String(),nullable=False),sa.Column('key',sa.String(80),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('sku_version',sa.Integer(),nullable=False),sa.Column('owner_role',sa.String(40),nullable=False),
        sa.Column('source_kind',sa.String(40),nullable=False),sa.Column('effective_on',sa.Date(),nullable=False),
        sa.Column('idempotency_key',sa.String(36),nullable=False),sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('previous_hash',sa.String(64),nullable=True),sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','sku_id','key','version',name='uq_sku_attribute_history_version'),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_sku_attribute_request'))
    op.create_index('ix_sku_attribute_history_tenant_id','sku_attribute_history',['tenant_id'])
    op.create_index('ix_sku_attribute_history_page','sku_attribute_history',['tenant_id','sku_id','key','created_at','id'])
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER sku_attribute_history_no_{verb.lower()} BEFORE {verb} ON sku_attribute_history BEGIN SELECT RAISE(ABORT,'SKU annotation history is append-only'); END"))
    elif connection.dialect.name=='postgresql':
        connection.execute(sa.text("CREATE FUNCTION reject_sku_attribute_history_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'SKU annotation history is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER sku_attribute_history_immutable BEFORE UPDATE OR DELETE ON sku_attribute_history FOR EACH ROW EXECUTE FUNCTION reject_sku_attribute_history_mutation()'))
    else:raise RuntimeError('Unsupported database dialect')

def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE sku_attributes,sku_attribute_history IN ACCESS EXCLUSIVE MODE'))
    else:connection.execute(sa.text('UPDATE skus SET id=id WHERE 0=1'))
    if any(connection.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')) for table in ('sku_attributes','sku_attribute_history')):
        raise RuntimeError('Cannot downgrade operational annotations or history; restore a verified backup')
    if connection.dialect.name=='sqlite':
        for verb in ('update','delete'):connection.execute(sa.text(f'DROP TRIGGER sku_attribute_history_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER sku_attribute_history_immutable ON sku_attribute_history'))
        connection.execute(sa.text('DROP FUNCTION reject_sku_attribute_history_mutation()'))
    op.drop_table('sku_attribute_history');op.drop_table('sku_attributes')
