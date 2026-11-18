"""Tenant role editor (E13)."""
from alembic import op
import sqlalchemy as sa

revision = 'e13a1b2c3d4e'
down_revision = 't10a1b2c3d4e'
branch_labels = depends_on = None


def upgrade():
    op.create_table('role_policies',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('code', sa.String(80), primary_key=True),
        sa.Column('label', sa.String(120), nullable=False),
        sa.Column('base_role', sa.String(40), nullable=False),
        sa.Column('grants', sa.JSON(), nullable=False),
        sa.Column('denies', sa.JSON(), nullable=False),
        sa.Column('archived', sa.Boolean(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('updated_by', sa.String(200), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('version > 0', name='ck_role_policy_version'))


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text('SELECT COUNT(*) FROM role_policies')):
        raise RuntimeError('Export role policies before downgrade')
    op.drop_table('role_policies')
