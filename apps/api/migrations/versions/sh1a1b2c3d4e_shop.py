"""Internet shop availability overrides and API key IP restrictions."""
import sqlalchemy as sa
from alembic import op

revision = 'sh1a1b2c3d4e'
down_revision = 'sa1a1b2c3d4e'
branch_labels = depends_on = None


def upgrade():
    op.add_column('api_clients', sa.Column('allowed_ips', sa.JSON(), nullable=False, server_default='[]'))
    op.create_table('shop_products',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('sku_id', sa.String(), sa.ForeignKey('skus.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('excluded', sa.Boolean(), nullable=False),
        sa.Column('reserve_units', sa.Integer()),
        sa.Column('max_units', sa.Integer()),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('updated_by', sa.String(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table('shop_products')
    with op.batch_alter_table('api_clients') as batch:
        batch.drop_column('allowed_ips')
