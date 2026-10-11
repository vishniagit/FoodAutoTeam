"""Frozen explicit v58 DDL proposal, outside versions, no application imports."""
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

TABLES=('personal_delivery_policies','personal_deliveries','personal_delivery_events')
SQLITE_EVENT_GUARD="CREATE TRIGGER personal_delivery_events_size BEFORE INSERT ON personal_delivery_events WHEN length(CAST(NEW.snapshot AS BLOB))>16384 OR json_type(NEW.snapshot,'$.financial') NOT IN ('true','false') OR json_extract(NEW.snapshot,'$.financial') IS NOT NEW.financial BEGIN SELECT RAISE(ABORT,'Personal delivery evidence exceeds bound or classification differs'); END"
PG_EVENT_FUNCTION="CREATE FUNCTION guard_personal_delivery_event() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'Personal delivery history is append-only'; END IF; IF octet_length(NEW.snapshot::text)>16384 OR json_typeof(NEW.snapshot->'financial') IS DISTINCT FROM 'boolean' OR (NEW.snapshot->>'financial') IS DISTINCT FROM NEW.financial::text THEN RAISE EXCEPTION 'Personal delivery evidence exceeds bound or classification differs'; END IF; RETURN NEW; END $$"

def common():
    return [sa.Column('id',sa.String(100),primary_key=True),sa.Column('tenant_id',sa.String(100),nullable=False),sa.Column('employee_id',sa.String(100),nullable=False)]
def dates():return [sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False)]
def install(op):
    dialect=op.get_bind().dialect.name
    if dialect not in ('sqlite','postgresql'):raise RuntimeError('Unsupported personal queue database')
    op.create_table(TABLES[0],*common(),sa.Column('subject_hash',sa.String(64),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('enabled',sa.Boolean(),nullable=False),sa.Column('trusted_roles',sa.JSON(),nullable=False),sa.Column('kinds',sa.JSON(),nullable=False),
        sa.Column('timezone',sa.String(100),nullable=False),sa.Column('quiet_start',sa.String(5),nullable=True),sa.Column('quiet_end',sa.String(5),nullable=True),
        sa.Column('delay_minutes',sa.Integer(),nullable=False),sa.Column('include_unassigned',sa.Boolean(),nullable=False),*dates(),
        sa.UniqueConstraint('tenant_id','employee_id',name='uq_personal_delivery_employee'),sa.CheckConstraint('version>=1 AND delay_minutes BETWEEN 0 AND 1440',name='ck_personal_delivery_policy'))
    op.create_index('ix_personal_delivery_policy_tick',TABLES[0],['enabled','id'])
    op.create_table(TABLES[1],*common(),sa.Column('policy_id',sa.String(100),nullable=False),sa.Column('policy_version',sa.Integer(),nullable=False),
        sa.Column('notification_id',sa.String(100),nullable=False),sa.Column('task_id',sa.String(100),nullable=False),sa.Column('source_hash',sa.String(64),nullable=False),
        sa.Column('source_financial',sa.Boolean(),nullable=False),sa.Column('source_notification_at',sa.DateTime(timezone=True),nullable=False),sa.Column('task_version',sa.Integer(),nullable=False),
        sa.Column('state',sa.String(20),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('available_at',sa.DateTime(timezone=True),nullable=False),*dates(),
        sa.UniqueConstraint('tenant_id','employee_id','notification_id','source_hash',name='uq_personal_delivery_source'),sa.CheckConstraint("state IN ('pending','available','read','cancelled') AND version>=1",name='ck_personal_delivery_state'))
    op.create_index('ix_personal_delivery_page',TABLES[1],['tenant_id','employee_id','created_at','id'])
    op.create_table(TABLES[2],*common(),sa.Column('policy_id',sa.String(100),nullable=False),sa.Column('policy_version',sa.Integer(),nullable=False),
        sa.Column('delivery_id',sa.String(100),nullable=True),sa.Column('action',sa.String(30),nullable=False),sa.Column('financial',sa.Boolean(),nullable=False),
        sa.Column('idempotency_key',sa.String(100),nullable=False),sa.Column('request_hash',sa.String(64),nullable=False),sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('snapshot_hash',sa.String(64),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','employee_id','idempotency_key',name='uq_personal_delivery_event_key'))
    op.create_index('ix_personal_delivery_event_page',TABLES[2],['tenant_id','employee_id','created_at','id'])
    op.create_index('ix_personal_delivery_policy_head',TABLES[2],['tenant_id','policy_id','policy_version','action'])
    if dialect=='sqlite':
        for verb in ('UPDATE','DELETE'):op.execute(f"CREATE TRIGGER personal_delivery_events_no_{verb.lower()} BEFORE {verb} ON personal_delivery_events BEGIN SELECT RAISE(ABORT,'Personal delivery history is append-only'); END")
        op.execute(SQLITE_EVENT_GUARD)
    else:
        op.execute(PG_EVENT_FUNCTION)
        op.execute('CREATE TRIGGER personal_delivery_event_guard BEFORE INSERT OR UPDATE OR DELETE ON personal_delivery_events FOR EACH ROW EXECUTE FUNCTION guard_personal_delivery_event()')

def remove(op):
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':op.execute('LOCK TABLE '+','.join(TABLES)+' IN ACCESS EXCLUSIVE MODE')
    elif connection.dialect.name=='sqlite':op.execute('UPDATE personal_delivery_policies SET id=id WHERE 0=1')
    else:raise RuntimeError('Unsupported personal queue database')
    if any(connection.scalar(sa.text('SELECT COUNT(*) FROM '+table)) for table in TABLES):raise RuntimeError('Personal policies/messages/evidence prevent downgrade')
    for table in reversed(TABLES):op.drop_table(table)
    if connection.dialect.name=='postgresql':op.execute('DROP FUNCTION guard_personal_delivery_event()')
def upgrade(connection):install(Operations(MigrationContext.configure(connection)))
def downgrade(connection):remove(Operations(MigrationContext.configure(connection)))
