"""Team source evidence, dated product costs and calculation snapshots."""
from alembic import op
import sqlalchemy as sa

revision = 'd5b0a2f83c71'
down_revision = 'c4a9f1e72b60'
branch_labels = depends_on = None


def common():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table('calculation_imports', *common(),
        sa.Column('name', sa.String(200), nullable=False), sa.Column('source_ref', sa.String(1000), nullable=False),
        sa.Column('fingerprint', sa.String(64), nullable=False), sa.Column('metadata_snapshot', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.String(200), nullable=False), sa.UniqueConstraint('tenant_id', 'fingerprint'))
    op.create_table('calculation_source_rows', *common(),
        sa.Column('import_id', sa.String(), nullable=False), sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(30), nullable=False), sa.Column('sheet', sa.String(200), nullable=False),
        sa.Column('source_line', sa.Integer(), nullable=False), sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('issues', sa.JSON(), nullable=False), sa.Column('sku_id', sa.String(), nullable=True),
        sa.Column('status', sa.String(30), nullable=False), sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('resolution', sa.JSON(), nullable=False), sa.UniqueConstraint('tenant_id', 'import_id', 'position'))
    op.create_table('product_cost_versions', *common(),
        sa.Column('sku_id', sa.String(), nullable=False), sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('effective_on', sa.Date(), nullable=False), sa.Column('state', sa.String(20), nullable=False),
        sa.Column('unit', sa.String(100), nullable=False), sa.Column('currency', sa.String(3), nullable=False),
        sa.Column('unit_cost', sa.Numeric(18, 6), nullable=False), sa.Column('source_ref', sa.String(1000), nullable=False),
        sa.Column('source_row_id', sa.String(), nullable=True), sa.Column('lines', sa.JSON(), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=False), sa.Column('request_key', sa.String(64), nullable=False),
        sa.Column('request_hash', sa.String(64), nullable=False), sa.Column('created_by', sa.String(200), nullable=False),
        sa.UniqueConstraint('tenant_id', 'sku_id', 'version'), sa.UniqueConstraint('tenant_id', 'request_key'),
        sa.CheckConstraint('unit_cost > 0 AND version > 0', name='ck_product_cost_positive'))
    op.create_table('calculation_records', *common(),
        sa.Column('sku_id', sa.String(), nullable=True), sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('request_key', sa.String(64), nullable=False), sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('fingerprint', sa.String(64), nullable=False), sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.String(200), nullable=False), sa.UniqueConstraint('tenant_id', 'request_key'))
    for table in ('calculation_imports', 'calculation_source_rows', 'product_cost_versions', 'calculation_records'):
        op.create_index('ix_' + table + '_tenant_id', table, ['tenant_id'])
    op.create_index('ix_calculation_rows_scope', 'calculation_source_rows', ['tenant_id', 'kind', 'status', 'id'])
    op.create_index('ix_product_cost_date', 'product_cost_versions', ['tenant_id', 'sku_id', 'effective_on'])
    op.create_index('ix_calculation_records_sku', 'calculation_records', ['tenant_id', 'sku_id', 'created_at'])
    dialect = op.get_bind().dialect.name
    for table in ('calculation_imports', 'product_cost_versions', 'calculation_records'):
        if dialect == 'sqlite':
            for verb in ('UPDATE', 'DELETE'):
                op.execute(f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT, 'calculation evidence is append-only'); END")
        elif dialect == 'postgresql':
            op.execute("CREATE OR REPLACE FUNCTION reject_calculation_evidence_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'calculation evidence is append-only'; END $$")
            op.execute(f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_calculation_evidence_mutation()')


def downgrade():
    for table in ('calculation_records', 'product_cost_versions', 'calculation_source_rows', 'calculation_imports'):
        op.drop_table(table)
    if op.get_bind().dialect.name == 'postgresql': op.execute('DROP FUNCTION reject_calculation_evidence_mutation()')
