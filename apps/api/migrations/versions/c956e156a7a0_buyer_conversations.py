revision='c956e156a7a0'
down_revision='c955d0459690'
branch_labels=None
depends_on=None

from alembic import op
"""Frozen explicit preparation DDL; no shared metadata create/drop operations."""
from sqlalchemy import text

TABLES=('buyer_threads','buyer_messages','buyer_thread_events')


def install(conn):
    pg=conn.dialect.name=='postgresql';dt='TIMESTAMP WITH TIME ZONE' if pg else 'DATETIME';js='JSON'
    conn.execute(text(f'''CREATE TABLE buyer_threads (
      id VARCHAR(36) NOT NULL PRIMARY KEY,tenant_id VARCHAR NOT NULL,sku_id VARCHAR NOT NULL,
      channel VARCHAR(10) NOT NULL,kind VARCHAR(12) NOT NULL,source_id VARCHAR(120) NOT NULL,
      source_ref VARCHAR(500) NOT NULL,idempotency_key VARCHAR(36) NOT NULL,request_hash VARCHAR(64) NOT NULL,
      received_at {dt} NOT NULL,status VARCHAR(30) NOT NULL,version INTEGER NOT NULL,
      safety_flag BOOLEAN NOT NULL,draft VARCHAR(4000),sla {js},due_at {dt},first_reply_at {dt},
      chain_hash VARCHAR(64) NOT NULL,created_at {dt} NOT NULL,updated_at {dt} NOT NULL,
      CONSTRAINT uq_buyer_thread_source UNIQUE(tenant_id,channel,kind,source_id),
      CONSTRAINT uq_buyer_thread_key UNIQUE(tenant_id,idempotency_key))'''))
    conn.execute(text(f'''CREATE TABLE buyer_messages (
      id VARCHAR(36) NOT NULL PRIMARY KEY,tenant_id VARCHAR NOT NULL,thread_id VARCHAR(36) NOT NULL,
      direction VARCHAR(12) NOT NULL,source_id VARCHAR(120) NOT NULL,source_ref VARCHAR(500) NOT NULL,
      text VARCHAR(4000) NOT NULL,occurred_at {dt} NOT NULL,created_at {dt} NOT NULL,
      CONSTRAINT uq_buyer_message_source UNIQUE(tenant_id,thread_id,direction,source_id))'''))
    conn.execute(text(f'''CREATE TABLE buyer_thread_events (
      id VARCHAR(36) NOT NULL PRIMARY KEY,tenant_id VARCHAR NOT NULL,thread_id VARCHAR(36) NOT NULL,
      version INTEGER NOT NULL,action VARCHAR(40) NOT NULL,actor VARCHAR NOT NULL,
      idempotency_key VARCHAR(36) NOT NULL,request_hash VARCHAR(64) NOT NULL,
      previous_hash VARCHAR(64),fingerprint VARCHAR(64) NOT NULL,snapshot {js} NOT NULL,created_at {dt} NOT NULL,
      CONSTRAINT uq_buyer_event_version UNIQUE(tenant_id,thread_id,version),
      CONSTRAINT uq_buyer_event_key UNIQUE(tenant_id,idempotency_key))'''))
    for table,name,columns in (('buyer_threads','ix_buyer_thread_page','tenant_id,created_at,id'),('buyer_messages','ix_buyer_message_page','tenant_id,thread_id,created_at,id'),('buyer_thread_events','ix_buyer_event_page','tenant_id,thread_id,created_at,id')):
        conn.execute(text(f'CREATE INDEX {name} ON {table} ({columns})'))
    if pg:
        conn.execute(text('''CREATE FUNCTION buyer_thread_source_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Buyer thread identity must be preserved'; END IF;
          IF ROW(OLD.id,OLD.tenant_id,OLD.sku_id,OLD.channel,OLD.kind,OLD.source_id,OLD.source_ref,OLD.idempotency_key,OLD.request_hash,OLD.received_at,OLD.sla::text,OLD.due_at,OLD.created_at) IS DISTINCT FROM ROW(NEW.id,NEW.tenant_id,NEW.sku_id,NEW.channel,NEW.kind,NEW.source_id,NEW.source_ref,NEW.idempotency_key,NEW.request_hash,NEW.received_at,NEW.sla::text,NEW.due_at,NEW.created_at) THEN RAISE EXCEPTION 'Buyer thread source must be preserved'; END IF;
          RETURN NEW;
        END $$'''))
        conn.execute(text('CREATE TRIGGER guard_buyer_thread_source BEFORE UPDATE OR DELETE ON buyer_threads FOR EACH ROW EXECUTE FUNCTION buyer_thread_source_guard()'))
        conn.execute(text('''CREATE FUNCTION buyer_conversation_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP != 'INSERT' THEN RAISE EXCEPTION 'Buyer conversation evidence is append-only'; END IF;
          IF TG_TABLE_NAME='buyer_messages' THEN
            IF length(NEW.text)>4000 OR length(NEW.source_ref)>500 THEN RAISE EXCEPTION 'Buyer message source exceeds bound'; END IF;
          ELSIF octet_length(NEW.snapshot::text)>65536 THEN RAISE EXCEPTION 'Buyer event source exceeds bound'; END IF;
          RETURN NEW;
        END $$'''))
        for table in ('buyer_messages','buyer_thread_events'):
            conn.execute(text(f'CREATE TRIGGER guard_{table} BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION buyer_conversation_guard()'))
    else:
        conn.execute(text("CREATE TRIGGER guard_buyer_thread_delete BEFORE DELETE ON buyer_threads BEGIN SELECT RAISE(ABORT,'Buyer thread identity must be preserved'); END"))
        frozen=('id','tenant_id','sku_id','channel','kind','source_id','source_ref','idempotency_key','request_hash','received_at','sla','due_at','created_at')
        condition=' OR '.join('OLD.'+key+' IS NOT NEW.'+key for key in frozen)
        conn.execute(text(f"CREATE TRIGGER guard_buyer_thread_source BEFORE UPDATE ON buyer_threads WHEN {condition} BEGIN SELECT RAISE(ABORT,'Buyer thread source must be preserved'); END"))
        for table in ('buyer_messages','buyer_thread_events'):
            for action in ('UPDATE','DELETE'):
                conn.execute(text(f"CREATE TRIGGER guard_{table}_{action.lower()} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'Buyer conversation evidence is append-only'); END"))
        conn.execute(text("CREATE TRIGGER guard_buyer_message_size BEFORE INSERT ON buyer_messages WHEN length(NEW.text)>4000 OR length(NEW.source_ref)>500 BEGIN SELECT RAISE(ABORT,'Buyer message source exceeds bound'); END"))
        conn.execute(text("CREATE TRIGGER guard_buyer_event_size BEFORE INSERT ON buyer_thread_events WHEN length(CAST(NEW.snapshot AS BLOB))>65536 BEGIN SELECT RAISE(ABORT,'Buyer event source exceeds bound'); END"))


def remove(conn):
    if conn.dialect.name=='postgresql':conn.execute(text('LOCK TABLE buyer_threads,buyer_messages,buyer_thread_events IN ACCESS EXCLUSIVE MODE'))
    else:conn.execute(text('UPDATE buyer_threads SET version=version WHERE 0'))
    if any(conn.scalar(text(f'SELECT 1 FROM {table} LIMIT 1')) for table in TABLES):raise RuntimeError('Buyer conversation evidence must be preserved')
    for table in reversed(TABLES):conn.execute(text(f'DROP TABLE {table}'))
    if conn.dialect.name=='postgresql':
        conn.execute(text('DROP FUNCTION buyer_conversation_guard()'))
        conn.execute(text('DROP FUNCTION buyer_thread_source_guard()'))


def upgrade():install(op.get_bind())
def downgrade():remove(op.get_bind())
