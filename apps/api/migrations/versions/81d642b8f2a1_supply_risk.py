"""v34 immutable internal supply-delay evidence."""
from alembic import op
import sqlalchemy as sa
revision = '81d642b8f2a1'
down_revision = 'ce2148d732a0'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('supply_risk_evidence',
        sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('order_id', sa.String(), nullable=False), sa.Column('sku_id', sa.String(), nullable=False),
        sa.Column('order_version', sa.Integer(), nullable=False), sa.Column('business_date', sa.Date(), nullable=False),
        sa.Column('previous_on', sa.Date(), nullable=False), sa.Column('expected_on', sa.Date(), nullable=False),
        sa.Column('horizon_days', sa.Integer(), nullable=False), sa.Column('source_hash', sa.String(64), nullable=False),
        sa.Column('preview_hash', sa.String(64), nullable=False), sa.Column('source_snapshot', sa.JSON(), nullable=False),
        sa.Column('result', sa.JSON(), nullable=False), sa.Column('state', sa.String(40), nullable=False),
        sa.Column('origin', sa.String(30), nullable=False), sa.Column('actor', sa.String(200), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('tenant_id', 'order_id', 'order_version', 'business_date', 'source_hash', name='uq_supply_risk_source'))
    op.create_index('ix_supply_risk_evidence_tenant_id', 'supply_risk_evidence', ['tenant_id'])
    op.create_index('ix_supply_risk_history', 'supply_risk_evidence', ['tenant_id', 'order_id', 'created_at', 'id'])
    connection = op.get_bind()
    if connection.dialect.name == 'sqlite':
        for verb in ('UPDATE', 'DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER supply_risk_evidence_no_{verb.lower()} BEFORE {verb} ON supply_risk_evidence BEGIN SELECT RAISE(ABORT, 'supply risk evidence is append-only'); END"))
    else:
        connection.execute(sa.text("CREATE FUNCTION reject_supply_risk_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'supply risk evidence is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER supply_risk_evidence_immutable BEFORE UPDATE OR DELETE ON supply_risk_evidence FOR EACH ROW EXECUTE FUNCTION reject_supply_risk_mutation()'))


def downgrade():
    connection = op.get_bind()
    if connection.dialect.name == 'postgresql':
        connection.execute(sa.text('LOCK TABLE supply_risk_evidence IN ACCESS EXCLUSIVE MODE'))
    else:
        connection.execute(sa.text('UPDATE purchase_orders SET id=id WHERE 0=1'))
    if connection.scalar(sa.text('SELECT COUNT(*) FROM supply_risk_evidence')):
        raise RuntimeError('Cannot downgrade saved v34 supply risk; restore a verified backup')
    if connection.dialect.name == 'sqlite':
        for verb in ('update', 'delete'): connection.execute(sa.text(f'DROP TRIGGER supply_risk_evidence_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER supply_risk_evidence_immutable ON supply_risk_evidence'))
        connection.execute(sa.text('DROP FUNCTION reject_supply_risk_mutation()'))
    op.drop_table('supply_risk_evidence')
