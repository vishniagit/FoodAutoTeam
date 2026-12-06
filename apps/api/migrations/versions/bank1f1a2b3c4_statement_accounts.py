"""Extend the cash account directory with bank details and statement freshness."""
from alembic import op
import sqlalchemy as sa

revision = 'bank1f1a2b3c4'
down_revision = 'ext1f1a2b3c4'
branch_labels = depends_on = None


def upgrade():
    with op.batch_alter_table('cash_accounts') as batch:
        batch.add_column(sa.Column('bank_name', sa.String(120)))
        batch.add_column(sa.Column('bank_number', sa.String(20)))
        batch.add_column(sa.Column('bank_bic', sa.String(9)))
        batch.add_column(sa.Column('currency', sa.String(3), nullable=False, server_default='RUB'))
        batch.add_column(sa.Column('is_primary', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column('statement_through', sa.Date()))
        batch.create_unique_constraint('uq_cash_account_bank_number', ['tenant_id', 'bank_number'])


def downgrade():
    with op.batch_alter_table('cash_accounts') as batch:
        batch.drop_constraint('uq_cash_account_bank_number', type_='unique')
        for column in ('statement_through', 'is_primary', 'currency', 'bank_bic', 'bank_number', 'bank_name'):
            batch.drop_column(column)
