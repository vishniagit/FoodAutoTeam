"""Explicit, nullable SKU procurement parameters and append-only versions."""
from alembic import op
import sqlalchemy as sa

revision='f2b8d0e351c7'
down_revision='e1c7a9d240b6'
branch_labels=depends_on=None


def common():
    return [sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
            sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('sku_procurement_parameters',*common(),sa.Column('sku_id',sa.String(),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('supplier_id',sa.String(),nullable=True),
        sa.Column('unit_price',sa.Numeric(18,6),nullable=True),
        *(sa.Column(k,sa.Integer(),nullable=True) for k in ('production_days','delivery_days','moq','pack_units','shelf_life_days','safety_days')),
        sa.Column('source_ref',sa.String(1000),nullable=False),sa.Column('effective_on',sa.Date(),nullable=False),
        sa.UniqueConstraint('tenant_id','sku_id'),sa.CheckConstraint('version > 0',name='ck_procurement_version'),
        sa.CheckConstraint('(unit_price IS NULL OR unit_price > 0) AND (production_days IS NULL OR production_days >= 0) AND (delivery_days IS NULL OR delivery_days >= 0) AND (moq IS NULL OR moq > 0) AND (pack_units IS NULL OR pack_units > 0) AND (shelf_life_days IS NULL OR shelf_life_days > 0) AND (safety_days IS NULL OR safety_days >= 0)',name='ck_procurement_parameters'))
    op.create_table('sku_procurement_parameter_history',*common(),sa.Column('sku_id',sa.String(),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('created_by',sa.String(200),nullable=False),sa.UniqueConstraint('tenant_id','sku_id','version'))
    for table in ('sku_procurement_parameters','sku_procurement_parameter_history'):
        op.create_index('ix_'+table+'_tenant_id',table,['tenant_id'])
    if op.get_bind().dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            op.execute(f"CREATE TRIGGER sku_procurement_parameter_history_no_{verb.lower()} BEFORE {verb} ON sku_procurement_parameter_history BEGIN SELECT RAISE(ABORT, 'procurement history is append-only'); END")
    else:
        op.execute("CREATE FUNCTION reject_procurement_history_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'procurement history is append-only'; END $$")
        op.execute('CREATE TRIGGER sku_procurement_history_immutable BEFORE UPDATE OR DELETE ON sku_procurement_parameter_history FOR EACH ROW EXECUTE FUNCTION reject_procurement_history_mutation()')


def downgrade():
    op.drop_table('sku_procurement_parameter_history');op.drop_table('sku_procurement_parameters')
    if op.get_bind().dialect.name=='postgresql':op.execute('DROP FUNCTION reject_procurement_history_mutation()')
