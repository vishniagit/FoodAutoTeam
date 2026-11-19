"""Supplier selection, idea samples and command receipts."""

import sqlalchemy as sa
from alembic import op

revision = 'pp3a1b2c3d4e'
down_revision = 'pp2a1b2c3d4e'
branch_labels = None
depends_on = None


def entity():
    return (
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )


def ref(name, table, nullable=False):
    return sa.Column(name, sa.String(), sa.ForeignKey(table + '.id'), nullable=nullable)


def upgrade():
    with op.batch_alter_table('supplier_samples') as batch:
        for name in ('supplier_id', 'sku_id'):
            batch.alter_column(name, existing_type=sa.String(), nullable=True)
    op.create_table(
        'supplier_selection_decisions', *entity(),
        sa.Column('scope_id', sa.String(), nullable=False),
        ref('plan_id', 'assortment_launch_plans', True),
        ref('idea_id', 'ideas'),
        sa.Column('idea_version', sa.Integer(), nullable=False),
        ref('candidate_id', 'discovery_candidates'),
        sa.Column('candidate_version', sa.Integer(), nullable=False),
        ref('offer_id', 'supplier_offer_versions'),
        sa.Column('offer_version', sa.Integer(), nullable=False),
        ref('sample_id', 'supplier_samples', True),
        ref('committee_decision_id', 'assortment_decisions', True),
        ref('supplier_id', 'suppliers'), ref('sku_id', 'skus', True),
        ref('binding_id', 'supplier_sku_conditions', True),
        ref('previous_id', 'supplier_selection_decisions', True),
        sa.Column('assignment', sa.String(10), nullable=False),
        sa.Column('actor', sa.String(), nullable=False),
        sa.Column('reason', sa.String(2000), nullable=False),
        sa.Column('is_current', sa.Boolean(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('basis', sa.JSON(), nullable=False),
    )
    op.create_index('uq_supplier_selection_current', 'supplier_selection_decisions',
                    ['tenant_id', 'scope_id', 'assignment'], unique=True,
                    sqlite_where=sa.text('is_current'), postgresql_where=sa.text('is_current'))
    op.create_table(
        'supplier_sample_sourcing', *entity(),
        ref('sample_id', 'supplier_samples'), ref('idea_id', 'ideas'),
        ref('plan_id', 'assortment_launch_plans', True), ref('candidate_id', 'discovery_candidates'),
        ref('offer_id', 'supplier_offer_versions'), sa.Column('offer_version', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(10), nullable=False),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('funded', sa.Boolean(), nullable=False),
        sa.Column('lot', sa.String(200)), sa.Column('quality_id', sa.String()),
        sa.Column('tasters', sa.JSON(), nullable=False), sa.Column('reviews', sa.JSON(), nullable=False),
        ref('order_id', 'purchase_orders', True),
        sa.UniqueConstraint('tenant_id', 'sample_id'), sa.UniqueConstraint('tenant_id', 'order_id'),
    )
    for field in ('offer', 'plan'):
        op.create_index('ix_sample_sourcing_' + field, 'supplier_sample_sourcing', ['tenant_id', field + '_id'])
    op.create_table(
        'supplier_selection_commands', *entity(),
        sa.Column('request_key', sa.String(80), nullable=False),
        sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('result', sa.JSON(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'request_key'),
    )
    for table in ('supplier_selection_decisions', 'supplier_sample_sourcing', 'supplier_selection_commands'):
        op.create_index(op.f(f'ix_{table}_tenant_id'), table, ['tenant_id'])


def downgrade():
    for table in ('supplier_sample_sourcing', 'supplier_selection_decisions'):
        if op.get_bind().execute(sa.text(f'SELECT 1 FROM {table} LIMIT 1')).scalar():
            raise RuntimeError('Откат PP3 удалит историю выбора и образцов')
    op.drop_table('supplier_selection_commands')
    op.drop_table('supplier_selection_decisions')
    op.drop_table('supplier_sample_sourcing')
    with op.batch_alter_table('supplier_samples') as batch:
        for name in ('supplier_id', 'sku_id'):
            batch.alter_column(name, existing_type=sa.String(), nullable=False)
