"""Offline-provisioned personal administrator with a one-use setup token."""
from alembic import op
import sqlalchemy as sa

revision = 'g3c9e1f462d8'
down_revision = 'f2b8d0e351c7'
branch_labels = depends_on = None


def upgrade():
    op.create_table('local_accounts',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('login', sa.String(80), nullable=False),
        sa.Column('password_hash', sa.String(300), nullable=True),
        sa.Column('setup_token_hash', sa.String(64), nullable=True),
        sa.Column('setup_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.UniqueConstraint('login'), sa.UniqueConstraint('setup_token_hash'),
        sa.CheckConstraint('version > 0', name='ck_local_account_version'))
    op.create_index('ix_local_accounts_tenant_id', 'local_accounts', ['tenant_id'])


def downgrade():
    op.drop_table('local_accounts')
