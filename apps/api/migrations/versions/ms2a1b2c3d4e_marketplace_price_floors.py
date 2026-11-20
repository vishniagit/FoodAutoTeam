"""Minimum price per SKU and marketplace.

Revision ID: ms2a1b2c3d4e
Revises: dd1a1b2c3d4e
"""
from alembic import op
import sqlalchemy as sa

revision = 'ms2a1b2c3d4e'
down_revision = 'dd1a1b2c3d4e'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'marketplace_price_floors',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('sku_id', sa.String(), sa.ForeignKey('skus.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('provider', sa.String(10), primary_key=True),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.CheckConstraint('amount > 0', name='ck_marketplace_price_floor_positive'),
    )


def downgrade():
    op.drop_table('marketplace_price_floors')
