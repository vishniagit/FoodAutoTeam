"""P9: materialized SKU/day facts, reports, dashboards and delivery claims."""
from alembic import op
import sqlalchemy as sa
from apps.api.migrations.versions.a3e7c9f1b5d8_ai_tables import create, s, i, j, dt, fk

revision = 'b4f8d0a2c6e9'
down_revision = 'a3e7c9f1b5d8'
branch_labels = depends_on = None


def upgrade():
    metrics = ('revenue', 'units', 'orders', 'orders_units', 'returns', 'returns_amount', 'commission',
               'logistics', 'storage', 'acquiring', 'ads', 'other_mp_costs', 'cogs', 'profit_known', 'revenue_operational')
    create('fact_sku_day', sa.Column('day', sa.Date(), nullable=False), s('provider',10), s('account_id'),
        s('sku_id',nullable=True), s('offer',120), s('grain',20), sa.Column('complete_mask',sa.BigInteger(),nullable=False),
        j('completeness'), j('source'), *[sa.Column(key,sa.Numeric(24,6),nullable=True) for key in metrics],
        sa.UniqueConstraint('tenant_id','day','account_id','offer',name='uq_fact_sku_day_grain'))
    for label, fields in [('day',['tenant_id','day']), ('provider_day',['tenant_id','provider','day']), ('sku_day',['tenant_id','sku_id','day'])]:
        op.create_index('ix_fact_tenant_'+label,'fact_sku_day',fields)
    for name, content in [('saved_reports_v3',[j('query'),s('kind',20)]), ('dashboards_v3',[j('widgets')])]:
        create(name,s('name',200),s('owner',200),j('acl'),*content,i('version'),dt('deleted_at',True))
    create('report_schedules_v3',fk('report_id','saved_reports_v3'),sa.Column('enabled',sa.Boolean(),nullable=False),
        j('settings'),j('authority'),dt('starts_at'),i('version'),sa.UniqueConstraint('tenant_id','report_id',name='uq_report_schedule'))
    create('report_deliveries_v3',fk('report_id','saved_reports_v3'),sa.Column('occurrence',sa.Date(),nullable=False),
        s('target',64),s('status',20),s('error',64,True),sa.UniqueConstraint('tenant_id','report_id','occurrence','target',name='uq_report_delivery_slot'))


def downgrade():
    for name in ('saved_reports_v3','dashboards_v3','report_deliveries_v3'):
        if op.get_bind().execute(sa.text('SELECT 1 FROM '+name+' LIMIT 1')).first():
            raise RuntimeError('Export reports, dashboards and delivery journal before downgrade')
    for name in ('report_deliveries_v3','report_schedules_v3','dashboards_v3','saved_reports_v3','fact_sku_day'):
        op.drop_table(name)
