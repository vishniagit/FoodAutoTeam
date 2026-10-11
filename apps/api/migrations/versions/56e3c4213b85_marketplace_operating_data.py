"""marketplace_operating_data"""
from alembic import op
import sqlalchemy as sa

revision = '56e3c4213b85'
down_revision = 'c961369bfcf1'
branch_labels = None
depends_on = None

def upgrade():
    # Additive tables; all existing domain objects and history remain in place.
    op.create_table('marketplace_accounts',
    sa.Column('provider', sa.String(length=10), nullable=False),
    sa.Column('account_key', sa.String(length=120), nullable=False),
    sa.Column('label', sa.String(length=200), nullable=False),
    sa.Column('secret_ref', sa.String(length=100), nullable=False),
    sa.Column('next_request_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'provider', 'account_key', name='uq_marketplace_account')
    )
    with op.batch_alter_table('marketplace_accounts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_marketplace_accounts_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('marketplace_expense_imports',
    sa.Column('source_key', sa.String(length=120), nullable=False),
    sa.Column('source_note', sa.String(length=2000), nullable=False),
    sa.Column('since', sa.Date(), nullable=False),
    sa.Column('until', sa.Date(), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('payload_hash', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('confirmed_by', sa.String(), nullable=True),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'source_key', name='uq_marketplace_expense_source')
    )
    with op.batch_alter_table('marketplace_expense_imports', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_marketplace_expense_imports_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('marketplace_facts',
    sa.Column('account_id', sa.String(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('source_id', sa.String(length=250), nullable=False),
    sa.Column('external_sku', sa.String(length=120), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('category', sa.String(length=60), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=2), nullable=True),
    sa.Column('quantity', sa.Integer(), nullable=True),
    sa.Column('warehouse', sa.String(length=200), nullable=True),
    sa.Column('raw', sa.JSON(), nullable=False),
    sa.Column('payload_hash', sa.String(length=64), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.String(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'account_id', 'kind', 'source_id', name='uq_marketplace_fact')
    )
    with op.batch_alter_table('marketplace_facts', schema=None) as batch_op:
        batch_op.create_index('ix_marketplace_fact_period', ['tenant_id', 'kind', 'day', 'account_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_marketplace_facts_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('marketplace_offers',
    sa.Column('account_id', sa.String(), nullable=False),
    sa.Column('external_sku', sa.String(length=120), nullable=False),
    sa.Column('article', sa.String(length=200), nullable=False),
    sa.Column('name', sa.String(length=500), nullable=False),
    sa.Column('barcodes', sa.JSON(), nullable=False),
    sa.Column('sku_id', sa.String(), nullable=True),
    sa.Column('unit_factor', sa.Integer(), nullable=True),
    sa.Column('packaging', sa.String(length=20), nullable=True),
    sa.Column('confirmed_by', sa.String(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'account_id', 'external_sku', name='uq_marketplace_offer')
    )
    with op.batch_alter_table('marketplace_offers', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_marketplace_offers_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('marketplace_sync_jobs',
    sa.Column('account_id', sa.String(), nullable=False),
    sa.Column('stream_id', sa.String(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('since', sa.Date(), nullable=False),
    sa.Column('until', sa.Date(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('checkpoint', sa.JSON(), nullable=False),
    sa.Column('pages', sa.Integer(), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('lease_token', sa.String(length=36), nullable=True),
    sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('next_attempt_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('result', sa.JSON(), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('marketplace_sync_jobs', schema=None) as batch_op:
        batch_op.create_index('ix_marketplace_jobs_due', ['status', 'next_attempt_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_marketplace_sync_jobs_tenant_id'), ['tenant_id'], unique=False)
        batch_op.create_index('uq_marketplace_active_job', ['tenant_id', 'stream_id'], unique=True, sqlite_where=sa.text("status IN ('queued','running','retry')"), postgresql_where=sa.text("status IN ('queued','running','retry')"))

    op.create_table('marketplace_sync_pages',
    sa.Column('job_id', sa.String(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('request_cursor', sa.JSON(), nullable=False),
    sa.Column('next_cursor', sa.JSON(), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.Column('payload_hash', sa.String(length=64), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'job_id', 'number', name='uq_marketplace_page')
    )
    with op.batch_alter_table('marketplace_sync_pages', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_marketplace_sync_pages_tenant_id'), ['tenant_id'], unique=False)

    op.create_table('marketplace_sync_streams',
    sa.Column('account_id', sa.String(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('interval_minutes', sa.Integer(), nullable=False),
    sa.Column('next_run_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_success_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('next_request_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'account_id', 'kind', name='uq_marketplace_stream')
    )
    with op.batch_alter_table('marketplace_sync_streams', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_marketplace_sync_streams_tenant_id'), ['tenant_id'], unique=False)

    # ### end Alembic commands ###

def downgrade():
    connection = op.get_bind()
    tables = ('marketplace_accounts','marketplace_sync_streams','marketplace_sync_jobs','marketplace_sync_pages','marketplace_offers','marketplace_facts','marketplace_expense_imports')
    if connection.dialect.name == 'postgresql':
        connection.execute(sa.text('LOCK TABLE '+','.join(tables)+' IN ACCESS EXCLUSIVE MODE'))
    else:
        connection.execute(sa.text('UPDATE marketplace_accounts SET id=id WHERE 0=1'))
    if any(connection.scalar(sa.text('SELECT COUNT(*) FROM '+table)) for table in tables):
        raise RuntimeError('Cannot drop saved marketplace data; restore a verified backup')
    # Additive tables; all existing domain objects and history remain in place.
    with op.batch_alter_table('marketplace_sync_streams', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_marketplace_sync_streams_tenant_id'))

    op.drop_table('marketplace_sync_streams')
    with op.batch_alter_table('marketplace_sync_pages', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_marketplace_sync_pages_tenant_id'))

    op.drop_table('marketplace_sync_pages')
    with op.batch_alter_table('marketplace_sync_jobs', schema=None) as batch_op:
        batch_op.drop_index('uq_marketplace_active_job', sqlite_where=sa.text("status IN ('queued','running','retry')"), postgresql_where=sa.text("status IN ('queued','running','retry')"))
        batch_op.drop_index(batch_op.f('ix_marketplace_sync_jobs_tenant_id'))
        batch_op.drop_index('ix_marketplace_jobs_due')

    op.drop_table('marketplace_sync_jobs')
    with op.batch_alter_table('marketplace_offers', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_marketplace_offers_tenant_id'))

    op.drop_table('marketplace_offers')
    with op.batch_alter_table('marketplace_facts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_marketplace_facts_tenant_id'))
        batch_op.drop_index('ix_marketplace_fact_period')

    op.drop_table('marketplace_facts')
    with op.batch_alter_table('marketplace_expense_imports', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_marketplace_expense_imports_tenant_id'))

    op.drop_table('marketplace_expense_imports')
    with op.batch_alter_table('marketplace_accounts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_marketplace_accounts_tenant_id'))

    op.drop_table('marketplace_accounts')
    # ### end Alembic commands ###
