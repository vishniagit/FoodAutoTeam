"""Public media copies; original immutable design assets stay private."""
from alembic import op
import sqlalchemy as sa

revision = 'e7c3a9b5d1f0'
down_revision = 'd6b2a8f4c0e1'
branch_labels = depends_on = None


def upgrade():
    op.create_table('published_media',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('asset_id', sa.String(), nullable=False),
        sa.Column('token', sa.String(64), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('content_type', sa.String(40), nullable=False),
        sa.Column('bytes', sa.Integer(), nullable=False),
        sa.Column('width', sa.Integer(), nullable=False),
        sa.Column('height', sa.Integer(), nullable=False),
        sa.Column('data', sa.LargeBinary(), nullable=False),
        sa.Column('published_by', sa.String(200), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_by', sa.String(200), nullable=True),
        sa.UniqueConstraint('tenant_id', 'sha256', name='uq_published_media_content'),
        sa.UniqueConstraint('token', name='uq_published_media_token'),
        sa.CheckConstraint("content_type IN ('image/png', 'image/jpeg')", name='ck_published_media_type'),
        sa.CheckConstraint('bytes > 0 AND bytes <= 10000000 AND width >= 32 AND height >= 32', name='ck_published_media_size'))
    op.create_index('ix_published_media_asset', 'published_media', ['tenant_id', 'asset_id'])


def downgrade():
    connection = op.get_bind()
    if connection.dialect.name == 'postgresql':
        connection.execute(sa.text('LOCK TABLE published_media IN ACCESS EXCLUSIVE MODE'))
    if connection.scalar(sa.text('SELECT COUNT(*) FROM published_media')):
        raise RuntimeError('Published media and revocations must be preserved; export a verified backup first')
    op.drop_table('published_media')
