"""Allow chart views without adding tables or changing any accounting source."""
from alembic import op

revision = 'd19c6a4e2b01'
down_revision = 'd6b2a8f4c0e1'
branch_labels = depends_on = None


def upgrade():
    with op.batch_alter_table('ai_table_views') as batch:
        batch.drop_constraint('ck_ai_view_kind', type_='check')
        batch.create_check_constraint('ck_ai_view_kind', "kind IN ('grid','kanban','gallery','chart')")


def downgrade():
    # Older clients can still open these views as grids. Keep their filters,
    # sorting, names, widths and underlying rows; only the presentation changes.
    op.execute("UPDATE ai_table_views SET kind='grid' WHERE kind='chart'")
    with op.batch_alter_table('ai_table_views') as batch:
        batch.drop_constraint('ck_ai_view_kind', type_='check')
        batch.create_check_constraint('ck_ai_view_kind', "kind IN ('grid','kanban','gallery')")
