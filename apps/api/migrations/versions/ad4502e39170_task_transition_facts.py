"""Observed task status facts, append-only, without historical backfill."""
revision="ad4502e39170"
down_revision="ef44ac902b31"
branch_labels=None
depends_on=None
from alembic import op
import sqlalchemy as sa


def upgrade():
    op.create_table('task_transition_facts',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('task_id',sa.String(),nullable=False),sa.Column('kind',sa.String(20),nullable=False),
        sa.Column('task_role',sa.String(40),nullable=True),sa.Column('task_type_code',sa.String(80),nullable=True),
        sa.Column('from_status',sa.String(30),nullable=True),sa.Column('to_status',sa.String(30),nullable=False),
        sa.Column('old_version',sa.Integer(),nullable=False),sa.Column('new_version',sa.Integer(),nullable=False),
        sa.Column('event_at',sa.DateTime(timezone=True),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('mode',sa.String(30),nullable=False),sa.Column('source_kind',sa.String(80),nullable=False),
        sa.Column('actor_hash',sa.String(64),nullable=True),sa.Column('previous_id',sa.String(),nullable=True),
        sa.Column('previous_hash',sa.String(64),nullable=True),sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('interval_start_at',sa.DateTime(timezone=True),nullable=True),sa.Column('interval_basis',sa.String(30),nullable=False),
        sa.Column('duration_us',sa.BigInteger(),nullable=True),sa.Column('unknown_reason',sa.String(80),nullable=True),
        sa.UniqueConstraint('tenant_id','task_id','new_version',name='uq_task_transition_version'))
    op.create_index('ix_task_transition_facts_tenant_id','task_transition_facts',['tenant_id'])
    op.create_index('ix_task_transition_task','task_transition_facts',['tenant_id','task_id','new_version'])
    op.create_index('ix_task_transition_time','task_transition_facts',['tenant_id','created_at','id'])
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER task_transition_facts_no_{verb.lower()} BEFORE {verb} ON task_transition_facts BEGIN SELECT RAISE(ABORT,'task transition fact is append-only'); END"))
    elif connection.dialect.name=='postgresql':
        connection.execute(sa.text("CREATE FUNCTION reject_task_transition_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'task transition fact is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER task_transition_facts_immutable BEFORE UPDATE OR DELETE ON task_transition_facts FOR EACH ROW EXECUTE FUNCTION reject_task_transition_mutation()'))
    else:raise RuntimeError('Unsupported database dialect')


def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE task_transition_facts IN ACCESS EXCLUSIVE MODE'))
    else:connection.execute(sa.text('UPDATE tasks SET id=id WHERE 0=1'))
    if connection.scalar(sa.text('SELECT COUNT(*) FROM task_transition_facts')):
        raise RuntimeError('Cannot downgrade observed task facts; restore a verified backup')
    if connection.dialect.name=='sqlite':
        for verb in ('update','delete'):connection.execute(sa.text(f'DROP TRIGGER task_transition_facts_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER task_transition_facts_immutable ON task_transition_facts'))
        connection.execute(sa.text('DROP FUNCTION reject_task_transition_mutation()'))
    op.drop_table('task_transition_facts')
