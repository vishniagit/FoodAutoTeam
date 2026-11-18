"""T21: AI table changes can be undone; AI cell runs over the daily share wait as deferred.

Also finishes cell runs left queued/running by a job that already ended (the
pre-gateway failure path did not mark them), so those rows can run again.
"""
from alembic import op
import sqlalchemy as sa

revision = 't21a1b2c3d4e'
down_revision = 'a16a1b2c3d4e'
branch_labels = depends_on = None

OLD = "status IN ('queued','running','done','failed','accepted','rejected')"
NEW = "status IN ('queued','deferred','running','done','failed','accepted','rejected')"


def upgrade():
    with op.batch_alter_table('ai_table_cell_history') as batch:
        batch.add_column(sa.Column('change_id', sa.String(36), nullable=True))
    op.create_index('ix_ai_history_change', 'ai_table_cell_history', ['tenant_id', 'table_id', 'change_id'])
    with op.batch_alter_table('ai_cell_runs') as batch:
        batch.drop_constraint('ck_ai_cell_status', type_='check')
        batch.create_check_constraint('ck_ai_cell_status', NEW)
    op.execute("""UPDATE ai_cell_runs SET status='failed', error='Задание ИИ завершилось без ответа; запустите строку снова'
                  WHERE status IN ('queued','running') AND (job_id IS NULL OR job_id IN
                  (SELECT id FROM ai_jobs WHERE status IN ('failed','done')))""")


def downgrade():
    op.execute("UPDATE ai_cell_runs SET status='failed', error='Отложенный запуск отменён откатом версии' WHERE status='deferred'")
    with op.batch_alter_table('ai_cell_runs') as batch:
        batch.drop_constraint('ck_ai_cell_status', type_='check')
        batch.create_check_constraint('ck_ai_cell_status', OLD)
    op.drop_index('ix_ai_history_change', table_name='ai_table_cell_history')
    with op.batch_alter_table('ai_table_cell_history') as batch:
        batch.drop_column('change_id')
