"""merge fix wave heads (F1b, F3, F4)"""
from alembic import op
import sqlalchemy as sa

revision = 'f5a6b7c8d9e0'
down_revision = ('f1b1526a1121', 'f3d5e7a9b1c2', 'f4a1b2c3d4e5')
branch_labels = None
depends_on = None

def upgrade():
    pass

def downgrade():
    pass
