revision='c9591479dad0'
down_revision='c9580368c9c0'
branch_labels=None
depends_on=None
from alembic import op
"""Frozen additive v59 preparation DDL; intentionally outside actual revisions."""
from sqlalchemy import text

TABLES = ('automatic_capture_policies', 'automatic_capture_configurations', 'automatic_capture_evidence')


def install(conn):
    pg = conn.dialect.name == 'postgresql'
    dt = 'TIMESTAMP WITH TIME ZONE' if pg else 'DATETIME'
    conn.execute(text(f'''CREATE TABLE automatic_capture_policies (
      id VARCHAR(36) NOT NULL PRIMARY KEY,tenant_id VARCHAR NOT NULL,kind VARCHAR(30) NOT NULL,
      profile_role VARCHAR(40) NOT NULL,requires_finance BOOLEAN NOT NULL,version INTEGER NOT NULL,enabled BOOLEAN NOT NULL,
      configuration JSON NOT NULL,configuration_hash VARCHAR(64) NOT NULL,last_attempt_at {dt},
      created_at {dt} NOT NULL,updated_at {dt} NOT NULL,
      CONSTRAINT uq_capture_profile UNIQUE(tenant_id,kind,profile_role))'''))
    conn.execute(text(f'''CREATE TABLE automatic_capture_configurations (
      id VARCHAR(36) NOT NULL PRIMARY KEY,tenant_id VARCHAR NOT NULL,policy_id VARCHAR(36) NOT NULL,
      version INTEGER NOT NULL,actor VARCHAR NOT NULL,idempotency_key VARCHAR(36) NOT NULL,
      request_hash VARCHAR(64) NOT NULL,configuration_hash VARCHAR(64) NOT NULL,snapshot JSON NOT NULL,
      created_at {dt} NOT NULL,CONSTRAINT uq_capture_config_key UNIQUE(tenant_id,idempotency_key),
      CONSTRAINT uq_capture_config_version UNIQUE(tenant_id,policy_id,version))'''))
    conn.execute(text(f'''CREATE TABLE automatic_capture_evidence (
      id VARCHAR(36) NOT NULL PRIMARY KEY,tenant_id VARCHAR NOT NULL,policy_id VARCHAR(36) NOT NULL,
      kind VARCHAR(30) NOT NULL,profile_role VARCHAR(40) NOT NULL,requires_finance BOOLEAN NOT NULL,business_period VARCHAR(10) NOT NULL,
      policy_version INTEGER NOT NULL,source_hash VARCHAR(64) NOT NULL,snapshot_hash VARCHAR(64) NOT NULL,
      snapshot JSON NOT NULL,created_at {dt} NOT NULL,
      CONSTRAINT uq_capture_period UNIQUE(tenant_id,policy_id,business_period))'''))
    conn.execute(text('CREATE INDEX ix_capture_scan ON automatic_capture_policies (enabled,last_attempt_at,id)'))
    conn.execute(text('CREATE INDEX ix_capture_history ON automatic_capture_evidence (tenant_id,policy_id,created_at,id)'))
    if pg:
        conn.execute(text('''CREATE FUNCTION automatic_capture_policy_guard() RETURNS trigger LANGUAGE plpgsql AS $$
          BEGIN
            IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Capture policy scope must be preserved'; END IF;
            IF TG_OP='UPDATE' AND ROW(OLD.id,OLD.tenant_id,OLD.kind,OLD.profile_role,OLD.created_at) IS DISTINCT FROM ROW(NEW.id,NEW.tenant_id,NEW.kind,NEW.profile_role,NEW.created_at)
              THEN RAISE EXCEPTION 'Capture policy scope must be preserved'; END IF;
            IF octet_length(NEW.configuration::text)>32768 THEN RAISE EXCEPTION 'Capture configuration exceeds bound'; END IF;
            RETURN NEW;
          END $$'''))
        conn.execute(text('CREATE TRIGGER guard_capture_policy BEFORE INSERT OR UPDATE OR DELETE ON automatic_capture_policies FOR EACH ROW EXECUTE FUNCTION automatic_capture_policy_guard()'))
        conn.execute(text('''CREATE FUNCTION automatic_capture_guard() RETURNS trigger LANGUAGE plpgsql AS $$
          BEGIN
            IF TG_OP != 'INSERT' THEN RAISE EXCEPTION 'Automatic capture evidence is append-only'; END IF;
            IF octet_length(NEW.snapshot::text) > (CASE WHEN TG_TABLE_NAME='automatic_capture_configurations' THEN 32768 ELSE 2097152 END)
              THEN RAISE EXCEPTION 'Automatic capture exceeds source bound'; END IF;
            RETURN NEW;
          END $$'''))
        for table in TABLES[1:]:
            conn.execute(text(f'CREATE TRIGGER guard_{table} BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION automatic_capture_guard()'))
    else:
        conn.execute(text("CREATE TRIGGER guard_capture_policy_delete BEFORE DELETE ON automatic_capture_policies BEGIN SELECT RAISE(ABORT,'Capture policy scope must be preserved'); END"))
        conn.execute(text("CREATE TRIGGER guard_capture_policy_identity BEFORE UPDATE ON automatic_capture_policies WHEN OLD.id IS NOT NEW.id OR OLD.tenant_id IS NOT NEW.tenant_id OR OLD.kind IS NOT NEW.kind OR OLD.profile_role IS NOT NEW.profile_role OR OLD.created_at IS NOT NEW.created_at BEGIN SELECT RAISE(ABORT,'Capture policy scope must be preserved'); END"))
        for action in ('INSERT', 'UPDATE'):
            conn.execute(text(f"CREATE TRIGGER guard_capture_policy_size_{action.lower()} BEFORE {action} ON automatic_capture_policies WHEN length(CAST(NEW.configuration AS BLOB))>32768 BEGIN SELECT RAISE(ABORT,'Capture configuration exceeds bound'); END"))
        for table, limit in ((TABLES[1], 32768), (TABLES[2], 2097152)):
            for action in ('UPDATE', 'DELETE'):
                conn.execute(text(f"CREATE TRIGGER guard_{table}_{action.lower()} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'Automatic capture evidence is append-only'); END"))
            conn.execute(text(f"CREATE TRIGGER guard_{table}_size BEFORE INSERT ON {table} WHEN length(CAST(NEW.snapshot AS BLOB))>{limit} BEGIN SELECT RAISE(ABORT,'Automatic capture exceeds source bound'); END"))


def remove(conn):
    if conn.dialect.name == 'postgresql':
        conn.execute(text('LOCK TABLE automatic_capture_policies,automatic_capture_configurations,automatic_capture_evidence IN ACCESS EXCLUSIVE MODE'))
    else:
        conn.execute(text('UPDATE automatic_capture_policies SET version=version WHERE 0'))
    if any(conn.scalar(text(f'SELECT 1 FROM {table} LIMIT 1')) for table in TABLES):
        raise RuntimeError('Automatic capture evidence must be preserved')
    for table in reversed(TABLES):
        conn.execute(text(f'DROP TABLE {table}'))
    if conn.dialect.name == 'postgresql':
        conn.execute(text('DROP FUNCTION automatic_capture_guard()'))
        conn.execute(text('DROP FUNCTION automatic_capture_policy_guard()'))


def upgrade():install(op.get_bind())
def downgrade():remove(op.get_bind())
