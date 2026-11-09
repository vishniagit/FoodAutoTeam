"""Financial verification evidence and explicit 1C receipt freshness."""
from alembic import op
import sqlalchemy as sa

revision = 'w9a3c5e7f1b2'
down_revision = 'v8f2b4d7a9e6'
branch_labels = depends_on = None


def common():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.add_column('marketplace_facts', sa.Column('normalizer_version', sa.String(80), nullable=False, server_default=''))
    tables = {
        'pnl_validation_runs': [sa.Column('month', sa.Date(), nullable=False), sa.Column('fingerprint', sa.String(64), nullable=False),
            sa.Column('algorithm', sa.String(80), nullable=False), sa.Column('state', sa.String(30), nullable=False),
            sa.Column('checks', sa.JSON(), nullable=False), sa.Column('event_id', sa.String(), nullable=False),
            sa.UniqueConstraint('tenant_id', 'month', 'fingerprint', name='uq_pnl_validation_basis')],
        'marketplace_normalization_runs': [sa.Column('preview_hash', sa.String(64), nullable=False), sa.Column('normalizer', sa.String(80), nullable=False),
            sa.Column('actor', sa.String(200), nullable=False), sa.Column('changes', sa.JSON(), nullable=False), sa.Column('summary', sa.JSON(), nullable=False),
            sa.UniqueConstraint('tenant_id', 'preview_hash', name='uq_marketplace_normalization_preview')],
        'onec_stock_settings': [sa.Column('warning_hours', sa.Integer(), nullable=False), sa.Column('task_hours', sa.Integer(), nullable=False),
            sa.Column('version', sa.Integer(), nullable=False), sa.Column('last_received_at', sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint('tenant_id', name='uq_onec_stock_settings_tenant')],
    }
    for name, columns in tables.items():
        op.create_table(name, *common(), *columns)
        op.create_index('ix_' + name + '_tenant_id', name, ['tenant_id'])
    for name in ('pnl_validation_runs', 'marketplace_normalization_runs'):
        if op.get_bind().dialect.name == 'sqlite':
            for verb in ('UPDATE', 'DELETE'):
                op.execute(f"CREATE TRIGGER {name}_no_{verb.lower()} BEFORE {verb} ON {name} BEGIN SELECT RAISE(ABORT,'Financial verification evidence is append-only'); END")
        else:
            op.execute("CREATE OR REPLACE FUNCTION reject_finance_verification_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Financial verification evidence is append-only'; END $$")
            op.execute(f'CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION reject_finance_verification_mutation()')


def downgrade():
    connection = op.get_bind()
    for name in ('pnl_validation_runs', 'marketplace_normalization_runs', 'onec_stock_settings'):
        if connection.scalar(sa.text(f'SELECT count(*) FROM {name}')):
            raise RuntimeError('Populated financial verification evidence must be preserved; downgrade refused')
    for name in ('onec_stock_settings', 'marketplace_normalization_runs', 'pnl_validation_runs'):
        op.drop_table(name)
    if connection.dialect.name == 'postgresql':
        op.execute('DROP FUNCTION IF EXISTS reject_finance_verification_mutation()')
    with op.batch_alter_table('marketplace_facts') as batch:
        batch.drop_column('normalizer_version')
