"""Payment and accrual ledger, private bank imports and explicit payroll grants."""
from alembic import op
import sqlalchemy as sa

revision = 'e1c7a9d240b6'
down_revision = 'd5b0a2f83c71'
branch_labels = depends_on = None


def entity():
    return [sa.Column('id', sa.String(), primary_key=True),
            sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def table(name, *columns, constraints=()):
    op.create_table(name, *entity(), *columns, *constraints)
    op.create_index('ix_' + name + '_tenant_id', name, ['tenant_id'])


def col(name, kind, **kw):
    return sa.Column(name, kind, nullable=False, **kw)


def upgrade():
    with op.batch_alter_table('opex_entries') as batch:
        batch.add_column(sa.Column('period', sa.Date(), nullable=True))
        for name, length, default in [('account', 100, 'manual'), ('direction', 10, 'out'),
                                      ('kind', 30, 'opex'), ('category_code', 60, ''), ('counterparty', 300, '')]:
            batch.add_column(col(name, sa.String(length), server_default=default))
        batch.add_column(sa.Column('vat', sa.Numeric(18, 2), nullable=True))
        for name in ('planned', 'review'):
            batch.add_column(col(name, sa.Boolean(), server_default=sa.false()))
        batch.add_column(sa.Column('source_key', sa.String(64), nullable=True))
        for name in ('source', 'links'):
            batch.add_column(col(name, sa.JSON(), server_default='{}'))
        batch.create_unique_constraint('uq_cash_source_key', ['tenant_id', 'source_key'])
    # Frozen aliases protect historical salaries and prevent known transfers or
    # production payments from retaining their old generic operating-expense kind.
    # Do not import the evolving runtime dictionary in an applied migration.
    aliases = {
        'зп': ('salary', 'salary', False), 'зп команда 2': ('salary', 'salary', False),
        'зарплата': ('salary', 'salary', False), 'реклама': ('opex', 'ads', False),
        'производство': ('cogs_payment', 'production', True), 'произодство': ('cogs_payment', 'production', True),
        'закуп продуктов': ('cogs_payment', 'production', True), 'перевод': ('transfer', 'transfer', True),
        'перевод между счетами': ('transfer', 'transfer', True), 'кредит': ('financing', 'financing', True),
        'займы': ('financing', 'financing', True), 'займ учредителей': ('financing', 'financing', True),
        'взнос учредителей': ('financing', 'financing', True),
    }
    entries=sa.table('opex_entries',sa.column('id',sa.String()),sa.column('category',sa.String()),
        sa.column('kind',sa.String()),sa.column('category_code',sa.String()),sa.column('review',sa.Boolean()))
    connection=op.get_bind()
    for identity,category in connection.execute(sa.select(entries.c.id,entries.c.category)):
        normalized=' '.join(str(category or '').casefold().replace('ё','е').split())
        if normalized in aliases:
            kind,code,review=aliases[normalized]
            connection.execute(entries.update().where(entries.c.id==identity).values(kind=kind,category_code=code,review=review))
    table('cash_accounts', col('code', sa.String(100)), col('name', sa.String(120)),
          col('opening_on', sa.Date()), col('opening_balance', sa.Numeric(18, 2)), col('version', sa.Integer()), col('opening_verified', sa.Boolean()),
          constraints=[sa.UniqueConstraint('tenant_id', 'code')])
    table('cash_categories', col('code', sa.String(60)), col('name', sa.String(120)), col('kind', sa.String(30)),
          constraints=[sa.UniqueConstraint('tenant_id', 'code')])
    table('cash_imports', col('fingerprint', sa.String(64)), col('name', sa.String(200)), col('snapshot', sa.JSON()),
          col('version', sa.Integer()), col('applied', sa.Boolean()), col('created_by', sa.String(200)),
          constraints=[sa.UniqueConstraint('tenant_id', 'fingerprint')])
    table('cash_rules', col('match_text', sa.String(300)), col('category_code', sa.String(60)), col('kind', sa.String(30)),
          col('version', sa.Integer()), constraints=[sa.UniqueConstraint('tenant_id', 'match_text')])
    table('cash_recurring', col('amount', sa.Numeric(18, 2)), col('account', sa.String(100)),
          col('category_code', sa.String(60)), col('kind', sa.String(30)), col('day_of_month', sa.Integer()),
          col('starts_on', sa.Date()), col('ends_on', sa.Date()), col('note', sa.String(500)), col('version', sa.Integer()))
    table('cash_payroll_grants', col('subject_hash', sa.String(64)), col('source_ref', sa.String(200)),
          constraints=[sa.UniqueConstraint('tenant_id', 'subject_hash')])
    table('cash_policies', col('ads_source', sa.String(20)), col('version', sa.Integer()),
          constraints=[sa.UniqueConstraint('tenant_id')])
    table('cash_monthly_plans', col('period', sa.Date()), col('amount', sa.Numeric(18, 2)), col('category_code', sa.String(60)),
          col('category', sa.String(120)), col('kind', sa.String(30)), col('source_key', sa.String(64)), col('source', sa.JSON()),
          col('issues', sa.JSON()), constraints=[sa.UniqueConstraint('tenant_id', 'source_key')])
    table('cash_entry_revisions', col('entry_id',sa.String()), col('entry_version',sa.Integer()),
          col('snapshot',sa.JSON()), col('actor_hash',sa.String(64)),
          constraints=[sa.UniqueConstraint('tenant_id','entry_id','entry_version',name='uq_cash_entry_revision'),
                       sa.CheckConstraint('entry_version > 0',name='ck_cash_entry_revision_version')])
    if op.get_bind().dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            op.execute(f"CREATE TRIGGER cash_entry_revisions_no_{verb.lower()} BEFORE {verb} ON cash_entry_revisions BEGIN SELECT RAISE(ABORT, 'cash entry revisions are append-only'); END")
    else:
        op.execute("CREATE FUNCTION reject_cash_revision_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'cash entry revisions are append-only'; END $$")
        op.execute('CREATE TRIGGER cash_entry_revisions_immutable BEFORE UPDATE OR DELETE ON cash_entry_revisions FOR EACH ROW EXECUTE FUNCTION reject_cash_revision_mutation()')


def downgrade():
    op.drop_index('ix_cash_entry_revisions_tenant_id',table_name='cash_entry_revisions')
    op.drop_table('cash_entry_revisions')
    if op.get_bind().dialect.name=='postgresql':op.execute('DROP FUNCTION reject_cash_revision_mutation()')
    for name in ('cash_monthly_plans', 'cash_policies', 'cash_payroll_grants', 'cash_recurring', 'cash_rules', 'cash_imports', 'cash_categories', 'cash_accounts'):
        op.drop_index('ix_' + name + '_tenant_id', table_name=name)
        op.drop_table(name)
    with op.batch_alter_table('opex_entries') as batch:
        batch.drop_constraint('uq_cash_source_key', type_='unique')
        for name in ('links', 'source', 'source_key', 'review', 'planned', 'vat', 'counterparty', 'category_code', 'kind', 'direction', 'account', 'period'):
            batch.drop_column(name)
