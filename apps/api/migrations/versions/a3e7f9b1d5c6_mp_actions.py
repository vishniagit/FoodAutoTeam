"""Confirmed marketplace actions and category cache (no live activation)."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = 'a3e7f9b1d5c6'
down_revision = 'z2d6f8b0c4e5'
branch_labels = depends_on = None
J = sa.JSON().with_variant(JSONB(), 'postgresql')


def entity():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table('mp_actions', *entity(),
        sa.Column('provider', sa.String(10), nullable=False), sa.Column('kind', sa.String(40), nullable=False),
        sa.Column('subject', sa.String(300), nullable=False),
        *[sa.Column(key, J, nullable=False) for key in ('payload', 'preview', 'request', 'response')],
        sa.Column('status', sa.String(30), nullable=False), sa.Column('error', sa.String(2000)),
        sa.Column('batch_id', sa.String(36)), sa.Column('created_by', sa.String(200), nullable=False),
        sa.Column('confirmed_by', sa.String(200)), sa.Column('confirmed_at', sa.DateTime(timezone=True)),
        sa.Column('finished_at', sa.DateTime(timezone=True)), sa.Column('version', sa.Integer(), nullable=False),
        sa.CheckConstraint("provider IN ('wb','ozon','ym')", name='ck_mp_actions_provider'),
        sa.CheckConstraint("status IN ('draft','confirmed','running','done','failed','verify_failed','cancelled','dry_run_ok')", name='ck_mp_actions_status'))
    for name, columns in (
        ('queue', ['tenant_id', 'status', 'created_at', 'id']), ('subject', ['tenant_id', 'subject']), ('batch', ['tenant_id', 'batch_id'])):
        op.create_index('ix_mp_actions_' + name, 'mp_actions', columns)
    op.create_index('uq_mp_actions_running_provider', 'mp_actions', ['provider'], unique=True,
                    postgresql_where=sa.text("status = 'running'"), sqlite_where=sa.text("status = 'running'"))
    op.create_table('mp_action_lanes', sa.Column('provider', sa.String(10), primary_key=True),
                    sa.Column('next_at', sa.DateTime(timezone=True)), sa.Column('catalog_at', sa.DateTime(timezone=True)),
                    sa.Column('catalog_cursor', J, nullable=False))
    op.create_table('mp_categories', *entity(), sa.Column('provider', sa.String(10), nullable=False),
        sa.Column('external_id', sa.String(100), nullable=False), sa.Column('parent_id', sa.String(100)),
        sa.Column('name', sa.String(500), nullable=False), sa.Column('data', J, nullable=False),
        sa.Column('attributes_loaded', sa.Boolean(), nullable=False), sa.UniqueConstraint('tenant_id', 'provider', 'external_id'))
    op.create_table('mp_attributes', *entity(), sa.Column('provider', sa.String(10), nullable=False),
        sa.Column('category_id', sa.String(100), nullable=False), sa.Column('external_id', sa.String(100), nullable=False),
        sa.Column('name', sa.String(500), nullable=False), sa.Column('required', sa.Boolean(), nullable=False),
        sa.Column('data', J, nullable=False), sa.Column('values_loaded', sa.Boolean(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'provider', 'category_id', 'external_id'))
    op.create_table('mp_attribute_values', *entity(), sa.Column('provider', sa.String(10), nullable=False),
        sa.Column('category_id', sa.String(100), nullable=False), sa.Column('attribute_id', sa.String(100), nullable=False),
        sa.Column('external_id', sa.String(100), nullable=False), sa.Column('value', sa.String(2000), nullable=False),
        sa.UniqueConstraint('tenant_id', 'provider', 'category_id', 'attribute_id', 'external_id'))
    for table in ('mp_actions', 'mp_categories', 'mp_attributes', 'mp_attribute_values'):
        op.create_index('ix_' + table + '_tenant_id', table, ['tenant_id'])


def downgrade():
    for table in ('mp_actions', 'mp_categories', 'mp_attributes', 'mp_attribute_values'):
        if op.get_bind().execute(sa.text('SELECT 1 FROM ' + table + ' LIMIT 1')).first():
            raise RuntimeError('Export marketplace actions and catalog before downgrade')
    for table in ('mp_attribute_values', 'mp_attributes', 'mp_categories', 'mp_action_lanes', 'mp_actions'):
        op.drop_table(table)
