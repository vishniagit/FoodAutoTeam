"""New workspace signal rules (additive)."""
from alembic import op
import sqlalchemy as sa
revision = 'a8f201c4d620'
down_revision = '96ffdcb485e2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_index('ix_marketplace_offer_tenant_sku','marketplace_offers',['tenant_id','sku_id'])
    op.create_index('ix_marketplace_fact_identity_period','marketplace_facts',['tenant_id','account_id','external_sku','kind','day'])
    op.create_table('workspace_product_details',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('sku_id',sa.String(),nullable=False),sa.Column('is_bundle',sa.Boolean(),nullable=False),sa.Column('photo_url',sa.String(2000)),
        sa.UniqueConstraint('tenant_id','sku_id',name='uq_workspace_product_detail'))
    op.create_index('ix_workspace_product_details_tenant_id','workspace_product_details',['tenant_id'])
    op.create_table('workspace_order_batches',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('idempotency_key',sa.String(36),nullable=False),sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('author',sa.String(200),nullable=False),sa.Column('result',sa.JSON(),nullable=False),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_workspace_order_batch'))
    op.create_index('ix_workspace_order_batches_tenant_id','workspace_order_batches',['tenant_id'])
    op.create_table('workspace_signal_rules',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('code',sa.String(20),nullable=False),sa.Column('mode',sa.String(20),nullable=False),sa.Column('config',sa.JSON(),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('last_run_at',sa.DateTime(timezone=True)),sa.Column('last_result',sa.JSON()),
        sa.UniqueConstraint('tenant_id','code',name='uq_workspace_signal_rule'))
    op.create_index('ix_workspace_signal_rules_tenant_id','workspace_signal_rules',['tenant_id'])


def downgrade():
    op.drop_index('ix_marketplace_offer_tenant_sku',table_name='marketplace_offers')
    op.drop_index('ix_marketplace_fact_identity_period',table_name='marketplace_facts')
    op.drop_index('ix_workspace_order_batches_tenant_id',table_name='workspace_order_batches')
    op.drop_table('workspace_order_batches')
    op.drop_index('ix_workspace_signal_rules_tenant_id',table_name='workspace_signal_rules')
    op.drop_table('workspace_signal_rules')
    op.drop_index('ix_workspace_product_details_tenant_id',table_name='workspace_product_details')
    op.drop_table('workspace_product_details')
