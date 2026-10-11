"""Frozen internal order payment schema and append-only evidence guards."""
from alembic import op
import sqlalchemy as sa

revision='c951fc015250'
down_revision='c950eb904140'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('order_payment_evidence',
        sa.Column('id',sa.String(),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('plan_id',sa.String(),nullable=False),
        sa.Column('sequence',sa.Integer(),nullable=False),
        sa.Column('action',sa.String(20),nullable=False),
        sa.Column('order_version',sa.Integer(),nullable=False),
        sa.Column('actor_hash',sa.String(64),nullable=False),
        sa.Column('idempotency_key',sa.String(36),nullable=False),
        sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('previous_hash',sa.String(64),nullable=True),
        sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),
        sa.Column('payment_stage_id',sa.String(60),nullable=True),
        sa.Column('payment_units',sa.BigInteger(),nullable=True),
        sa.Column('payment_on',sa.Date(),nullable=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_order_payment_request'),
        sa.UniqueConstraint('tenant_id','plan_id','sequence',name='uq_payment_evidence_sequence'))
    op.create_index('ix_order_payment_evidence_page','order_payment_evidence',['tenant_id', 'plan_id', 'created_at', 'id'])
    op.create_index('ix_order_payment_evidence_tenant_id','order_payment_evidence',['tenant_id'])
    op.create_table('order_payment_plans',
        sa.Column('id',sa.String(),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('order_id',sa.String(),nullable=False),
        sa.Column('order_version',sa.Integer(),nullable=False),
        sa.Column('order_hash',sa.String(64),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('status',sa.String(20),nullable=False),
        sa.Column('total_units',sa.BigInteger(),nullable=False),
        sa.Column('source_ref',sa.String(200),nullable=False),
        sa.Column('source_note',sa.String(500),nullable=False),
        sa.Column('head_hash',sa.String(64),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','order_id',name='uq_order_payment_plan'))
    op.create_index('ix_order_payment_plan_page','order_payment_plans',['tenant_id', 'created_at', 'id'])
    op.create_index('ix_order_payment_plans_tenant_id','order_payment_plans',['tenant_id'])
    op.create_table('order_payment_stages',
        sa.Column('id',sa.String(),nullable=False,primary_key=True),
        sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('plan_id',sa.String(),nullable=False),
        sa.Column('stage_id',sa.String(60),nullable=False),
        sa.Column('label',sa.String(200),nullable=False),
        sa.Column('due_on',sa.Date(),nullable=False),
        sa.Column('amount_units',sa.BigInteger(),nullable=False),
        sa.Column('cash_entry_id',sa.String(),nullable=True),
        sa.Column('cash_source_hash',sa.String(64),nullable=True),
        sa.UniqueConstraint('tenant_id','cash_entry_id',name='uq_payment_declared_cash_link'),
        sa.UniqueConstraint('tenant_id','plan_id','stage_id',name='uq_payment_stage'))
    op.create_index('ix_order_payment_stages_plan_id','order_payment_stages',['plan_id'])
    op.create_index('ix_order_payment_stages_tenant_id','order_payment_stages',['tenant_id'])
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER order_payment_evidence_no_{verb.lower()} BEFORE {verb} ON order_payment_evidence BEGIN SELECT RAISE(ABORT,'internal payment evidence is append-only'); END"))
    elif connection.dialect.name=='postgresql':
        connection.execute(sa.text("CREATE FUNCTION reject_order_payment_evidence_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'internal payment evidence is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER order_payment_evidence_immutable BEFORE UPDATE OR DELETE ON order_payment_evidence FOR EACH ROW EXECUTE FUNCTION reject_order_payment_evidence_mutation()'))
    else:raise RuntimeError('Unsupported database dialect')

def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE order_payment_plans,order_payment_stages,order_payment_evidence IN ACCESS EXCLUSIVE MODE'))
    else:connection.execute(sa.text('UPDATE purchase_orders SET id=id WHERE 0=1'))
    if any(connection.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')) for table in ('order_payment_plans','order_payment_stages','order_payment_evidence')):
        raise RuntimeError('Cannot downgrade saved payment plans or facts; restore verified backup')
    if connection.dialect.name=='sqlite':
        for verb in ('update','delete'):connection.execute(sa.text(f'DROP TRIGGER order_payment_evidence_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER order_payment_evidence_immutable ON order_payment_evidence'))
        connection.execute(sa.text('DROP FUNCTION reject_order_payment_evidence_mutation()'))
    op.drop_table('order_payment_stages')
    op.drop_table('order_payment_plans')
    op.drop_table('order_payment_evidence')
