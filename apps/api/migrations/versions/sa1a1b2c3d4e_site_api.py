"""Website API keys, publication, and product tags."""
import sqlalchemy as sa
from alembic import op

revision = 'sa1a1b2c3d4e'
down_revision = 'st1a1b2c3d4e'
branch_labels = depends_on = None


def entity(*, tenant_pk=False):
    return (sa.Column('id', sa.String(), primary_key=True),
            sa.Column('tenant_id', sa.String(), nullable=False, primary_key=tenant_pk),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))


def upgrade():
    op.create_table('api_clients', *entity(),
        sa.Column('key_prefix', sa.String(length=12), nullable=False),
        sa.Column('key_hash', sa.String(length=64), nullable=False, unique=True),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('scopes', sa.JSON(), nullable=False),
        sa.Column('origins', sa.JSON(), nullable=False),
        sa.Column('rate_per_minute', sa.Integer(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True)),
        sa.Column('revoked_at', sa.DateTime(timezone=True)),
        sa.Column('revoked_by', sa.String()),
        sa.Column('created_by', sa.String(), nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True)),
        sa.Column('version', sa.Integer(), nullable=False))
    op.create_index('ix_api_clients_key_prefix', 'api_clients', ['key_prefix'])
    op.create_index('ix_api_clients_tenant_id', 'api_clients', ['tenant_id'])
    op.create_table('api_client_usage',
        sa.Column('client_id', sa.String(), sa.ForeignKey('api_clients.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('day', sa.Date(), primary_key=True),
        sa.Column('requests', sa.Integer(), nullable=False),
        sa.Column('errors', sa.Integer(), nullable=False),
        sa.Column('rejected', sa.Integer(), nullable=False))
    op.create_table('site_categories', *entity(tenant_pk=True),
        sa.Column('slug', sa.String(length=160), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('sort', sa.Integer(), nullable=False),
        sa.Column('hidden', sa.Boolean(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'slug'))
    op.create_index('ix_site_categories_tenant_id', 'site_categories', ['tenant_id'])
    op.create_table('site_products',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('sku_id', sa.String(), primary_key=True),
        sa.Column('published', sa.Boolean(), nullable=False),
        sa.Column('slug', sa.String(length=160)),
        sa.Column('title', sa.String(length=300)),
        sa.Column('subtitle', sa.String(length=300)),
        sa.Column('description', sa.String(length=12000)),
        sa.Column('photos', sa.JSON(), nullable=False),
        sa.Column('main_cards', sa.JSON(), nullable=False),
        sa.Column('sort', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('updated_by', sa.String(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('tenant_id', 'slug'))
    op.create_table('site_product_categories',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('sku_id', sa.String(), primary_key=True),
        sa.Column('category_id', sa.String(), primary_key=True))
    op.create_table('site_hidden_reviews',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('review_id', sa.String(), primary_key=True),
        sa.Column('hidden', sa.Boolean(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False))
    op.create_table('site_profiles',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('brand', sa.String(length=120), nullable=False),
        sa.Column('links', sa.JSON(), nullable=False),
        sa.Column('facts', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
    op.create_table('product_tags', *entity(),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('slug', sa.String(length=160), nullable=False),
        sa.Column('color', sa.String(length=20), nullable=False),
        sa.Column('on_site', sa.Boolean(), nullable=False),
        sa.Column('hidden', sa.Boolean(), nullable=False),
        sa.Column('sort', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'slug'))
    op.create_index('ix_product_tags_tenant_id', 'product_tags', ['tenant_id'])
    op.create_table('product_tag_assignments',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('sku_id', sa.String(), primary_key=True),
        sa.Column('tag_id', sa.String(), primary_key=True))


def downgrade():
    op.drop_table('product_tag_assignments')
    op.drop_table('product_tags')
    op.drop_table('site_profiles')
    op.drop_table('site_hidden_reviews')
    op.drop_table('site_product_categories')
    op.drop_table('site_products')
    op.drop_table('site_categories')
    op.drop_table('api_client_usage')
    op.drop_table('api_clients')
