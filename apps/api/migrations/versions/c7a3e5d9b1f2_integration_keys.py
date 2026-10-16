"""Integration keys for outside systems such as 1C, kept as SHA-256 (additive)."""
from alembic import op
import sqlalchemy as sa
revision = 'c7a3e5d9b1f2'
down_revision = 'b4e2f9c1a7d3'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('integration_keys',sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('system',sa.String(40),nullable=False),sa.Column('key_hash',sa.String(64),nullable=False),sa.Column('prefix',sa.String(12),nullable=False),
        sa.Column('created_by',sa.String(200),nullable=False),sa.Column('revoked_at',sa.DateTime(timezone=True),nullable=True),
        sa.Column('last_used_at',sa.DateTime(timezone=True),nullable=True),sa.UniqueConstraint('key_hash'))
    op.create_index('ix_integration_keys_tenant_id','integration_keys',['tenant_id'])


def downgrade():
    op.drop_index('ix_integration_keys_tenant_id',table_name='integration_keys')
    op.drop_table('integration_keys')
