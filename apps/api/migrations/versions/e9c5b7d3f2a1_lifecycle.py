"""Internal lifecycle checks and B2B product evidence, additive frozen schema."""
from alembic import op
import sqlalchemy as sa

revision = 'e9c5b7d3f2a1'
down_revision = 'd8b4a6c2e1f0'
branch_labels = depends_on = None


def col(name, kind, nullable=False): return sa.Column(name, kind, nullable=nullable)


def schema():
    return {
        'lifecycle_policies': [col('rules', sa.JSON()), col('creator', sa.String(200)), col('actor_roles', sa.JSON()), col('version', sa.Integer()), col('cursors', sa.JSON()),
            col('next_run_at', sa.DateTime(timezone=True), True), col('last_run_at', sa.DateTime(timezone=True), True), col('last_result', sa.JSON())],
        'lifecycle_cases': [col('rule', sa.String(30)), col('object_id', sa.String(100)), col('active', sa.Boolean()), col('task_id', sa.String(), True), col('occurrence', sa.Integer())],
        'b2b_product_tracks': [col('deal_id', sa.String()), col('sku_id', sa.String()), col('dossier_id', sa.String(), True), col('stage', sa.String(30)),
            col('due_on', sa.Date()), col('next_step', sa.String(500)), col('version', sa.Integer())],
        'b2b_product_evidence': [col('track_id', sa.String()), col('request_key', sa.String(100)), col('request_hash', sa.String(64)), col('action', sa.String(30)),
            col('source_ref', sa.String(500)), col('note', sa.String(2000)), col('actor', sa.String(200)), col('snapshot', sa.JSON())],
    }


def upgrade():
    uniques = {'lifecycle_policies': ('tenant_id',), 'lifecycle_cases': ('tenant_id', 'rule', 'object_id'),
        'b2b_product_tracks': ('tenant_id', 'deal_id', 'sku_id'), 'b2b_product_evidence': ('tenant_id', 'request_key')}
    for name, fields in schema().items():
        op.create_table(name, sa.Column('id', sa.String(), primary_key=True), col('tenant_id', sa.String()),
            col('created_at', sa.DateTime(timezone=True)), col('updated_at', sa.DateTime(timezone=True)), *fields, sa.UniqueConstraint(*uniques[name]))
        op.create_index('ix_' + name + '_tenant_id', name, ['tenant_id'])
    op.create_index('ix_b2b_due', 'b2b_product_tracks', ['tenant_id', 'due_on', 'id'])
    op.create_index('ix_b2b_evidence_page', 'b2b_product_evidence', ['tenant_id', 'track_id', 'created_at', 'id'])
    connection = op.get_bind()
    if connection.dialect.name == 'sqlite':
        for verb in ('UPDATE', 'DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER b2b_evidence_no_{verb.lower()} BEFORE {verb} ON b2b_product_evidence BEGIN SELECT RAISE(ABORT,'B2B evidence is append-only'); END"))
    elif connection.dialect.name == 'postgresql':
        connection.execute(sa.text("CREATE FUNCTION b2b_evidence_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'B2B evidence is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER b2b_evidence_frozen BEFORE UPDATE OR DELETE ON b2b_product_evidence FOR EACH ROW EXECUTE FUNCTION b2b_evidence_guard()'))


def downgrade():
    connection = op.get_bind()
    if any(connection.execute(sa.select(sa.func.count()).select_from(sa.table(name))).scalar() for name in schema()):
        raise RuntimeError('Экспортируйте решения B2B и настройки автоматизации перед удалением таблиц')
    for name in reversed(schema()): op.drop_table(name)
    if connection.dialect.name == 'postgresql': connection.execute(sa.text('DROP FUNCTION b2b_evidence_guard()'))
