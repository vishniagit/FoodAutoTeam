"""Work group chats and immutable task origins."""
from alembic import op
import sqlalchemy as sa

revision = 'v8f2b4d7a9e6'
down_revision = 'u7e1a3c6f8d5'
branch_labels = depends_on = None


def common():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def col(name, kind, nullable=False): return sa.Column(name, kind, nullable=nullable)


def upgrade():
    tables = {
        'group_chats': [col('title', sa.String(160)), col('owner_id', sa.String()), col('creator', sa.String(200)),
            col('request_key', sa.String(36)), col('request_hash', sa.String(64)), col('archived', sa.Boolean()), col('version', sa.Integer()), col('seq', sa.Integer()),
            sa.UniqueConstraint('tenant_id', 'creator', 'request_key')],
        'group_chat_members': [col('chat_id', sa.String()), col('employee_id', sa.String()), col('active', sa.Boolean()), sa.UniqueConstraint('tenant_id', 'chat_id', 'employee_id')],
        'group_chat_reads': [col('chat_id', sa.String()), col('actor', sa.String(200)), col('last_read_seq', sa.Integer()), col('muted', sa.Boolean()), sa.UniqueConstraint('tenant_id', 'chat_id', 'actor')],
        'group_chat_messages': [col('chat_id', sa.String()), col('actor', sa.String(200)), col('author_id', sa.String()), col('author_label', sa.String(200)),
            col('text', sa.String(4000)), col('reply_to_id', sa.String(), True), col('seq', sa.Integer()), col('version', sa.Integer()), col('deleted', sa.Boolean()),
            col('request_key', sa.String(36)), col('request_hash', sa.String(64)), sa.UniqueConstraint('tenant_id', 'chat_id', 'seq'), sa.UniqueConstraint('tenant_id', 'actor', 'request_key')],
        'group_chat_revisions': [col('message_id', sa.String()), col('version', sa.Integer()), col('actor', sa.String(200)), col('snapshot', sa.JSON()), sa.UniqueConstraint('tenant_id', 'message_id', 'version')],
        'group_chat_events': [col('chat_id', sa.String()), col('seq', sa.Integer()), col('kind', sa.String(30)), col('object_id', sa.String(), True), sa.UniqueConstraint('tenant_id', 'chat_id', 'seq')],
        'group_chat_files': [col('chat_id', sa.String()), col('actor', sa.String(200)), col('file_name', sa.String(200)), col('mime_type', sa.String(120)),
            col('size', sa.Integer()), col('sha256', sa.String(64)), col('data', sa.LargeBinary()), col('request_key', sa.String(36)), col('request_hash', sa.String(64)), sa.UniqueConstraint('tenant_id', 'actor', 'request_key')],
        'group_chat_message_files': [col('message_id', sa.String()), col('file_id', sa.String()), col('position', sa.Integer()), sa.UniqueConstraint('tenant_id', 'file_id')],
        'group_chat_task_origins': [col('chat_id', sa.String()), col('message_id', sa.String()), col('task_id', sa.String()), col('actor', sa.String(200)),
            col('request_key', sa.String(36)), col('request_hash', sa.String(64)), col('snapshot', sa.JSON()), sa.UniqueConstraint('tenant_id', 'task_id'), sa.UniqueConstraint('tenant_id', 'actor', 'request_key')],
    }
    immutable = {'group_chat_revisions', 'group_chat_events', 'group_chat_files', 'group_chat_message_files', 'group_chat_task_origins'}
    for name, columns in tables.items():
        op.create_table(name, *common(), *columns)
        op.create_index('ix_' + name + '_tenant_id', name, ['tenant_id'])
        if name in immutable:
            if op.get_bind().dialect.name == 'sqlite':
                for verb in ('UPDATE', 'DELETE'):
                    op.execute(f"CREATE TRIGGER {name}_no_{verb.lower()} BEFORE {verb} ON {name} BEGIN SELECT RAISE(ABORT, 'chat evidence is append-only'); END")
            else:
                op.execute("CREATE OR REPLACE FUNCTION reject_chat_evidence_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'chat evidence is append-only'; END $$")
                op.execute(f'CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION reject_chat_evidence_mutation()')
    for name, table, columns in [
        ('ix_chat_member_employee', 'group_chat_members', ['tenant_id', 'employee_id', 'active', 'chat_id']),
        ('ix_chat_message_thread', 'group_chat_messages', ['tenant_id', 'chat_id', 'seq']),
        ('ix_chat_event_cursor', 'group_chat_events', ['tenant_id', 'chat_id', 'seq']),
        ('ix_chat_message_file', 'group_chat_message_files', ['tenant_id', 'message_id']),
        ('ix_chat_task_message', 'group_chat_task_origins', ['tenant_id', 'chat_id', 'message_id']),
    ]: op.create_index(name, table, columns)


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text('SELECT COUNT(*) FROM group_chats')):
        raise RuntimeError('Export group chats and task origins before downgrade')
    for name in ('group_chat_task_origins', 'group_chat_message_files', 'group_chat_files', 'group_chat_events', 'group_chat_revisions', 'group_chat_messages', 'group_chat_reads', 'group_chat_members', 'group_chats'):
        op.drop_table(name)
    if connection.dialect.name == 'postgresql': op.execute('DROP FUNCTION reject_chat_evidence_mutation()')
