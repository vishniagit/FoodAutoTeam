"""P27: recipient role for stale 1C stock tasks."""
from alembic import op
import sqlalchemy as sa

revision = 'p27a1b2c3d4e'
down_revision = 'f2b3c4d5e6a7'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('onec_stock_settings', sa.Column('notification_role', sa.String(40), server_default='buyer', nullable=False))


def downgrade():
    with op.batch_alter_table('onec_stock_settings') as batch:
        batch.drop_column('notification_role')
