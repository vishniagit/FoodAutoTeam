"""Opt-in scoped weekly policy and immutable manual quality evidence."""
from alembic import op
import sqlalchemy as sa

revision='b618cd430f27'
down_revision='a947dc129e31'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('forecast_quality_policies',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('sku_id',sa.String(),nullable=False),sa.Column('scope_hash',sa.String(64),nullable=False),sa.Column('scope',sa.JSON(),nullable=False),
        sa.Column('enabled',sa.Boolean(),nullable=False),sa.Column('threshold_pct',sa.Numeric(12,4),nullable=False),
        sa.Column('min_samples',sa.Integer(),nullable=False),sa.Column('source_note',sa.String(500),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
        sa.UniqueConstraint('tenant_id','sku_id','scope_hash',name='uq_forecast_quality_policy_scope'))
    op.create_index('ix_forecast_quality_policies_tenant_id','forecast_quality_policies',['tenant_id'])
    op.create_table('forecast_quality_evidence',
        sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),sa.Column('sku_id',sa.String(),nullable=False),
        sa.Column('scope_hash',sa.String(64),nullable=False),sa.Column('scope',sa.JSON(),nullable=False),sa.Column('basis',sa.String(40),nullable=False),
        sa.Column('week_start',sa.Date(),nullable=False),sa.Column('policy_version',sa.Integer(),nullable=False),sa.Column('actor',sa.String(200),nullable=False),
        sa.Column('idempotency_key',sa.String(100),nullable=False),sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('source_hash',sa.String(64),nullable=False),sa.Column('preview_hash',sa.String(64),nullable=False),
        sa.Column('snapshot',sa.JSON(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','actor','idempotency_key',name='uq_forecast_quality_evidence_key'))
    op.create_index('ix_forecast_quality_evidence_tenant_id','forecast_quality_evidence',['tenant_id'])
    op.create_index('ix_forecast_quality_history','forecast_quality_evidence',['tenant_id','sku_id','scope_hash','created_at','id'])
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for verb in ('UPDATE','DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER forecast_quality_evidence_no_{verb.lower()} BEFORE {verb} ON forecast_quality_evidence BEGIN SELECT RAISE(ABORT,'forecast quality evidence is append-only'); END"))
    else:
        connection.execute(sa.text("CREATE FUNCTION reject_forecast_quality_evidence_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'forecast quality evidence is append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER forecast_quality_evidence_immutable BEFORE UPDATE OR DELETE ON forecast_quality_evidence FOR EACH ROW EXECUTE FUNCTION reject_forecast_quality_evidence_mutation()'))


def downgrade():
    connection=op.get_bind()
    if connection.dialect.name=='postgresql':connection.execute(sa.text('LOCK TABLE forecast_quality_policies,forecast_quality_evidence IN ACCESS EXCLUSIVE MODE'))
    else:connection.execute(sa.text('UPDATE tasks SET id=id WHERE 0=1'))
    if any(connection.scalar(sa.text(f'SELECT COUNT(*) FROM {table}')) for table in ('forecast_quality_policies','forecast_quality_evidence')):
        raise RuntimeError('Cannot downgrade configured forecast quality or saved evidence; restore a verified backup')
    if connection.dialect.name=='sqlite':
        for verb in ('update','delete'):connection.execute(sa.text(f'DROP TRIGGER forecast_quality_evidence_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER forecast_quality_evidence_immutable ON forecast_quality_evidence'))
        connection.execute(sa.text('DROP FUNCTION reject_forecast_quality_evidence_mutation()'))
    op.drop_table('forecast_quality_evidence');op.drop_table('forecast_quality_policies')
