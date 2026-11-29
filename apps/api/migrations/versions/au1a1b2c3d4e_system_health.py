"""Persist operational checks and notification episode state."""
from alembic import op
import sqlalchemy as sa

revision = 'au1a1b2c3d4e'
down_revision = 'ux4a1b2c3d4e'
branch_labels = depends_on = None


def upgrade():
    op.create_table('platform_system_health',
                    sa.Column('tenant_id', sa.String(), primary_key=True),
                    sa.Column('code', sa.String(24), primary_key=True),
                    sa.Column('status', sa.String(12), nullable=False),
                    sa.Column('detail', sa.String(500), nullable=False),
                    sa.Column('since', sa.DateTime(timezone=True), nullable=False),
                    sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
                    sa.Column('alerted_at', sa.DateTime(timezone=True)))


def downgrade():
    op.drop_table('platform_system_health')
