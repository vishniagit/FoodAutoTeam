"""Explicit auto schedule and immutable weekly delivery references."""
from alembic import op
import sqlalchemy as sa

revision='d29483be7160'
down_revision='b618cd430f27'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('forecast_quality_jobs',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('sku_id',sa.String(),nullable=False),sa.Column('scope_hash',sa.String(64),nullable=False),sa.Column('manual_policy_id',sa.String(),nullable=False),
        sa.Column('auto_enabled',sa.Boolean(),nullable=False),sa.Column('weekday',sa.Integer(),nullable=False),sa.Column('minute',sa.Integer(),nullable=False),
        sa.Column('configured_timezone',sa.String(100),nullable=False),sa.Column('calendar_version',sa.Integer(),nullable=True),
        sa.Column('source_note',sa.String(500),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('last_attempt_at',sa.DateTime(timezone=True),nullable=True),
        sa.UniqueConstraint('tenant_id','sku_id','scope_hash',name='uq_forecast_quality_job_scope'))
    op.create_index('ix_forecast_quality_jobs_tenant_id','forecast_quality_jobs',['tenant_id'])
    op.create_index('ix_forecast_quality_job_due','forecast_quality_jobs',['auto_enabled','last_attempt_at','id'])
    op.create_table('forecast_quality_job_deliveries',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),sa.Column('sku_id',sa.String(),nullable=False),
        sa.Column('scope_hash',sa.String(64),nullable=False),sa.Column('week_start',sa.Date(),nullable=False),sa.Column('job_id',sa.String(),nullable=False),
        sa.Column('job_version',sa.Integer(),nullable=False),sa.Column('policy_version',sa.Integer(),nullable=False),
        sa.Column('evidence_id',sa.String(),nullable=False),sa.Column('notification_id',sa.String(),nullable=False),sa.Column('source_hash',sa.String(64),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','sku_id','scope_hash','week_start',name='uq_forecast_quality_job_week'))
    op.create_index('ix_forecast_quality_job_deliveries_tenant_id','forecast_quality_job_deliveries',['tenant_id'])
    op.create_index('ix_forecast_quality_job_delivery_history','forecast_quality_job_deliveries',['tenant_id','sku_id','scope_hash','created_at','id'])
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER forecast_quality_job_deliveries_no_{verb.lower()} BEFORE {verb} ON forecast_quality_job_deliveries BEGIN SELECT RAISE(ABORT,'weekly job delivery is append-only'); END"))
    else:
        connection.execute(sa.text("CREATE FUNCTION reject_weekly_quality_job_delivery_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'weekly job delivery is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER forecast_quality_job_deliveries_immutable BEFORE UPDATE OR DELETE ON forecast_quality_job_deliveries FOR EACH ROW EXECUTE FUNCTION reject_weekly_quality_job_delivery_mutation()'))


def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE forecast_quality_jobs,forecast_quality_job_deliveries IN ACCESS EXCLUSIVE MODE'))
    else:connection.execute(sa.text('UPDATE tasks SET id=id WHERE 0=1'))
    if any(connection.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')) for table in ('forecast_quality_jobs','forecast_quality_job_deliveries')):
        raise RuntimeError('Cannot downgrade configured weekly jobs or saved deliveries; restore a verified backup')
    if connection.dialect.name=='sqlite':
        for verb in ('update','delete'):connection.execute(sa.text(f'DROP TRIGGER forecast_quality_job_deliveries_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER forecast_quality_job_deliveries_immutable ON forecast_quality_job_deliveries'))
        connection.execute(sa.text('DROP FUNCTION reject_weekly_quality_job_delivery_mutation()'))
    op.drop_table('forecast_quality_job_deliveries');op.drop_table('forecast_quality_jobs')
