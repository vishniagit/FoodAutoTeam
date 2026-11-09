"""Manual source review, append-only changes and independent approved plan/forecast."""
from alembic import op
import sqlalchemy as sa

revision='u7e1a3c6f8d5'
down_revision='t6d0f2b5e7c4'
branch_labels=depends_on=None


def upgrade():
    with op.batch_alter_table('pnl_months') as batch:
        batch.add_column(sa.Column('forecast_version',sa.Integer(),nullable=False,server_default='0'))
    with op.batch_alter_table('pnl_manual_lines') as batch:
        batch.add_column(sa.Column('source_proof',sa.String(64),nullable=True))
    for name,extra,constraint in [
        ('pnl_changes',[sa.Column('version',sa.Integer(),nullable=False),sa.Column('changes',sa.JSON(),nullable=False)],
         sa.UniqueConstraint('tenant_id','month_id','version',name='uq_pnl_change_version')),
        ('pnl_plan_revisions',[sa.Column('kind',sa.String(20),nullable=False),sa.Column('version',sa.Integer(),nullable=False),
         sa.Column('lines',sa.JSON(),nullable=False),sa.Column('reason',sa.String(1000),nullable=False),sa.Column('source_proof',sa.String(64),nullable=True)],
         sa.UniqueConstraint('tenant_id','month_id','kind','version',name='uq_pnl_plan_revision')),
    ]:
        op.create_table(name,sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),
            sa.Column('month_id',sa.String(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
            sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.Column('created_by',sa.String(200),nullable=False),*extra,constraint)
        op.create_index('ix_'+name+'_tenant_id',name,['tenant_id'])
        if op.get_bind().dialect.name=='sqlite':
            for verb in ('UPDATE','DELETE'):
                op.execute(f"CREATE TRIGGER {name}_no_{verb.lower()} BEFORE {verb} ON {name} BEGIN SELECT RAISE(ABORT, 'P&L history is append-only'); END")
        else:
            op.execute(f'CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION reject_pnl_revision_mutation()')


def downgrade():
    conn=op.get_bind()
    if conn.scalar(sa.text('SELECT COUNT(*) FROM pnl_changes')) or conn.scalar(sa.text('SELECT COUNT(*) FROM pnl_plan_revisions')):
        raise RuntimeError('Export saved P&L changes, plans and forecasts before downgrade')
    op.drop_table('pnl_plan_revisions');op.drop_table('pnl_changes')
    with op.batch_alter_table('pnl_manual_lines') as batch:batch.drop_column('source_proof')
    with op.batch_alter_table('pnl_months') as batch:batch.drop_column('forecast_version')
