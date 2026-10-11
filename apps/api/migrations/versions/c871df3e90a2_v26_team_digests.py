"""v26 opt-in team digests and immutable delivery evidence."""
from alembic import op
import sqlalchemy as sa
revision = 'c871df3e90a2'
down_revision = 'ae7825934a51'
branch_labels = None
depends_on = None
TABLES = ('digest_schedules', 'digest_deliveries')


def upgrade():
    op.create_table('digest_schedules',
    sa.Column('role', sa.String(length=40), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('daily_enabled', sa.Boolean(), nullable=False),
    sa.Column('weekly_enabled', sa.Boolean(), nullable=False),
    sa.Column('timezone', sa.String(length=40), nullable=False),
    sa.Column('daily_minute', sa.Integer(), nullable=False),
    sa.Column('daily_weekdays_mask', sa.Integer(), nullable=False),
    sa.Column('weekly_weekday', sa.Integer(), nullable=False),
    sa.Column('weekly_minute', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'role')
    )
    op.create_index(op.f('ix_digest_schedules_tenant_id'), 'digest_schedules', ['tenant_id'], unique=False)
    op.create_table('digest_deliveries',
    sa.Column('role', sa.String(length=40), nullable=False),
    sa.Column('policy_id', sa.String(), nullable=False),
    sa.Column('policy_version', sa.Integer(), nullable=False),
    sa.Column('frequency', sa.String(length=10), nullable=False),
    sa.Column('window_key', sa.String(length=20), nullable=False),
    sa.Column('timezone', sa.String(length=40), nullable=False),
    sa.Column('period_start', sa.DateTime(timezone=True), nullable=False),
    sa.Column('period_end', sa.DateTime(timezone=True), nullable=False),
    sa.Column('as_of', sa.DateTime(timezone=True), nullable=False),
    sa.Column('counts', sa.JSON(), nullable=False),
    sa.Column('links', sa.JSON(), nullable=False),
    sa.Column('financials', sa.JSON(), nullable=False),
    sa.Column('scope_hash', sa.String(length=64), nullable=False),
    sa.Column('source_hash', sa.String(length=64), nullable=False),
    sa.Column('notification_id', sa.String(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'role', 'frequency', 'window_key', name='uq_digest_window')
    )
    op.create_index(op.f('ix_digest_deliveries_tenant_id'), 'digest_deliveries', ['tenant_id'], unique=False)
    op.create_index('ix_digest_delivery_role_asof', 'digest_deliveries', ['tenant_id', 'role', 'as_of', 'id'], unique=False)

    connection = op.get_bind()
    if connection.dialect.name == 'sqlite':
        for verb in ('UPDATE', 'DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER digest_deliveries_no_{verb.lower()} BEFORE {verb} ON digest_deliveries BEGIN SELECT RAISE(ABORT, 'digest deliveries are append-only'); END"))
    else:
        connection.execute(sa.text("CREATE FUNCTION reject_digest_delivery_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'digest deliveries are append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER digest_deliveries_immutable BEFORE UPDATE OR DELETE ON digest_deliveries FOR EACH ROW EXECUTE FUNCTION reject_digest_delivery_mutation()'))


def downgrade():
    connection = op.get_bind()
    for name in TABLES:
        if connection.scalar(sa.text(f'SELECT COUNT(*) FROM {name}')):
            raise RuntimeError('Cannot downgrade saved v26 records; restore a verified backup')
    if connection.dialect.name == 'sqlite':
        for verb in ('update', 'delete'):
            connection.execute(sa.text(f'DROP TRIGGER digest_deliveries_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER digest_deliveries_immutable ON digest_deliveries'))
        connection.execute(sa.text('DROP FUNCTION reject_digest_delivery_mutation()'))
    for name in reversed(TABLES):
        op.drop_table(name)
