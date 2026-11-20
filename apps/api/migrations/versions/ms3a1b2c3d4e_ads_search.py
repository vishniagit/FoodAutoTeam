"""WB ad cluster and search-query facts.

Revision ID: ms3a1b2c3d4e
Revises: dd1a1b2c3d4e
"""
from alembic import op
import sqlalchemy as sa

revision = 'ms3a1b2c3d4e'
down_revision = 'dd1a1b2c3d4e'
branch_labels = None
depends_on = None


def entity_columns():
    return [
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('account_id', sa.String(), nullable=False),
        sa.Column('external_sku', sa.String(120), nullable=False),
        sa.Column('phrase_key', sa.String(64), nullable=False),
        sa.Column('phrase', sa.Text(), nullable=False),
        sa.Column('metrics', sa.JSON(), nullable=False),
        sa.Column('job_id', sa.String(), nullable=False),
    ]


def upgrade():
    op.create_table(
        'marketplace_ad_clusters', *entity_columns(),
        sa.Column('campaign_id', sa.String(120), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('spend', sa.Numeric(18, 2)),
        sa.UniqueConstraint('tenant_id', 'account_id', 'campaign_id', 'external_sku', 'day', 'phrase_key',
                            name='uq_marketplace_ad_cluster'),
    )
    op.create_index('ix_marketplace_ad_clusters_tenant_id', 'marketplace_ad_clusters', ['tenant_id'])
    op.create_index('ix_marketplace_ad_clusters_window', 'marketplace_ad_clusters', ['tenant_id', 'account_id', 'day'])
    op.create_table(
        'marketplace_search_queries', *entity_columns(),
        sa.Column('grain', sa.String(6), nullable=False),
        sa.Column('since', sa.Date(), nullable=False),
        sa.Column('until', sa.Date(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'account_id', 'external_sku', 'grain', 'since', 'until', 'phrase_key',
                            name='uq_marketplace_search_query'),
    )
    op.create_index('ix_marketplace_search_queries_tenant_id', 'marketplace_search_queries', ['tenant_id'])
    op.create_index('ix_marketplace_search_queries_window', 'marketplace_search_queries',
                    ['tenant_id', 'account_id', 'grain', 'until', 'external_sku'])


def downgrade():
    op.drop_table('marketplace_search_queries')
    op.drop_table('marketplace_ad_clusters')
