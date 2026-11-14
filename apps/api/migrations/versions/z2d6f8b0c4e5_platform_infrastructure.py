"""Platform preferences and persistent login attempts; no business data changes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'z2d6f8b0c4e5'
down_revision = 'y1c5e7a9b3d4'
branch_labels = depends_on = None


def upgrade():
    op.create_table('platform_user_prefs',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('subject', sa.String(200), primary_key=True),
        sa.Column('prefs', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
    op.create_table('platform_login_attempts',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('login_hash', sa.String(64), nullable=False),
        sa.Column('ip_hash', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    for key in ('login', 'ip'):
        op.create_index(f'ix_platform_login_attempt_{key}_time', 'platform_login_attempts', [key + '_hash', 'created_at'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM platform_user_prefs LIMIT 1')).first():
        raise RuntimeError('Platform preferences must be exported before downgrade')
    op.drop_table('platform_login_attempts')
    op.drop_table('platform_user_prefs')
