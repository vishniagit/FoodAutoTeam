"""report_questions_v3: subjects of nl_report_query (AI8)"""
from alembic import op
import sqlalchemy as sa

revision = "r8a1b2c3d4e5"
down_revision = "r3b1d2a4c6e8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "report_questions_v3",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("owner", sa.String(200), nullable=False),
        sa.Column("text", sa.String(500), nullable=False),
        sa.Column("request_key", sa.String(64), nullable=False),
        sa.UniqueConstraint("tenant_id", "request_key", name="uq_report_question_key"),
    )
    op.create_index("ix_report_questions_v3_tenant_id", "report_questions_v3", ["tenant_id"])


def downgrade():
    op.drop_index("ix_report_questions_v3_tenant_id", table_name="report_questions_v3")
    op.drop_table("report_questions_v3")
