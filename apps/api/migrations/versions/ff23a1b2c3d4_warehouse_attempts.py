"""FF23: retain bounded diagnostics for incoming fulfillment stock."""
from alembic import op
import sqlalchemy as sa

revision = 'ff23a1b2c3d4'
down_revision = 't21a1b2c3d4e'
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        'onec_stock_attempts',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=True),
        sa.Column('status', sa.Integer(), nullable=False),
        sa.Column('code', sa.String(40), nullable=False),
        sa.Column('reason', sa.String(300), nullable=False),
        sa.Column('size_bytes', sa.BigInteger(), nullable=True),
        sa.Column('row_count', sa.Integer(), nullable=True),
        sa.Column('as_of', sa.Date(), nullable=True),
        sa.Column('key_prefix', sa.String(12), nullable=True),
    )
    op.create_index('ix_onec_attempts_scope_time', 'onec_stock_attempts', ['tenant_id', 'created_at', 'id'])


def downgrade():
    op.drop_index('ix_onec_attempts_scope_time', table_name='onec_stock_attempts')
    op.drop_table('onec_stock_attempts')
