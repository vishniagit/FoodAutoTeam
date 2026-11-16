"""X7: pause existing recurring templates and retain their counterparty."""
from alembic import op
import sqlalchemy as sa

revision = 'x7a1b2c3d4e5'
down_revision = 'f5a6b7c8d9e0'
branch_labels = depends_on = None


def upgrade():
    op.add_column('cash_recurring', sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('cash_recurring', sa.Column('counterparty', sa.String(300), nullable=False, server_default=''))


def downgrade():
    with op.batch_alter_table('cash_recurring') as batch:
        batch.drop_column('counterparty')
        batch.drop_column('active')
