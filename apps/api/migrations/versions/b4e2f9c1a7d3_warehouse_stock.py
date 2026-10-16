"""Own warehouse stock snapshots loaded from 1C (additive)."""
from alembic import op
import sqlalchemy as sa
revision = 'b4e2f9c1a7d3'
down_revision = 'a8c1d5e2f7b3'
branch_labels = None
depends_on = None


def base():
    return [sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
            sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('warehouse_stock_snapshots',*base(),
        sa.Column('as_of',sa.Date(),nullable=False),sa.Column('source',sa.String(20),nullable=False),sa.Column('filename',sa.String(255),nullable=False),
        sa.Column('payload_hash',sa.String(64),nullable=False),sa.Column('row_count',sa.Integer(),nullable=False),sa.Column('total',sa.Numeric(18,3),nullable=False),
        sa.Column('author',sa.String(200),nullable=False),sa.Column('summary',sa.JSON(),nullable=False))
    op.create_index('ix_warehouse_stock_snapshots_tenant_id','warehouse_stock_snapshots',['tenant_id'])
    op.create_index('ix_warehouse_stock_snapshots_tenant_as_of','warehouse_stock_snapshots',['tenant_id','as_of'])
    op.create_table('warehouse_stock_rows',*base(),
        sa.Column('snapshot_id',sa.String(),nullable=False),sa.Column('warehouse',sa.String(200),nullable=False),sa.Column('code',sa.String(64),nullable=False),
        sa.Column('name',sa.String(500),nullable=False),sa.Column('quantity',sa.Numeric(18,3),nullable=False))
    op.create_index('ix_warehouse_stock_rows_tenant_id','warehouse_stock_rows',['tenant_id'])
    op.create_index('ix_warehouse_stock_rows_snapshot_id','warehouse_stock_rows',['snapshot_id'])


def downgrade():
    op.drop_index('ix_warehouse_stock_rows_snapshot_id',table_name='warehouse_stock_rows')
    op.drop_index('ix_warehouse_stock_rows_tenant_id',table_name='warehouse_stock_rows')
    op.drop_table('warehouse_stock_rows')
    op.drop_index('ix_warehouse_stock_snapshots_tenant_as_of',table_name='warehouse_stock_snapshots')
    op.drop_index('ix_warehouse_stock_snapshots_tenant_id',table_name='warehouse_stock_snapshots')
    op.drop_table('warehouse_stock_snapshots')
