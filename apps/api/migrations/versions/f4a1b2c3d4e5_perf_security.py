"""F4 shared bounded cache, price evidence and concurrent watermark indexes."""
from contextlib import nullcontext
from alembic import op
import sqlalchemy as sa

revision = 'f4a1b2c3d4e5'
down_revision = 'f3c4d5e6a7b8'
branch_labels = depends_on = None

PREDICATE = "action NOT LIKE 'platform.snapshot%' AND action NOT LIKE 'auth.%' AND action NOT LIKE 'platform.prefs.%'"
INDEXES = (
    ('ix_audit_business_version', 'audit', ['tenant_id', sa.text('created_at DESC'), sa.text('id DESC')], PREDICATE),
    ('ix_marketplace_jobs_tenant_updated', 'marketplace_sync_jobs', ['tenant_id', sa.text('updated_at DESC')], None),
    ('ix_marketplace_facts_tenant_updated', 'marketplace_facts', ['tenant_id', sa.text('updated_at DESC')], None),
    ('ix_fact_sku_day_tenant_updated', 'fact_sku_day', ['tenant_id', sa.text('updated_at DESC')], None),
)


def upgrade():
    op.create_table('platform_data_versions',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('domain', sa.String(20), primary_key=True),
        sa.Column('version', sa.BigInteger(), nullable=False))
    op.create_table('platform_read_cache',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('key', sa.String(64), primary_key=True),
        sa.Column('watermark', sa.String(64), nullable=False),
        sa.Column('payload', sa.LargeBinary(), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('computed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_platform_read_cache_expiry', 'platform_read_cache', ['expires_at'])
    for name in ('seller_units', 'seller_amount', 'buyer_amount'):
        op.add_column('fact_sku_day', sa.Column(name, sa.Numeric(24, 6), nullable=True))
    postgres = op.get_bind().dialect.name == 'postgresql'
    with op.get_context().autocommit_block() if postgres else nullcontext():
        for name, table, columns, predicate in INDEXES:
            kwargs = {'postgresql_concurrently': True} if postgres else {}
            if predicate:
                kwargs.update(postgresql_where=sa.text(predicate), sqlite_where=sa.text(predicate))
            op.create_index(name, table, columns, **kwargs)


def downgrade():
    postgres = op.get_bind().dialect.name == 'postgresql'
    with op.get_context().autocommit_block() if postgres else nullcontext():
        for name, table, _, _ in reversed(INDEXES):
            op.drop_index(name, table_name=table, **({'postgresql_concurrently': True} if postgres else {}))
    for name in ('buyer_amount', 'seller_amount', 'seller_units'):
        op.drop_column('fact_sku_day', name)
    op.drop_table('platform_read_cache')
    op.drop_table('platform_data_versions')
