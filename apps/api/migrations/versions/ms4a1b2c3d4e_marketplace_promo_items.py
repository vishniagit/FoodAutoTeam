"""SKU participation snapshots for WB and Ozon promotions."""
from alembic import op
import sqlalchemy as sa

revision = 'ms4a1b2c3d4e'
down_revision = 'ms3a1b2c3d4e'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('marketplace_sync_streams', sa.Column('promo_state', sa.JSON()))
    op.add_column('marketplace_offers', sa.Column('product_id', sa.String(120)))
    op.create_index('ix_marketplace_offer_product', 'marketplace_offers', ['tenant_id', 'account_id', 'product_id'])
    op.create_table(
        'marketplace_promo_items',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('account_id', sa.String(), nullable=False),
        sa.Column('provider', sa.String(10), nullable=False),
        sa.Column('promo_id', sa.String(120), nullable=False),
        sa.Column('external_sku', sa.String(120), nullable=False),
        sa.Column('in_action', sa.Boolean(), nullable=False),
        sa.Column('price', sa.Numeric(18, 2)),
        sa.Column('plan_price', sa.Numeric(18, 2)),
        sa.Column('discount', sa.Numeric(7, 2)),
        sa.Column('plan_discount', sa.Numeric(7, 2)),
        sa.Column('currency', sa.String(3)),
        sa.Column('captured_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('promo_type', sa.String(60), nullable=False),
        sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('raw', sa.JSON(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'account_id', 'provider', 'promo_id', 'external_sku', name='uq_marketplace_promo_item'),
    )
    op.create_index('ix_marketplace_promo_items_tenant_id', 'marketplace_promo_items', ['tenant_id'])
    op.create_index('ix_marketplace_promo_side', 'marketplace_promo_items',
                    ['tenant_id', 'account_id', 'provider', 'promo_id', 'in_action'])


def downgrade():
    op.drop_table('marketplace_promo_items')
    op.drop_index('ix_marketplace_offer_product', table_name='marketplace_offers')
    op.drop_column('marketplace_offers', 'product_id')
    op.drop_column('marketplace_sync_streams', 'promo_state')
