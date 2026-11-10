"""Private linked financial sources, durable jobs and versioned article mappings."""
from alembic import op
import sqlalchemy as sa

revision = 'x0b4d6f8a2c3'
down_revision = 'w9a3c5e7f1b2'
branch_labels = depends_on = None


def common():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def col(name, kind, nullable=False):
    return sa.Column(name, kind, nullable=nullable)


def upgrade():
    op.add_column('cash_categories', sa.Column('direction', sa.String(10), nullable=False, server_default='out'))
    op.add_column('cash_categories', col('pnl_code', sa.String(60), True))
    op.add_column('cash_categories', sa.Column('version', sa.Integer(), nullable=False, server_default='1'))
    op.add_column('cash_categories', sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('cash_monthly_plans', sa.Column('version', sa.Integer(), nullable=False, server_default='1'))
    op.add_column('cash_monthly_plans', col('source_id', sa.String(), True))
    op.execute("UPDATE cash_categories SET direction = CASE WHEN kind IN ('marketplace_income','other_income') THEN 'in' WHEN kind IN ('financing','transfer') THEN 'both' ELSE 'out' END")
    op.execute("UPDATE cash_categories SET pnl_code = CASE WHEN code='ads' THEN 'advertising' WHEN code IN ('fulfillment','delivery','interest') THEN code WHEN kind IN ('opex','salary') THEN 'company_opex' WHEN kind='financial_expense' THEN 'interest' ELSE NULL END")
    tables = {
        'finance_linked_sources': [col('provider', sa.String(30)), col('document_id', sa.String(120)), col('url', sa.String(1000)), col('name', sa.String(200)),
            col('owner_subject', sa.String(200)), col('owner_roles', sa.JSON()), col('version', sa.Integer()), col('configuration', sa.JSON()), col('enabled', sa.Boolean()),
            *[col(name, sa.DateTime(timezone=True), True) for name in ('initial_accepted_at','next_run_at','last_checked_at','last_success_at','last_changed_at')],
            col('last_error_code', sa.String(40)), col('latest_run_id', sa.String(), True),
            sa.UniqueConstraint('tenant_id','provider','document_id',name='uq_finance_linked_document')],
        'finance_source_jobs': [col('source_id',sa.String()),col('source_version',sa.Integer()),col('slot_key',sa.String(100)),col('state',sa.String(20)),
            col('lease_token',sa.String(36),True),col('lease_until',sa.DateTime(timezone=True),True),col('attempts',sa.Integer()),
            col('next_attempt_at',sa.DateTime(timezone=True)),col('error_code',sa.String(40)),col('run_id',sa.String(),True),
            sa.UniqueConstraint('tenant_id','source_id','slot_key',name='uq_finance_source_job_slot')],
        'finance_source_runs': [col('source_id',sa.String()),col('job_id',sa.String()),col('source_version',sa.Integer()),
            *[col(name,sa.String(64)) for name in ('raw_hash','content_hash','preview_hash')],col('snapshot',sa.JSON()),col('summary',sa.JSON()),
            sa.UniqueConstraint('tenant_id','job_id',name='uq_finance_source_run_job')],
        'finance_source_applications': [col('source_id',sa.String()),col('run_id',sa.String()),col('source_version',sa.Integer()),
            col('preview_hash',sa.String(64)),col('request_key',sa.String(64)),col('selected_rows',sa.JSON()),col('result',sa.JSON()),
            sa.UniqueConstraint('tenant_id','request_key',name='uq_finance_source_application_key')],
        'finance_source_items': [col('source_id',sa.String()),col('identity_key',sa.String(64)),col('target_type',sa.String(20)),col('target_id',sa.String()),
            col('target_version',sa.Integer()),col('source_fingerprint',sa.String(64)),col('last_source',sa.JSON()),col('source_ref',sa.JSON()),col('removed',sa.Boolean()),
            sa.UniqueConstraint('tenant_id','source_id','identity_key',name='uq_finance_source_item_identity')],
    }
    for name, columns in tables.items():
        op.create_table(name,*common(),*columns)
        op.create_index('ix_'+name+'_tenant_id',name,['tenant_id'])
    op.create_index('ix_finance_source_jobs_due','finance_source_jobs',['state','next_attempt_at'])
    op.create_index('uq_finance_source_active_job','finance_source_jobs',['tenant_id','source_id'],unique=True,
                    sqlite_where=sa.text("state IN ('queued','running','retry')"),postgresql_where=sa.text("state IN ('queued','running','retry')"))
    op.create_index('ix_finance_source_runs_source','finance_source_runs',['tenant_id','source_id','created_at'])
    for name in ('finance_source_runs','finance_source_applications'):
        if op.get_bind().dialect.name == 'sqlite':
            for verb in ('UPDATE','DELETE'):
                op.execute(f"CREATE TRIGGER {name}_no_{verb.lower()} BEFORE {verb} ON {name} BEGIN SELECT RAISE(ABORT,'Linked financial source evidence is append-only'); END")
        else:
            op.execute("CREATE OR REPLACE FUNCTION reject_finance_source_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Linked financial source evidence is append-only'; END $$")
            op.execute(f'CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION reject_finance_source_mutation()')


def downgrade():
    connection=op.get_bind()
    for name in ('finance_source_items','finance_source_applications','finance_source_runs','finance_source_jobs','finance_linked_sources'):
        if connection.scalar(sa.text(f'SELECT count(*) FROM {name}')):
            raise RuntimeError('Linked financial source data must be preserved; downgrade refused')
    for name in ('finance_source_items','finance_source_applications','finance_source_runs','finance_source_jobs','finance_linked_sources'):
        op.drop_table(name)
    if connection.dialect.name == 'postgresql':op.execute('DROP FUNCTION IF EXISTS reject_finance_source_mutation()')
    with op.batch_alter_table('cash_monthly_plans') as batch:
        batch.drop_column('source_id');batch.drop_column('version')
    with op.batch_alter_table('cash_categories') as batch:
        for name in ('active','version','pnl_code','direction'):batch.drop_column(name)
