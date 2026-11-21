"""Audited organization-wide calculation overrides."""
from alembic import op
import sqlalchemy as sa

revision = 'ms6a1b2c3d4e'
down_revision = 'ms4a1b2c3d4e'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'platform_calc_settings',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('key', sa.String(80), primary_key=True),
        sa.Column('value', sa.JSON(), nullable=False),
        sa.Column('version', sa.BigInteger(), nullable=False),
        sa.Column('changed_by', sa.String(), nullable=False),
        sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.execute("DELETE FROM platform_data_versions WHERE domain = 'calc_settings'")
    op.drop_table('platform_calc_settings')
