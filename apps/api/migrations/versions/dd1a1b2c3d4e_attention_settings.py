"""Organization attention thresholds.

Revision ID: dd1a1b2c3d4e
Revises: pp3a1b2c3d4e
"""
from alembic import op
import sqlalchemy as sa

revision = 'dd1a1b2c3d4e'
down_revision = 'pp3a1b2c3d4e'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'platform_attention_settings',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('rules', sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table('platform_attention_settings')
