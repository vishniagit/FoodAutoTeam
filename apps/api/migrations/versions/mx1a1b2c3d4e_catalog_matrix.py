"""Reserve replaced SKU codes and persist matrix previews and batch results."""
from alembic import op
import sqlalchemy as sa

revision = 'mx1a1b2c3d4e'
down_revision = 'ms7a1b2c3d4e'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'sku_code_aliases',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('code', sa.String(64), primary_key=True),
        sa.Column('sku_id', sa.String(), sa.ForeignKey('skus.id', ondelete='CASCADE'), nullable=False),
        sa.Column('replaced_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('replaced_by', sa.String(), nullable=False),
        sa.Column('source', sa.String(64), nullable=False),
    )
    op.create_index('ix_sku_code_aliases_sku', 'sku_code_aliases', ['tenant_id', 'sku_id'])
    op.create_table(
        'catalog_matrix_previews',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('actor', sa.String(), primary_key=True),
        sa.Column('sha256', sa.String(64), primary_key=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('parsed', sa.JSON(), nullable=False),
    )
    op.create_index('ix_catalog_matrix_previews_expires_at', 'catalog_matrix_previews', ['expires_at'])
    op.create_table(
        'catalog_matrix_batches',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('actor', sa.String(), primary_key=True),
        sa.Column('idempotency_key', sa.String(100), primary_key=True),
        sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('result', sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table('catalog_matrix_batches')
    op.drop_table('catalog_matrix_previews')
    op.drop_table('sku_code_aliases')
