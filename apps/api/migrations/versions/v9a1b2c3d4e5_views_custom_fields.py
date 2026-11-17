"""Saved views and custom fields (release 9)."""
from alembic import op
import sqlalchemy as sa

revision = 'v9a1b2c3d4e5'
down_revision = 's7a1b2c3d4e5'
branch_labels = depends_on = None


def base():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table('saved_views', *base(),
        sa.Column('registry', sa.String(40), nullable=False), sa.Column('name', sa.String(80), nullable=False),
        sa.Column('owner_id', sa.String(200), nullable=False), sa.Column('shared', sa.Boolean(), nullable=False),
        sa.Column('state', sa.JSON(), nullable=False), sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False))
    op.create_index('ix_saved_views_tenant_id', 'saved_views', ['tenant_id'])
    op.create_index('ix_saved_views_registry', 'saved_views', ['tenant_id', 'registry', 'position'])
    op.create_table('custom_fields', *base(),
        sa.Column('entity', sa.String(20), nullable=False), sa.Column('key', sa.String(40), nullable=False),
        sa.Column('label', sa.String(80), nullable=False), sa.Column('type', sa.String(12), nullable=False),
        sa.Column('options', sa.JSON(), nullable=False), sa.Column('required', sa.Boolean(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False), sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False), sa.Column('created_by', sa.String(200), nullable=False),
        sa.UniqueConstraint('tenant_id', 'entity', 'key', name='uq_custom_field_key'))
    op.create_index('ix_custom_fields_tenant_id', 'custom_fields', ['tenant_id'])
    op.create_table('custom_field_values', *base(),
        sa.Column('entity', sa.String(20), nullable=False), sa.Column('field_id', sa.String(), nullable=False),
        sa.Column('object_id', sa.String(), nullable=False), sa.Column('value', sa.JSON(), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False), sa.Column('updated_by', sa.String(200), nullable=False),
        sa.UniqueConstraint('tenant_id', 'field_id', 'object_id', name='uq_custom_field_value'))
    op.create_index('ix_custom_field_values_tenant_id', 'custom_field_values', ['tenant_id'])
    op.create_index('ix_custom_field_values_object', 'custom_field_values', ['tenant_id', 'entity', 'object_id'])


def downgrade():
    conn = op.get_bind()
    for table in ('saved_views', 'custom_fields', 'custom_field_values'):
        if conn.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')):
            raise RuntimeError('Export saved views and custom fields before downgrade')
    op.drop_table('custom_field_values')
    op.drop_table('custom_fields')
    op.drop_table('saved_views')
