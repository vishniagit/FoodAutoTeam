"""Durable private platform projections; no marketplace or accounting writes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'd6b2a8f4c0e1'
down_revision = 'c5a1b3d7f9e2'
branch_labels = depends_on = None


def upgrade():
    j = sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')
    op.create_table('platform_read_snapshots',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('kind', sa.String(40), primary_key=True),
        sa.Column('key', sa.String(64), primary_key=True),
        sa.Column('subject', sa.String(200), nullable=False),
        sa.Column('access_key', sa.String(64), nullable=False),
        sa.Column('params', j, nullable=False),
        sa.Column('payload', j, nullable=True),
        sa.Column('watermark', sa.String(64), nullable=True),
        sa.Column('computed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('requested_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('lease_token', sa.String(36), nullable=True),
        sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_platform_snapshot_subject_time', 'platform_read_snapshots', ['tenant_id', 'subject', 'computed_at'])


def downgrade():
    # Projections are reproducible; the accounting sources remain untouched.
    op.drop_table('platform_read_snapshots')
