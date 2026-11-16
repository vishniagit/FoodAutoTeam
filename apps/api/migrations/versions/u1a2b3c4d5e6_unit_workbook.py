"""U1: internal article dictionary and dated fulfillment norms."""
from alembic import op
import sqlalchemy as sa

revision = 'u1a2b3c4d5e6'
down_revision = 'f5a6b7c8d9e0'
branch_labels = None
depends_on = None


def common():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table('unit_article_links', *common(),
        sa.Column('internal_key', sa.String(500), nullable=False), sa.Column('name', sa.String(500), nullable=False),
        sa.Column('onec_code', sa.String(100)), sa.Column('sku_id', sa.String()), sa.Column('factor', sa.Numeric(18, 6), nullable=False),
        sa.Column('status', sa.String(30), nullable=False), sa.Column('confidence', sa.String(20), nullable=False),
        sa.Column('evidence', sa.JSON(), nullable=False), sa.Column('version', sa.Integer(), nullable=False), sa.Column('decided_by', sa.String(200)),
        sa.UniqueConstraint('tenant_id', 'internal_key', name='uq_unit_article_key'))
    op.create_index('ix_unit_article_links_tenant_id', 'unit_article_links', ['tenant_id'])
    op.create_table('ff_norms', *common(), sa.Column('sku_id', sa.String(), nullable=False), sa.Column('month', sa.Date(), nullable=False),
        sa.Column('normative', sa.Numeric(18, 6)), sa.Column('actual', sa.Numeric(18, 6)), sa.Column('source_id', sa.String(), nullable=False),
        sa.Column('run_id', sa.String(), nullable=False), sa.Column('identity_key', sa.String(64), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False), sa.Column('basis', sa.JSON(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'source_id', 'identity_key', 'revision', name='uq_ff_norm_revision'))
    op.create_index('ix_ff_norms_tenant_id', 'ff_norms', ['tenant_id'])


def downgrade():
    for table in ('ff_norms', 'unit_article_links'):
        if op.get_bind().execute(sa.text(f'SELECT count(*) FROM {table}')).scalar():
            raise RuntimeError('Unit workbook evidence must be preserved before downgrade')
    op.drop_table('ff_norms')
    op.drop_table('unit_article_links')
