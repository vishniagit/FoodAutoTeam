revision='c957f267b8b0'
down_revision='c956e156a7a0'
branch_labels=None
depends_on=None

"""Frozen independent shipment DDL; not registered in Alembic versions."""
from alembic import op
import sqlalchemy as sa

def upgrade():
    op.create_table('shipment_evidence',
        sa.Column('id',sa.String(),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('plan_id',sa.String(),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('action',sa.String(length=30),nullable=False),
        sa.Column('idempotency_key',sa.String(length=36),nullable=False),
        sa.Column('request_hash',sa.String(length=64),nullable=False),
        sa.Column('previous_hash',sa.String(length=64),nullable=True),
        sa.Column('fingerprint',sa.String(length=64),nullable=False),
        sa.Column('actor_hash',sa.String(length=64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','plan_id','version',name='uq_shipment_version'),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_shipment_request'),
    )
    op.create_index('ix_shipment_evidence_page','shipment_evidence',['tenant_id', 'plan_id', 'created_at', 'id'],unique=False)
    op.create_index('ix_shipment_evidence_tenant_id','shipment_evidence',['tenant_id'],unique=False)
    op.create_table('shipment_plans',
        sa.Column('id',sa.String(),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('sku_id',sa.String(),nullable=False),
        sa.Column('sku_version',sa.Integer(),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('channel',sa.String(length=10),nullable=False),
        sa.Column('account_label',sa.String(length=120),nullable=False),
        sa.Column('origin_label',sa.String(length=200),nullable=False),
        sa.Column('destination_label',sa.String(length=200),nullable=False),
        sa.Column('declared_slot',sa.String(length=200),nullable=True),
        sa.Column('planned_on',sa.Date(),nullable=False),
        sa.Column('planned_units',sa.Integer(),nullable=False),
        sa.Column('sent_units',sa.Integer(),nullable=False),
        sa.Column('accepted_units',sa.Integer(),nullable=False),
        sa.Column('accepted_final',sa.Boolean(),nullable=False),
        sa.Column('cancelled',sa.Boolean(),nullable=False),
        sa.Column('source_ref',sa.String(length=200),nullable=False),
        sa.Column('source_note',sa.String(length=2000),nullable=False),
        sa.Column('task_id',sa.String(),nullable=True),
        sa.Column('head_hash',sa.String(length=64),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.CheckConstraint('accepted_units>=0 AND sent_units>=accepted_units AND planned_units>=sent_units AND planned_units>0',name='ck_shipment_counts'),
    )
    op.create_index('ix_shipment_plans_page','shipment_plans',['tenant_id', 'created_at', 'id'],unique=False)
    op.create_index('ix_shipment_plans_tenant_id','shipment_plans',['tenant_id'],unique=False)
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER shipment_evidence_no_{verb.lower()} BEFORE {verb} ON shipment_evidence BEGIN SELECT RAISE(ABORT,'shipment evidence is append-only'); END"))
    elif connection.dialect.name=='postgresql':
        connection.execute(sa.text("CREATE FUNCTION reject_shipment_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'shipment evidence is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER shipment_evidence_immutable BEFORE UPDATE OR DELETE ON shipment_evidence FOR EACH ROW EXECUTE FUNCTION reject_shipment_mutation()'))
    else:raise RuntimeError('Unsupported dialect')

def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE shipment_plans,shipment_evidence IN ACCESS EXCLUSIVE MODE'))
    elif connection.dialect.name=='sqlite':connection.execute(sa.text('UPDATE shipment_plans SET version=version WHERE0=1'.replace('WHERE0','WHERE 0')))
    if any(connection.execute(sa.text('SELECT 1 FROM '+table+' LIMIT 1')).first() for table in ('shipment_plans','shipment_evidence')):raise RuntimeError('Shipment rows require preservation; downgrade refused')
    if connection.dialect.name=='postgresql':connection.execute(sa.text('DROP TRIGGER shipment_evidence_immutable ON shipment_evidence'));connection.execute(sa.text('DROP FUNCTION reject_shipment_mutation()'))
    op.drop_table('shipment_evidence')
    op.drop_table('shipment_plans')
