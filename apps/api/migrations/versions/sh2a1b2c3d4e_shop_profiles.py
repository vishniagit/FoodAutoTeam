"""Store key purpose and export profile."""
import sqlalchemy as sa
from alembic import op

revision = 'sh2a1b2c3d4e'
down_revision = 'sh1a1b2c3d4e'
branch_labels = depends_on = None


def upgrade():
    op.add_column('api_clients', sa.Column('purpose', sa.String(8), nullable=True))
    op.add_column('api_clients', sa.Column('profile', sa.JSON(none_as_null=True), nullable=True))
    op.execute(sa.text("UPDATE api_clients SET purpose = CASE kind WHEN 'browser' THEN 'site' "
                       "WHEN 'feed' THEN 'shop' ELSE 'server' END"))


def downgrade():
    with op.batch_alter_table('api_clients') as batch:
        batch.drop_column('profile')
        batch.drop_column('purpose')
