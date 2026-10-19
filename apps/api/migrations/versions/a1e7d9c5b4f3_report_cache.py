"""Bring the separate marketplace report cache into the application database."""
from alembic import op
import sqlalchemy as sa

revision = 'a1e7d9c5b4f3'
down_revision = 'f0d6c8e4a3b2'
branch_labels = depends_on = None


def upgrade():
    for name, keys, values in (
        ('marketplace_reports', ('tenant', 'account', 'provider', 'since', 'until'), ('payload',)),
        ('marketplace_report_limits', ('tenant', 'account', 'provider'), ('next_retry_at',)),
        ('marketplace_product_names', ('tenant', 'account', 'provider', 'sku'), ('name', 'article')),
    ):
        op.create_table(name, *(sa.Column(key, sa.Text(), primary_key=True) for key in keys),
                        *(sa.Column(value, sa.Text(), nullable=False) for value in values))


def downgrade():
    for name in ('marketplace_product_names', 'marketplace_report_limits', 'marketplace_reports'):
        op.drop_table(name)
