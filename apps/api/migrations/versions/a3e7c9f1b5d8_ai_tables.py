"""P8: tenant spreadsheets, views, proposals and cell history."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'a3e7c9f1b5d8'
down_revision = 'z2d6f8b0c4e5'
branch_labels = depends_on = None


def j(name, nullable=False):
    return sa.Column(name, sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=nullable)


def s(name, length=None, nullable=False):
    return sa.Column(name, sa.String(length), nullable=nullable)


def i(name):
    return sa.Column(name, sa.Integer(), nullable=False)


def dt(name, nullable=False):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def fk(name, target):
    return sa.Column(name, sa.String(), sa.ForeignKey(target + '.id'), nullable=False)


def create(name, *columns):
    op.create_table(name, sa.Column('id', sa.String(), primary_key=True), s('tenant_id'), dt('created_at'), dt('updated_at'), *columns)
    op.create_index('ix_' + name + '_tenant_id', name, ['tenant_id'])


def upgrade():
    create('ai_tables', s('name', 200), s('description', 4000), s('owner', 200), j('acl'), s('source_kind', 20), i('version'),
           j('binding', True), dt('deleted_at', True), sa.CheckConstraint("source_kind IN ('user','system')", name='ck_ai_tables_source'))
    create('ai_table_columns', fk('table_id', 'ai_tables'), s('key', 64), s('title', 200), s('type', 20), j('config'), i('position'), i('width'),
           sa.Column('hidden', sa.Boolean(), nullable=False), i('version'), dt('deleted_at', True), sa.UniqueConstraint('table_id', 'key', name='uq_ai_column_key'))
    op.create_index('ix_ai_columns_table', 'ai_table_columns', ['tenant_id', 'table_id', 'position'])
    create('ai_table_rows', fk('table_id', 'ai_tables'), j('cells'), i('position'), s('created_by', 200), s('updated_by', 200), i('version'), dt('deleted_at', True))
    op.create_index('ix_ai_rows_page', 'ai_table_rows', ['tenant_id', 'table_id', 'position', 'id'])
    op.create_index('ix_ai_rows_cells', 'ai_table_rows', ['cells'], postgresql_using='gin')
    create('ai_table_views', fk('table_id', 'ai_tables'), s('name', 200), s('kind', 20), j('filters'), j('sorts'), s('group_by', 64, True),
           j('hidden_columns'), j('column_widths'), i('version'), sa.CheckConstraint("kind IN ('grid','kanban','gallery')", name='ck_ai_view_kind'))
    op.create_index('ix_ai_views_table', 'ai_table_views', ['tenant_id', 'table_id'])
    create('ai_cell_runs', fk('table_id', 'ai_tables'), fk('row_id', 'ai_table_rows'), fk('column_id', 'ai_table_columns'), s('batch_id', 36),
           s('status', 20), j('output', True), s('error', 2000, True), s('job_id', 64, True), s('prompt_hash', 64), j('snapshot'),
           s('requested_by', 200), dt('finished_at', True),
           sa.CheckConstraint("status IN ('queued','running','done','failed','accepted','rejected')", name='ck_ai_cell_status'))
    op.create_index('ix_ai_runs_batch', 'ai_cell_runs', ['tenant_id', 'batch_id'])
    op.create_index('ix_ai_runs_table', 'ai_cell_runs', ['tenant_id', 'table_id', 'created_at'])
    create('ai_table_cell_history', fk('table_id', 'ai_tables'), fk('row_id', 'ai_table_rows'), s('column_key', 64), s('actor', 200),
           j('before'), j('after'), i('row_version'))
    op.create_index('ix_ai_history_row', 'ai_table_cell_history', ['tenant_id', 'table_id', 'row_id', 'created_at'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM ai_tables LIMIT 1')).first():
        raise RuntimeError('Export AI tables and their history before downgrade')
    for name in ('ai_table_cell_history', 'ai_cell_runs', 'ai_table_views', 'ai_table_rows', 'ai_table_columns', 'ai_tables'):
        op.drop_table(name)
