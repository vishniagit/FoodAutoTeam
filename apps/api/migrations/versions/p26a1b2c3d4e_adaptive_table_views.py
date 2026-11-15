"""P26: keep adaptive grid preferences in the existing versioned view."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'p26a1b2c3d4e'
down_revision = 'f1a2b3c4d5e6'
branch_labels = depends_on = None


def upgrade():
    op.add_column('ai_table_views', sa.Column('layout', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'),
                                            nullable=False, server_default='{}'))


def downgrade():
    with op.batch_alter_table('ai_table_views') as batch:
        batch.drop_column('layout')
