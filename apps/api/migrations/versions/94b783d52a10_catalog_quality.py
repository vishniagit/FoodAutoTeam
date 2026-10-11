"""v35 immutable manual catalog quality points."""
from alembic import op
import sqlalchemy as sa
revision='94b783d52a10'
down_revision='81d642b8f2a1'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('catalog_quality_snapshots',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('business_date',sa.Date(),nullable=False),sa.Column('week_start',sa.Date(),nullable=False),
        sa.Column('timezone',sa.String(40),nullable=False),sa.Column('source_hash',sa.String(64),nullable=False),
        sa.Column('cohort_hash',sa.String(64),nullable=False),sa.Column('algorithm',sa.String(60),nullable=False),
        sa.Column('state',sa.String(40),nullable=False),sa.Column('point',sa.JSON(),nullable=False),
        sa.Column('source_summary',sa.JSON(),nullable=False),sa.Column('actor',sa.String(200),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','business_date','algorithm','source_hash',name='uq_catalog_quality_point'))
    op.create_index('ix_catalog_quality_snapshots_tenant_id','catalog_quality_snapshots',['tenant_id'])
    op.create_index('ix_catalog_quality_history','catalog_quality_snapshots',['tenant_id','created_at','id'])
    op.create_index('ix_catalog_quality_weeks','catalog_quality_snapshots',['tenant_id','week_start','created_at','id'])
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER catalog_quality_no_{verb.lower()} BEFORE {verb} ON catalog_quality_snapshots BEGIN SELECT RAISE(ABORT, 'catalog quality points are append-only'); END"))
    else:
        connection.execute(sa.text("CREATE FUNCTION reject_catalog_quality_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'catalog quality points are append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER catalog_quality_immutable BEFORE UPDATE OR DELETE ON catalog_quality_snapshots FOR EACH ROW EXECUTE FUNCTION reject_catalog_quality_mutation()'))


def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':
        connection.execute(sa.text('LOCK TABLE catalog_quality_snapshots IN ACCESS EXCLUSIVE MODE'))
    else:
        connection.execute(sa.text('UPDATE skus SET id=id WHERE 0=1'))
    if connection.scalar(sa.text('SELECT COUNT(*) FROM catalog_quality_snapshots')):
        raise RuntimeError('Cannot downgrade saved v35 quality points; restore a verified backup')
    if connection.dialect.name=='sqlite':
        for verb in ('update','delete'):connection.execute(sa.text(f'DROP TRIGGER catalog_quality_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER catalog_quality_immutable ON catalog_quality_snapshots'))
        connection.execute(sa.text('DROP FUNCTION reject_catalog_quality_mutation()'))
    op.drop_table('catalog_quality_snapshots')
