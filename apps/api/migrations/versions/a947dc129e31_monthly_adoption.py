"""v42 immutable monthly manual surveys and adoption reports."""
from alembic import op
import sqlalchemy as sa

revision='a947dc129e31'
down_revision='5f19a642b830'
branch_labels=None
depends_on=None
TABLES=('monthly_survey_evidence','monthly_adoption_reports')


def upgrade():
    op.create_table('monthly_survey_evidence',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('actor',sa.String(200),nullable=False),sa.Column('role',sa.String(50),nullable=False),
        sa.Column('business_month',sa.Date(),nullable=False),sa.Column('timezone',sa.String(100),nullable=False),
        sa.Column('calendar_version',sa.Integer(),nullable=True),sa.Column('revision',sa.Integer(),nullable=False),
        sa.Column('previous_hash',sa.String(64),nullable=True),sa.Column('evidence_hash',sa.String(64),nullable=False),
        sa.Column('request_hash',sa.String(64),nullable=False),sa.Column('idempotency_key',sa.String(100),nullable=False),
        sa.Column('evidence',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','actor','role','business_month','revision',name='uq_monthly_survey_revision'),
        sa.UniqueConstraint('tenant_id','actor','idempotency_key',name='uq_monthly_survey_key'))
    op.create_index('ix_monthly_survey_evidence_tenant_id','monthly_survey_evidence',['tenant_id'])
    op.create_index('ix_monthly_survey_history','monthly_survey_evidence',['tenant_id','actor','role','business_month','created_at','id'])
    op.create_index('ix_monthly_survey_month','monthly_survey_evidence',['tenant_id','business_month','created_at','id'])
    op.create_table('monthly_adoption_reports',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('actor',sa.String(200),nullable=False),sa.Column('business_month',sa.Date(),nullable=False),
        sa.Column('timezone',sa.String(100),nullable=False),sa.Column('idempotency_key',sa.String(100),nullable=False),
        sa.Column('request_hash',sa.String(64),nullable=False),sa.Column('source_hash',sa.String(64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('source_versions',sa.JSON(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','idempotency_key',name='uq_monthly_report_key'))
    op.create_index('ix_monthly_adoption_reports_tenant_id','monthly_adoption_reports',['tenant_id'])
    op.create_index('ix_monthly_report_history','monthly_adoption_reports',['tenant_id','created_at','id'])
    op.create_index('ix_monthly_report_month','monthly_adoption_reports',['tenant_id','business_month','created_at','id'])
    connection=op.get_bind()
    for table in TABLES:
        if connection.dialect.name=='sqlite':
            for verb in ('UPDATE','DELETE'):
                connection.execute(sa.text(f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'monthly evidence is append-only'); END"))
        else:
            connection.execute(sa.text(f"CREATE FUNCTION reject_{table}_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'monthly evidence is append-only'; END $$"))
            connection.execute(sa.text(f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_{table}_mutation()'))


def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE monthly_survey_evidence,monthly_adoption_reports IN ACCESS EXCLUSIVE MODE'))
    else:connection.execute(sa.text('UPDATE tasks SET id=id WHERE 0=1'))
    if any(connection.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')) for table in TABLES):
        raise RuntimeError('Cannot downgrade saved monthly surveys or reports; restore a verified backup')
    for table in reversed(TABLES):
        if connection.dialect.name=='sqlite':
            for verb in ('update','delete'):connection.execute(sa.text(f'DROP TRIGGER {table}_no_{verb}'))
        else:
            connection.execute(sa.text(f'DROP TRIGGER {table}_immutable ON {table}'))
            connection.execute(sa.text(f'DROP FUNCTION reject_{table}_mutation()'))
        op.drop_table(table)
