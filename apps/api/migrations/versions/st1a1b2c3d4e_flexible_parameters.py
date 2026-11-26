"""Scope company parameters and preserve product defaults and lifecycle labels."""
from alembic import op
import sqlalchemy as sa

revision = 'st1a1b2c3d4e'
down_revision = 'mx1a1b2c3d4e'
branch_labels = None
depends_on = None

SCOPES = "scope IN ('', 'wb', 'ozon', 'ym')"


def upgrade():
    with op.batch_alter_table('platform_calc_settings', naming_convention={'pk': '%(table_name)s_pkey'}) as batch:
        batch.add_column(sa.Column('scope', sa.String(4), nullable=False, server_default=''))
        batch.drop_constraint('platform_calc_settings_pkey', type_='primary')
        batch.create_primary_key('platform_calc_settings_pkey', ['tenant_id', 'key', 'scope'])
        batch.create_check_constraint('ck_platform_calc_settings_scope', SCOPES)
    op.add_column('skus', sa.Column('policy_defaults', sa.JSON(), nullable=True))
    op.add_column('skus', sa.Column('status_reason_label', sa.String(120), nullable=True))
    op.add_column('sku_status_events', sa.Column('reason_label', sa.String(120), nullable=True))


def downgrade():
    op.execute("DELETE FROM platform_calc_settings WHERE scope <> ''")
    with op.batch_alter_table('platform_calc_settings', naming_convention={'pk': '%(table_name)s_pkey'}) as batch:
        batch.drop_constraint('ck_platform_calc_settings_scope', type_='check')
        batch.drop_constraint('platform_calc_settings_pkey', type_='primary')
        batch.create_primary_key('platform_calc_settings_pkey', ['tenant_id', 'key'])
        batch.drop_column('scope')
    op.drop_column('sku_status_events', 'reason_label')
    op.drop_column('skus', 'status_reason_label')
    op.drop_column('skus', 'policy_defaults')
