"""Explicit immutable SKU launch grounds and permanent code reservations.

The actual revision must embed this explicit DDL, not import live ORM metadata.
"""
revision='c953be237470'
down_revision='c952ad126360'
branch_labels=None
depends_on=None

from alembic import op
from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa


def tables(ddl):
    ddl.create_table('sku_launch_requests',
        sa.Column('id',sa.String(36),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('idea_id',sa.String(),nullable=False),sa.Column('idea_version',sa.Integer(),nullable=False),
        sa.Column('internal_code',sa.String(64),nullable=False),sa.Column('actor',sa.String(),nullable=False),
        sa.Column('idempotency_key',sa.String(36),nullable=False),sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('source_hash',sa.String(64),nullable=False),sa.Column('grounds',sa.JSON(),nullable=False),
        sa.Column('product',sa.JSON(),nullable=False),sa.Column('status',sa.String(30),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('sku_id',sa.String(),nullable=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','internal_code',name='uq_launch_reserved_code'),
        sa.UniqueConstraint('tenant_id','idea_id','idea_version',name='uq_launch_approved_idea'),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_launch_request_key'))
    ddl.create_index('ix_launch_page','sku_launch_requests',['tenant_id','created_at','id'])
    ddl.create_table('sku_launch_evidence',
        sa.Column('id',sa.String(36),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('request_id',sa.String(36),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('action',sa.String(30),nullable=False),sa.Column('actor',sa.String(),nullable=False),
        sa.Column('idempotency_key',sa.String(36),nullable=False),sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('previous_hash',sa.String(64),nullable=True),sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','request_id','version',name='uq_launch_event_version'),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_launch_event_key'))
    ddl.create_index('ix_launch_history','sku_launch_evidence',['tenant_id','request_id','created_at','id'])


def guards(bind):
    if bind.dialect.name=='sqlite':
        bind.execute(sa.text("CREATE TRIGGER sku_launch_request_size BEFORE INSERT ON sku_launch_requests WHEN length(CAST(NEW.grounds AS BLOB))+length(CAST(NEW.product AS BLOB))>65536 BEGIN SELECT RAISE(ABORT,'SKU launch grounds exceed 64 KiB'); END"))
        for verb in ('UPDATE','DELETE'):
            bind.execute(sa.text(f"CREATE TRIGGER sku_launch_evidence_no_{verb.lower()} BEFORE {verb} ON sku_launch_evidence BEGIN SELECT RAISE(ABORT,'SKU launch evidence is append-only'); END"))
        bind.execute(sa.text("CREATE TRIGGER sku_launch_evidence_size BEFORE INSERT ON sku_launch_evidence WHEN length(CAST(NEW.snapshot AS BLOB))>65536 BEGIN SELECT RAISE(ABORT,'SKU launch snapshot exceeds 64 KiB'); END"))
        bind.execute(sa.text("CREATE TRIGGER sku_launch_grounds_frozen BEFORE UPDATE ON sku_launch_requests WHEN NEW.id!=OLD.id OR NEW.idea_id!=OLD.idea_id OR NEW.idea_version!=OLD.idea_version OR NEW.internal_code!=OLD.internal_code OR NEW.tenant_id!=OLD.tenant_id OR NEW.grounds!=OLD.grounds OR NEW.product!=OLD.product OR NEW.source_hash!=OLD.source_hash OR NEW.request_hash!=OLD.request_hash OR NEW.actor!=OLD.actor OR NEW.idempotency_key!=OLD.idempotency_key OR NEW.created_at!=OLD.created_at BEGIN SELECT RAISE(ABORT,'SKU launch grounds are immutable'); END"))
        bind.execute(sa.text("CREATE TRIGGER sku_launch_no_delete BEFORE DELETE ON sku_launch_requests BEGIN SELECT RAISE(ABORT,'SKU launch reservation is permanent'); END"))
    elif bind.dialect.name=='postgresql':
        bind.execute(sa.text("""CREATE FUNCTION sku_launch_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
 IF TG_TABLE_NAME='sku_launch_evidence' THEN
  IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'SKU launch evidence is append-only'; END IF;
  IF octet_length(NEW.snapshot::text)>65536 THEN RAISE EXCEPTION 'SKU launch snapshot exceeds 64 KiB'; END IF;
 ELSE
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'SKU launch reservation is permanent'; END IF;
  IF TG_OP='INSERT' THEN
   IF octet_length(NEW.grounds::text)+octet_length(NEW.product::text)>65536 THEN RAISE EXCEPTION 'SKU launch grounds exceed 64 KiB'; END IF;
   RETURN NEW;
  END IF;
  IF ROW(NEW.id,NEW.idea_id,NEW.idea_version,NEW.internal_code,NEW.tenant_id,NEW.grounds::text,NEW.product::text,NEW.source_hash,NEW.request_hash,NEW.actor,NEW.idempotency_key,NEW.created_at) IS DISTINCT FROM ROW(OLD.id,OLD.idea_id,OLD.idea_version,OLD.internal_code,OLD.tenant_id,OLD.grounds::text,OLD.product::text,OLD.source_hash,OLD.request_hash,OLD.actor,OLD.idempotency_key,OLD.created_at) THEN RAISE EXCEPTION 'SKU launch grounds are immutable'; END IF;
 END IF; RETURN NEW; END $$"""))
        bind.execute(sa.text('CREATE TRIGGER sku_launch_evidence_guard BEFORE INSERT OR UPDATE OR DELETE ON sku_launch_evidence FOR EACH ROW EXECUTE FUNCTION sku_launch_guard()'))
        bind.execute(sa.text('CREATE TRIGGER sku_launch_request_guard BEFORE INSERT OR UPDATE OR DELETE ON sku_launch_requests FOR EACH ROW EXECUTE FUNCTION sku_launch_guard()'))
    else:raise RuntimeError('Unsupported database')


def install(bind):
    tables(Operations(MigrationContext.configure(bind)));guards(bind)


def upgrade():
    tables(op);guards(op.get_bind())


def remove(bind,ddl):
    if bind.dialect.name=='postgresql':bind.execute(sa.text('LOCK TABLE sku_launch_requests,sku_launch_evidence IN ACCESS EXCLUSIVE MODE'))
    elif bind.dialect.name=='sqlite':bind.execute(sa.text('UPDATE sku_launch_requests SET version=version WHERE 0=1'))
    else:raise RuntimeError('Unsupported database')
    if any(bind.scalar(sa.text('SELECT COUNT(*) FROM '+name)) for name in ('sku_launch_requests','sku_launch_evidence')):
        raise RuntimeError('Saved launch grounds cannot be downgraded; use verified backup')
    ddl.drop_table('sku_launch_evidence');ddl.drop_table('sku_launch_requests')
    if bind.dialect.name=='postgresql':bind.execute(sa.text('DROP FUNCTION sku_launch_guard()'))


def downgrade():remove(op.get_bind(),op)

