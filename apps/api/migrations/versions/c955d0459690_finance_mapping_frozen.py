revision='c955d0459690'
down_revision='c954cf348580'
branch_labels=None
depends_on=None

from alembic import op
"""Frozen v55 DDL proposal; no revision, application models or shared metadata.

install/remove accept Alembic Operations so an actual revision can use exactly
these statements. upgrade/downgrade are isolated connection test entry points.
"""
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

TABLES=('manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions')
EVIDENCE=(('manual_finance_mapping_configurations',65536),('manual_finance_mapping_decisions',2097152))
POLICY_SQLITE="CREATE TRIGGER manual_finance_mapping_policy_guard BEFORE UPDATE ON manual_finance_mapping_policies WHEN NEW.id IS NOT OLD.id OR NEW.tenant_id IS NOT OLD.tenant_id OR NEW.channel IS NOT OLD.channel OR NEW.account IS NOT OLD.account OR NEW.created_at IS NOT OLD.created_at OR NEW.version!=OLD.version+1 OR length(CAST(NEW.rules AS BLOB))>65536 BEGIN SELECT RAISE(ABORT,'Manual mapping policy CAS or scope changed'); END"
POLICY_PG="CREATE FUNCTION guard_manual_finance_mapping_policy() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Manual mapping policy history cannot be removed'; END IF; IF octet_length(NEW.rules::text)>65536 THEN RAISE EXCEPTION 'Manual mapping rules exceed bound'; END IF; IF TG_OP='UPDATE' AND (NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id OR NEW.channel IS DISTINCT FROM OLD.channel OR NEW.account IS DISTINCT FROM OLD.account OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.version!=OLD.version+1) THEN RAISE EXCEPTION 'Manual mapping policy CAS or scope changed'; END IF; RETURN NEW; END $$"


def install(op):
    dialect=op.get_bind().dialect.name
    if dialect not in ('sqlite','postgresql'):raise RuntimeError('Unsupported mapping database')
    op.create_table(TABLES[0],
        sa.Column('id',sa.String(100),primary_key=True),sa.Column('tenant_id',sa.String(100),nullable=False),
        sa.Column('channel',sa.String(10),nullable=False),sa.Column('account',sa.String(120),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('rules',sa.JSON(),nullable=False),
        sa.Column('source_note',sa.String(2000),nullable=False),sa.Column('config_hash',sa.String(64),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','channel','account',name='uq_manual_finance_mapping_scope'),
        sa.CheckConstraint("channel IN ('WB','Ozon','1C','manual') AND version BETWEEN 1 AND 1000000000",name='ck_manual_finance_mapping_scope'),
        sa.CheckConstraint('length(account) BETWEEN 1 AND 120 AND length(source_note) BETWEEN 3 AND 2000 AND length(config_hash)=64',name='ck_manual_finance_mapping_text'))
    op.create_index('ix_manual_finance_mapping_policy_page',TABLES[0],['tenant_id','created_at','id'])
    for table,bound in EVIDENCE:
        constraints=[sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_finance_mapping_'+('configuration' if table==TABLES[1] else 'decision')+'_key')]
        if table==TABLES[1]:constraints.append(sa.UniqueConstraint('tenant_id','policy_id','policy_version',name='uq_finance_mapping_configuration_version'))
        columns=[sa.Column('id',sa.String(100),primary_key=True),sa.Column('tenant_id',sa.String(100),nullable=False),
            sa.Column('policy_id',sa.String(100),nullable=False),sa.Column('policy_version',sa.Integer(),nullable=False),
            sa.Column('idempotency_key',sa.String(36),nullable=False),sa.Column('request_hash',sa.String(64),nullable=False),
            sa.Column('snapshot_hash',sa.String(64),nullable=False),sa.Column('snapshot',sa.JSON(),nullable=False),
            sa.Column('actor_hash',sa.String(64),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False)]
        if table==TABLES[2]:columns.extend([sa.Column('source_hash',sa.String(64),nullable=False),sa.Column('preview_hash',sa.String(64),nullable=False)])
        op.create_table(table,*columns,*constraints)
        op.create_index('ix_finance_mapping_'+('configuration' if table==TABLES[1] else 'decision')+'_page',table,['tenant_id','policy_id','created_at','id'])
        if dialect=='sqlite':
            for verb in ('UPDATE','DELETE'):op.execute(f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'Manual financial mapping evidence is append-only'); END")
            op.execute(f"CREATE TRIGGER {table}_size BEFORE INSERT ON {table} WHEN length(CAST(NEW.snapshot AS BLOB))>{bound} BEGIN SELECT RAISE(ABORT,'Manual financial mapping snapshot exceeds bound'); END")
        else:
            op.execute(f"CREATE FUNCTION guard_{table}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'Manual financial mapping evidence is append-only'; END IF; IF octet_length(NEW.snapshot::text)>{bound} THEN RAISE EXCEPTION 'Manual financial mapping snapshot exceeds bound'; END IF; RETURN NEW; END $$")
            op.execute(f'CREATE TRIGGER {table}_immutable BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_{table}()')
    if dialect=='sqlite':
        op.execute(POLICY_SQLITE)
        op.execute("CREATE TRIGGER manual_finance_mapping_policy_size BEFORE INSERT ON manual_finance_mapping_policies WHEN length(CAST(NEW.rules AS BLOB))>65536 BEGIN SELECT RAISE(ABORT,'Manual mapping rules exceed bound'); END")
        op.execute("CREATE TRIGGER manual_finance_mapping_policy_no_delete BEFORE DELETE ON manual_finance_mapping_policies BEGIN SELECT RAISE(ABORT,'Manual mapping policy history cannot be removed'); END")
    else:
        op.execute(POLICY_PG)
        op.execute('CREATE TRIGGER manual_finance_mapping_policy_guard BEFORE INSERT OR UPDATE OR DELETE ON manual_finance_mapping_policies FOR EACH ROW EXECUTE FUNCTION guard_manual_finance_mapping_policy()')


def remove(op):
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':op.execute('LOCK TABLE '+','.join(TABLES)+' IN ACCESS EXCLUSIVE MODE')
    elif connection.dialect.name=='sqlite':op.execute('UPDATE manual_finance_mapping_policies SET id=id WHERE 0=1')
    else:raise RuntimeError('Unsupported mapping database')
    if any(connection.scalar(sa.text('SELECT COUNT(*) FROM '+table)) for table in TABLES):raise RuntimeError('Saved manual mapping policies/facts prevent downgrade')
    for table in reversed(TABLES):op.drop_table(table)
    if connection.dialect.name=='postgresql':
        for function in ('guard_manual_finance_mapping_policy',*[f'guard_{table}' for table,_ in EVIDENCE]):op.execute('DROP FUNCTION '+function+'()')


def upgrade():install(op)
def downgrade():remove(op)
