"""Personal team roles and persistent signal observations."""
from alembic import op
import sqlalchemy as sa

revision = 'h4dae20573e9'
down_revision = 'g3c9e1f462d8'
branch_labels = depends_on = None


def upgrade():
    op.add_column('local_accounts', sa.Column('roles', sa.JSON(), nullable=False, server_default='["viewer"]'))
    # Every account provisioned before this migration was explicitly an admin.
    accounts = sa.table('local_accounts', sa.column('roles', sa.JSON()))
    op.get_bind().execute(accounts.update().values(roles=['admin']))
    op.add_column('workspace_signal_rules', sa.Column('observations', sa.JSON(), nullable=False, server_default='{}'))
    op.add_column('marketplace_sync_streams', sa.Column('error_since', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    accounts=sa.table('local_accounts',sa.column('roles',sa.JSON()))
    rules=sa.table('workspace_signal_rules',sa.column('observations',sa.JSON()))
    if any(roles != ['admin'] for roles in op.get_bind().scalars(sa.select(accounts.c.roles))):
        raise RuntimeError('Cannot downgrade personal team roles: non-legacy accounts exist')
    if any(memory for memory in op.get_bind().scalars(sa.select(rules.c.observations))):
        raise RuntimeError('Cannot downgrade signal observations: saved checks exist')
    with op.batch_alter_table('marketplace_sync_streams') as batch: batch.drop_column('error_since')
    with op.batch_alter_table('workspace_signal_rules') as batch: batch.drop_column('observations')
    with op.batch_alter_table('local_accounts') as batch: batch.drop_column('roles')
