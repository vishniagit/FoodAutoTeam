"""dashboards_v3.settings: dashboard-level period rule (R3B)"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "r3b1d2a4c6e8"
down_revision = "f5a6b7c8d9e0"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("dashboards_v3", sa.Column("settings", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=True))


def downgrade():
    with op.batch_alter_table("dashboards_v3") as batch:
        batch.drop_column("settings")
