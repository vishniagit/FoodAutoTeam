"""Persist the tenant-wide AI switch and the routes to restore."""
from alembic import op
import sqlalchemy as sa

revision = 'aig1a1b2c3d4'
down_revision = 'au1a1b2c3d4e'
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        'ai_global_settings',
        sa.Column('tenant_id', sa.String(), primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('saved_task_codes', sa.JSON(), nullable=False),
        sa.Column('saved_route_ids', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('updated_by', sa.String()),
        sa.Column('updated_at', sa.DateTime(timezone=True)),
    )


def downgrade():
    # Older releases have no global switch. Restore the routes before removing its snapshot.
    settings = sa.table('ai_global_settings', sa.column('tenant_id'), sa.column('enabled'),
                        sa.column('saved_route_ids', sa.JSON()))
    routes = sa.table('ai_routes', sa.column('id'), sa.column('tenant_id'),
                      sa.column('enabled'), sa.column('version'))
    db = op.get_bind()
    for tenant, route_ids in db.execute(sa.select(settings.c.tenant_id, settings.c.saved_route_ids)
                                        .where(settings.c.enabled.is_(False))).all():
        if route_ids:
            db.execute(routes.update().where(routes.c.tenant_id == tenant, routes.c.id.in_(route_ids),
                                             routes.c.enabled.is_(False))
                       .values(enabled=True, version=routes.c.version + 1))
    op.drop_table('ai_global_settings')
