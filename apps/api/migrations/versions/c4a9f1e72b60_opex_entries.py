"""General operating expense journal."""
from alembic import op
import sqlalchemy as sa

revision = 'c4a9f1e72b60'
down_revision = 'b2f8e0d6c5a4'
branch_labels = depends_on = None


def upgrade():
    op.create_table('opex_entries',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('category', sa.String(60), nullable=False),
        sa.Column('note', sa.String(500), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.String(200), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('amount > 0', name='ck_opex_amount_positive'),
        sa.CheckConstraint('version > 0', name='ck_opex_version_positive'))
    op.create_index('ix_opex_entries_tenant_id', 'opex_entries', ['tenant_id'])
    op.create_index('ix_opex_active_period', 'opex_entries', ['tenant_id', 'day', 'id'],
                    sqlite_where=sa.text('deleted_at IS NULL'), postgresql_where=sa.text('deleted_at IS NULL'))


def downgrade():
    op.drop_index('ix_opex_active_period', table_name='opex_entries')
    op.drop_index('ix_opex_entries_tenant_id', table_name='opex_entries')
    op.drop_table('opex_entries')
