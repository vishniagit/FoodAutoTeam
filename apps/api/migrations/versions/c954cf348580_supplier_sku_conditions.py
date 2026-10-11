revision='c954cf348580'
down_revision='c953be237470'
branch_labels=None
depends_on=None

"""Frozen supplier/SKU preparation DDL; unregistered outside versions."""
from alembic import op
import sqlalchemy as sa

def upgrade():
    op.create_table('supplier_sku_conditions',
        sa.Column('id',sa.String(),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('sku_id',sa.String(),nullable=False),
        sa.Column('supplier_id',sa.String(),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('sku_version',sa.Integer(),nullable=False),
        sa.Column('supplier_version',sa.Integer(),nullable=False),
        sa.Column('assignment',sa.String(length=20),nullable=False),
        sa.Column('state',sa.String(length=20),nullable=False),
        sa.Column('lead_days',sa.Integer(),nullable=True),
        sa.Column('moq',sa.Integer(),nullable=True),
        sa.Column('pack_units',sa.Integer(),nullable=True),
        sa.Column('conditions',sa.String(length=2000),nullable=False),
        sa.Column('source_ref',sa.String(length=200),nullable=False),
        sa.Column('effective_on',sa.Date(),nullable=False),
        sa.Column('reference_kind',sa.String(length=20),nullable=True),
        sa.Column('reference_id',sa.String(),nullable=True),
        sa.Column('reference_version',sa.Integer(),nullable=True),
        sa.Column('reference_hash',sa.String(length=64),nullable=True),
        sa.Column('head_hash',sa.String(length=64),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','sku_id','supplier_id',name='uq_supplier_sku_pair')
    )
    op.create_index('ix_supplier_sku_conditions_page','supplier_sku_conditions',['tenant_id', 'created_at', 'id'],unique=False)
    op.create_index('ix_supplier_sku_conditions_tenant_id','supplier_sku_conditions',['tenant_id'],unique=False)
    op.create_index('uq_active_primary_supplier_sku','supplier_sku_conditions',['tenant_id', 'sku_id'],unique=True,sqlite_where=sa.text("assignment='primary' AND state='active'"),postgresql_where=sa.text("assignment='primary' AND state='active'"))
    op.create_table('supplier_sku_condition_history',
        sa.Column('id',sa.String(),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('binding_id',sa.String(),nullable=False),
        sa.Column('sku_id',sa.String(),nullable=False),
        sa.Column('supplier_id',sa.String(),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('action',sa.String(length=30),nullable=False),
        sa.Column('idempotency_key',sa.String(length=36),nullable=False),
        sa.Column('request_hash',sa.String(length=64),nullable=False),
        sa.Column('previous_hash',sa.String(length=64),nullable=True),
        sa.Column('fingerprint',sa.String(length=64),nullable=False),
        sa.Column('actor_hash',sa.String(length=64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','binding_id','version',name='uq_supplier_sku_history_version'),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_supplier_sku_history_request')
    )
    op.create_index('ix_supplier_sku_condition_history_tenant_id','supplier_sku_condition_history',['tenant_id'],unique=False)
    op.create_index('ix_supplier_sku_history_page','supplier_sku_condition_history',['tenant_id', 'binding_id', 'created_at', 'id'],unique=False)
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER supplier_sku_condition_history_no_{verb.lower()} BEFORE {verb} ON supplier_sku_condition_history BEGIN SELECT RAISE(ABORT,'supplier SKU history is append-only'); END"))
    elif connection.dialect.name=='postgresql':
        connection.execute(sa.text("CREATE FUNCTION reject_supplier_sku_history_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'supplier SKU history is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER supplier_sku_history_immutable BEFORE UPDATE OR DELETE ON supplier_sku_condition_history FOR EACH ROW EXECUTE FUNCTION reject_supplier_sku_history_mutation()'))
    else:raise RuntimeError('Unsupported dialect')

def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE supplier_sku_conditions,supplier_sku_condition_history IN ACCESS EXCLUSIVE MODE'))
    else:connection.execute(sa.text('UPDATE skus SET id=id WHERE 0=1'))
    if any(connection.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')) for table in ('supplier_sku_conditions','supplier_sku_condition_history')):
        raise RuntimeError('Cannot downgrade saved supplier/SKU conditions; restore verified backup')
    if connection.dialect.name=='sqlite':
        for verb in ('update','delete'):connection.execute(sa.text(f'DROP TRIGGER supplier_sku_condition_history_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER supplier_sku_history_immutable ON supplier_sku_condition_history'))
        connection.execute(sa.text('DROP FUNCTION reject_supplier_sku_history_mutation()'))
    op.drop_table('supplier_sku_condition_history')
    op.drop_table('supplier_sku_conditions')
