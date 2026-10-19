"""Research workspace and versioned contract development (frozen additive schema)."""
from alembic import op
import sqlalchemy as sa

revision = 'd8b4a6c2e1f0'
down_revision = 'c7a3e5d9b1f2'
branch_labels = None
depends_on = None


def column(name, kind, nullable=False): return sa.Column(name, kind, nullable=nullable)


def schemas():
    return {
        'discovery_policies': [column('enabled', sa.Boolean()), column('monthly_runs', sa.Integer()), column('monthly_budget', sa.Numeric(18, 4)), column('run_reserve', sa.Numeric(18, 4)), column('version', sa.Integer())],
        'discovery_searches': [column('creator', sa.String(200)), column('actor_roles', sa.JSON()), column('request_key', sa.String(100)), column('request_hash', sa.String(64)), column('brief', sa.JSON()),
            column('status', sa.String(20)), column('progress', sa.String(300)), column('sources', sa.JSON()), column('error_code', sa.String(60)), column('lease', sa.String(36), True),
            column('started_at', sa.DateTime(timezone=True), True), column('completed_at', sa.DateTime(timezone=True), True), column('reserved_cost', sa.Numeric(18, 4)), column('estimated_cost', sa.Numeric(18, 4), True), column('version', sa.Integer())],
        'discovery_candidates': [column('search_id', sa.String(36)), column('identity_key', sa.String(64)), column('name', sa.String(200)), column('source_url', sa.String(2000)), column('summary', sa.String(2000)), column('facts', sa.JSON()),
            column('unknowns', sa.JSON()), column('notes', sa.String(4000)), column('status', sa.String(20)), column('supplier_id', sa.String(36), True), column('version', sa.Integer())],
        'saved_discoveries': [column('creator', sa.String(200)), column('creator_roles', sa.JSON()), column('title', sa.String(200)), column('brief', sa.JSON()), column('request_key', sa.String(100)), column('weekly', sa.Boolean()),
            column('next_run_at', sa.DateTime(timezone=True), True), column('last_search_id', sa.String(36), True), column('last_error', sa.String(300)), column('version', sa.Integer())],
        'manufacturer_profiles': [column('supplier_id', sa.String(36)), column('legal_key', sa.String(160), True), column('details', sa.JSON()), column('history', sa.JSON()), column('version', sa.Integer())],
        'development_dossiers': [column('title', sa.String(200)), column('creator', sa.String(200)), column('owner', sa.String(200)), column('request_key', sa.String(100)), column('candidate_id', sa.String(36), True),
            column('supplier_id', sa.String(36), True), column('sku_id', sa.String(36), True), column('order_id', sa.String(36), True), column('stage', sa.String(30)), column('specification', sa.String(8000)),
            column('revision', sa.Integer()), column('decisions', sa.JSON()), column('economics', sa.JSON()), column('due_on', sa.String(10), True), column('budget', sa.Numeric(18, 2), True),
            column('history', sa.JSON()), column('launched_on', sa.String(10), True), column('version', sa.Integer())]}


UNIQUES = {'discovery_policies': [('tenant_id',)], 'discovery_searches': [('tenant_id', 'request_key')],
    'discovery_candidates': [('tenant_id', 'search_id', 'identity_key')], 'saved_discoveries': [('tenant_id', 'request_key')],
    'manufacturer_profiles': [('tenant_id', 'supplier_id'), ('tenant_id', 'legal_key')], 'development_dossiers': [('tenant_id', 'request_key')]}


def upgrade():
    for name, fields in schemas().items():
        op.create_table(name, sa.Column('id', sa.String(), primary_key=True), column('tenant_id', sa.String()),
            column('created_at', sa.DateTime(timezone=True)), column('updated_at', sa.DateTime(timezone=True)),
            *fields, *(sa.UniqueConstraint(*keys) for keys in UNIQUES[name]))
        op.create_index('ix_' + name + '_tenant_id', name, ['tenant_id'])
    op.create_index('ix_discovery_queue', 'discovery_searches', ['status', 'created_at'])
    op.create_index('ix_discovery_candidates_search_id', 'discovery_candidates', ['search_id'])


def downgrade():
    connection = op.get_bind()
    names = list(schemas())
    if any(connection.execute(sa.select(sa.func.count()).select_from(sa.table(name))).scalar() for name in names):
        raise RuntimeError('Экспортируйте исследования и досье перед удалением заполненных таблиц')
    for name in reversed(names): op.drop_table(name)
