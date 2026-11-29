"""Postponed decisions and tenant-scoped connection requests."""
import sqlalchemy as sa
from alembic import op

revision = 'ux4a1b2c3d4e'
down_revision = 'sh2a1b2c3d4e'
branch_labels = depends_on = None

OLD_STATUS = "status IN ('draft','confirmed','running','done','failed','verify_failed','cancelled','dry_run_ok')"
NEW_STATUS = OLD_STATUS[:-1] + ",'deferred','obsolete')"
DUE = sa.text("status = 'deferred'")


def upgrade():
    with op.batch_alter_table('mp_actions') as batch:
        batch.add_column(sa.Column('deferred_until', sa.Date()))
        batch.add_column(sa.Column('deferred_by', sa.String()))
        batch.add_column(sa.Column('returned_at', sa.DateTime(timezone=True)))
        batch.drop_constraint('ck_mp_actions_status', type_='check')
        batch.create_check_constraint('ck_mp_actions_status', NEW_STATUS)
    op.create_index('ix_mp_actions_deferred_due', 'mp_actions', ['deferred_until', 'id'],
                    sqlite_where=DUE, postgresql_where=DUE)
    op.add_column('marketplace_sync_streams', sa.Column('connection_task_id', sa.String()))
    op.add_column('marketplace_sync_streams', sa.Column('connection_requested_at', sa.DateTime(timezone=True)))
    op.create_table('platform_integration_owners',
                    sa.Column('tenant_id', sa.String(), primary_key=True),
                    sa.Column('employee_id', sa.String()),
                    sa.Column('version', sa.Integer(), nullable=False))


def downgrade():
    op.drop_table('platform_integration_owners')
    with op.batch_alter_table('marketplace_sync_streams') as batch:
        batch.drop_column('connection_requested_at')
        batch.drop_column('connection_task_id')
    op.drop_index('ix_mp_actions_deferred_due', table_name='mp_actions')
    op.execute(sa.text("UPDATE mp_actions SET status='draft' WHERE status='deferred'"))
    op.execute(sa.text("UPDATE mp_actions SET status='cancelled' WHERE status='obsolete'"))
    with op.batch_alter_table('mp_actions') as batch:
        batch.drop_constraint('ck_mp_actions_status', type_='check')
        batch.create_check_constraint('ck_mp_actions_status', OLD_STATUS)
        batch.drop_column('returned_at')
        batch.drop_column('deferred_by')
        batch.drop_column('deferred_until')
