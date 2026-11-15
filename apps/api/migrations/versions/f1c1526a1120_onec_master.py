"""F1: confirmed 1C factors, warehouse exclusions and expected movements."""
from alembic import op
import sqlalchemy as sa

revision = 'f1c1526a1120'
down_revision = 'f3c4d5e6a7b8'
branch_labels = depends_on = None


def upgrade():
    op.add_column('product_links', sa.Column('unit_factor', sa.Numeric(18, 6), nullable=False, server_default='1'))
    op.add_column('onec_stock_settings', sa.Column('excluded_warehouses', sa.JSON(), nullable=False, server_default='[]'))
    op.create_table('inventory_expected_movements',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('sku_id', sa.String(), nullable=False),
        sa.Column('kind', sa.String(40), nullable=False),
        sa.Column('reference', sa.String(200), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('snapshot_id', sa.String(), nullable=True),
        sa.Column('accounted_snapshot_id', sa.String(), nullable=True),
        sa.Column('accounted_by', sa.String(200), nullable=True),
        sa.UniqueConstraint('tenant_id', 'kind', 'reference'))
    op.create_index('ix_inventory_expected_movements_sku_id', 'inventory_expected_movements', ['sku_id'])
    op.create_index('ix_inventory_expected_movements_tenant_id', 'inventory_expected_movements', ['tenant_id'])


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text('SELECT count(*) FROM inventory_expected_movements')):
        raise RuntimeError('Reconcile and preserve inventory movement evidence before downgrade')
    if connection.scalar(sa.text('SELECT count(*) FROM product_links WHERE unit_factor != 1')):
        raise RuntimeError('Preserve confirmed 1C factors before downgrade')
    if connection.scalar(sa.text("SELECT count(*) FROM onec_stock_settings WHERE CAST(excluded_warehouses AS TEXT) != '[]'")):
        raise RuntimeError('Preserve warehouse exclusions before downgrade')
    op.drop_table('inventory_expected_movements')
    with op.batch_alter_table('onec_stock_settings') as batch:
        batch.drop_column('excluded_warehouses')
    with op.batch_alter_table('product_links') as batch:
        batch.drop_column('unit_factor')
