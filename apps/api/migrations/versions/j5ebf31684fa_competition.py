"""Shared competitor observations and price floors for three marketplaces."""
from alembic import op
import sqlalchemy as sa

revision = 'j5ebf31684fa'
down_revision = 'h4dae20573e9'
branch_labels = depends_on = None
TABLES = ('competition_watches', 'competition_observations', 'competition_floors')


def common():
    return [sa.Column('id', sa.String(), primary_key=True), sa.Column('tenant_id', sa.String(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table('competition_watches', *common(),
        sa.Column('offer_id', sa.String(), nullable=False), sa.Column('source_key', sa.String(64), nullable=False),
        sa.Column('provider', sa.String(10), nullable=False), sa.Column('seller', sa.String(200), nullable=False),
        sa.Column('url', sa.String(1500), nullable=False), sa.Column('region', sa.String(120), nullable=False),
        sa.Column('unit', sa.String(10), nullable=False), sa.Column('own_quantity', sa.Numeric(14,4), nullable=False),
        sa.Column('rival_quantity', sa.Numeric(14,4), nullable=False), sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False), sa.UniqueConstraint('tenant_id','source_key',name='uq_competition_watch_source'))
    op.create_table('competition_observations', *common(),
        sa.Column('watch_id', sa.String(), nullable=False), sa.Column('request_key', sa.String(120), nullable=False),
        sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False), sa.Column('price', sa.Numeric(18,2), nullable=False),
        sa.Column('own_price', sa.Numeric(18,2), nullable=True), sa.Column('delivery', sa.Numeric(18,2), nullable=True),
        sa.Column('available', sa.Boolean(), nullable=True), sa.Column('condition', sa.String(20), nullable=False),
        sa.Column('note', sa.String(1000), nullable=False), sa.Column('actor', sa.String(200), nullable=False),
        sa.UniqueConstraint('tenant_id','request_key',name='uq_competition_observation_request'))
    op.create_table('competition_floors', *common(),
        sa.Column('offer_id', sa.String(), nullable=False), sa.Column('price', sa.Numeric(18,2), nullable=False),
        sa.Column('source_note', sa.String(1000), nullable=False), sa.Column('version', sa.Integer(), nullable=False),
        sa.UniqueConstraint('tenant_id','offer_id',name='uq_competition_floor_offer'))
    for table in TABLES: op.create_index('ix_'+table+'_tenant_id',table,['tenant_id'])
    op.create_index('ix_competition_observation_history','competition_observations',['tenant_id','watch_id','observed_at','id'])
    connection = op.get_bind()
    if connection.dialect.name == 'sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER competition_observations_no_{verb.lower()} BEFORE {verb} ON competition_observations BEGIN SELECT RAISE(ABORT,'Price observations are append-only'); END"))
    else:
        connection.execute(sa.text("CREATE FUNCTION reject_competition_observation_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Price observations are append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER competition_observations_immutable BEFORE UPDATE OR DELETE ON competition_observations FOR EACH ROW EXECUTE FUNCTION reject_competition_observation_mutation()'))


def downgrade():
    connection = op.get_bind()
    if connection.dialect.name == 'postgresql': connection.execute(sa.text('LOCK TABLE '+','.join(TABLES)+' IN ACCESS EXCLUSIVE MODE'))
    if any(connection.scalar(sa.text('SELECT COUNT(*) FROM '+table)) for table in TABLES):
        raise RuntimeError('Saved competitor data requires a verified backup to downgrade')
    for table in reversed(TABLES): op.drop_table(table)
    if connection.dialect.name == 'postgresql': connection.execute(sa.text('DROP FUNCTION reject_competition_observation_mutation()'))
