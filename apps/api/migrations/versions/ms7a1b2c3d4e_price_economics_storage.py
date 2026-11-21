"""Persist storage rates and the provenance of saved factual rates."""
from alembic import op
import sqlalchemy as sa

revision = 'ms7a1b2c3d4e'
down_revision = 'ms4a1b2c3d4e'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('price_economics_policies', sa.Column('storage_per_unit', sa.Numeric(18, 2)))
    op.add_column('price_economics_policies', sa.Column('fact_source', sa.JSON()))


def downgrade():
    op.drop_column('price_economics_policies', 'fact_source')
    op.drop_column('price_economics_policies', 'storage_per_unit')
