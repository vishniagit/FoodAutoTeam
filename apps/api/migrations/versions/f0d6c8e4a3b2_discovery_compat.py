"""Upgrade early deployed discovery schemas without discarding research rows.

Fresh installations already contain these fields. Existing schedules acquire no
new delegated authority: their owner must explicitly save the opt-in again.
"""
import hashlib
import json
from urllib.parse import urlsplit
from alembic import op
import sqlalchemy as sa

revision = 'f0d6c8e4a3b2'
down_revision = 'e9c5b7d3f2a1'
branch_labels = depends_on = None


def digest(value): return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def upgrade():
    connection = op.get_bind()
    def columns(name): return {column['name'] for column in sa.inspect(connection).get_columns(name)}
    if 'actor_roles' not in columns('discovery_searches'):
        op.add_column('discovery_searches', sa.Column('actor_roles', sa.JSON(), nullable=False, server_default='[]'))
        with op.batch_alter_table('discovery_searches') as batch: batch.alter_column('actor_roles', server_default=None)
    fields = columns('saved_discoveries')
    if 'creator_roles' not in fields:
        op.add_column('saved_discoveries', sa.Column('creator_roles', sa.JSON(), nullable=False, server_default='[]'))
        saved = sa.table('saved_discoveries', sa.column('weekly', sa.Boolean()), sa.column('next_run_at', sa.DateTime()))
        connection.execute(saved.update().values(weekly=False, next_run_at=None))
        with op.batch_alter_table('saved_discoveries') as batch: batch.alter_column('creator_roles', server_default=None)
    if 'last_error' not in fields:
        op.add_column('saved_discoveries', sa.Column('last_error', sa.String(300), nullable=False, server_default=''))
        with op.batch_alter_table('saved_discoveries') as batch: batch.alter_column('last_error', server_default=None)
    if 'identity_key' not in columns('discovery_candidates'):
        op.add_column('discovery_candidates', sa.Column('identity_key', sa.String(64), nullable=True))
        candidates = sa.table('discovery_candidates', *[sa.column(key, kind) for key, kind in (
            ('id', sa.String()), ('tenant_id', sa.String()), ('search_id', sa.String()), ('name', sa.String()), ('source_url', sa.String()), ('identity_key', sa.String(64)))])
        cursor = ''
        while True:
            rows = connection.execute(sa.select(candidates).where(candidates.c.id > cursor).order_by(candidates.c.id).limit(500)).mappings().all()
            if not rows: break
            for row in rows:
                try: host = (urlsplit(row['source_url']).hostname or '').removeprefix('www.')
                except ValueError: host = ''
                identity = digest({'host': host, 'name': ' '.join(row['name'].casefold().split())})
                duplicate = connection.execute(sa.select(candidates.c.id).where(candidates.c.tenant_id == row['tenant_id'],
                    candidates.c.search_id == row['search_id'], candidates.c.identity_key == identity)).first()
                if duplicate: identity = digest({'legacy_id': row['id'], 'identity': identity})
                connection.execute(candidates.update().where(candidates.c.id == row['id']).values(identity_key=identity))
            cursor = rows[-1]['id']
        old = next((constraint for constraint in sa.inspect(connection).get_unique_constraints('discovery_candidates')
            if constraint['column_names'] == ['tenant_id', 'search_id', 'source_url']), None)
        convention = {'uq': 'uq_%(table_name)s_%(column_0_name)s_%(column_1_name)s_%(column_2_name)s'}
        with op.batch_alter_table('discovery_candidates', naming_convention=convention) as batch:
            if old: batch.drop_constraint(old['name'] or 'uq_discovery_candidates_tenant_id_search_id_source_url', type_='unique')
            batch.alter_column('identity_key', existing_type=sa.String(64), nullable=False)
            batch.create_unique_constraint('uq_discovery_candidate_identity', ['tenant_id', 'search_id', 'identity_key'])


def downgrade():
    # Fresh and repaired installations share the same final metadata. Reverting
    # this repair would again allow schedules without bounded actor authority.
    pass
