"""Operating autopilot: policies, exact economics, durable actions and evidence."""
from alembic import op
import sqlalchemy as sa

revision = 'b2f8e0d6c5a4'
down_revision = 'a1e7d9c5b4f3'
branch_labels = depends_on = None

TABLES = ('autopilot_controls', 'autopilot_policies', 'autopilot_economics',
          'autopilot_actions', 'autopilot_evidence', 'autopilot_finance_entries')


def entity(name, *columns, constraints=()):
    op.create_table(name, sa.Column('id', sa.String(), primary_key=True),
                    sa.Column('tenant_id', sa.String(), nullable=False),
                    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
                    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
                    *columns, *constraints)
    op.create_index('ix_' + name + '_tenant_id', name, ['tenant_id'])


def column(name, kind, nullable=False):
    return sa.Column(name, kind, nullable=nullable)


def upgrade():
    c = column
    entity('autopilot_controls', c('paused', sa.Boolean()), c('daily_budget', sa.Numeric(18, 2)), c('version', sa.Integer()),
           constraints=(sa.UniqueConstraint('tenant_id'),))
    entity('autopilot_policies', c('kind', sa.String(30)), c('provider', sa.String(10)),
           c('mode', sa.String(20)), c('settings', sa.JSON()), c('creator', sa.String(200)),
           c('actor_roles', sa.JSON()), c('version', sa.Integer()), c('configuration_version', sa.Integer()),
           c('observed_since', sa.DateTime(timezone=True)), c('observation_days', sa.JSON()), c('cursor', sa.String(100)),
           c('next_run_at', sa.DateTime(timezone=True), True), c('last_run_at', sa.DateTime(timezone=True), True),
           c('last_result', sa.JSON()), constraints=(sa.UniqueConstraint('tenant_id', 'kind', 'provider'),))
    entity('autopilot_economics', c('sku_id', sa.String()), c('provider', sa.String(10)),
           *(c(k, sa.Numeric(18, 2)) for k in ('unit_cost', 'logistics', 'storage')),
           *(c(k, sa.Numeric(8, 4)) for k in ('fees_pct', 'ads_pct', 'returns_pct', 'tax_pct')),
           c('valid_from', sa.Date()), c('valid_until', sa.Date()), c('source_ref', sa.String(1000)),
           c('confirmed_by', sa.String(200)), c('version', sa.Integer()),
           constraints=(sa.UniqueConstraint('tenant_id', 'sku_id', 'provider'),))
    entity('autopilot_actions', c('policy_id', sa.String()), c('policy_version', sa.Integer()),
           c('kind', sa.String(30)), c('provider', sa.String(10)), c('target_ref', sa.String(300)),
           c('sku_id', sa.String(), True), c('account_id', sa.String(), True), c('title', sa.String(300)),
           c('status', sa.String(30)), c('reason', sa.String(100)), c('source_hash', sa.String(64)),
           c('source_snapshot', sa.JSON()), c('payload', sa.JSON()), c('result', sa.JSON()),
           c('request_key', sa.String(120)), c('approved_by', sa.String(200), True),
           c('version', sa.Integer()), c('reserved_amount', sa.Numeric(18, 2)), c('reserved_on', sa.Date(), True),
           c('attempts', sa.Integer()), c('lease_token', sa.String(36), True),
           c('lease_until', sa.DateTime(timezone=True), True), c('next_attempt_at', sa.DateTime(timezone=True)),
           c('external_id', sa.String(200), True), c('submitted_at', sa.DateTime(timezone=True), True),
           constraints=(sa.UniqueConstraint('tenant_id', 'request_key'),))
    op.create_index('ix_autopilot_actions_due', 'autopilot_actions', ['status', 'next_attempt_at'])
    op.create_index('ix_autopilot_actions_page', 'autopilot_actions', ['tenant_id', 'created_at', 'id'])
    active = sa.text("status IN ('queued','running','verifying','uncertain')")
    op.create_index('uq_autopilot_active_target', 'autopilot_actions', ['tenant_id', 'kind', 'target_ref'],
                    unique=True, sqlite_where=active, postgresql_where=active)
    entity('autopilot_evidence', c('action_id', sa.String()), c('event', sa.String(60)),
           c('actor', sa.String(200)), c('snapshot', sa.JSON()))
    op.create_index('ix_autopilot_evidence_action', 'autopilot_evidence', ['tenant_id', 'action_id', 'created_at', 'id'])
    entity('autopilot_finance_entries', c('fact_id', sa.String()), c('fact_revision', sa.Integer()),
           c('policy_id', sa.String()), c('policy_version', sa.Integer()), c('component_key', sa.String(100)), c('account_id', sa.String()),
           c('sku_id', sa.String(), True), c('day', sa.Date()), c('article', sa.String(40)),
           c('amount', sa.Numeric(18, 2)), c('source_hash', sa.String(64)),
           constraints=(sa.UniqueConstraint('tenant_id', 'fact_id', 'fact_revision', 'policy_version', 'component_key'),))
    bind = op.get_bind()
    for table in ('autopilot_evidence', 'autopilot_finance_entries'):
        if bind.dialect.name == 'sqlite':
            for verb in ('UPDATE', 'DELETE'):
                op.execute(f"CREATE TRIGGER {table}_no_{verb.lower()} BEFORE {verb} ON {table} BEGIN SELECT RAISE(ABORT,'Autopilot evidence is append-only'); END")
        else:
            op.execute(f"CREATE FUNCTION guard_{table}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Autopilot evidence is append-only'; END $$")
            op.execute(f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_{table}()')


def downgrade():
    bind = op.get_bind()
    if any(bind.execute(sa.text('SELECT 1 FROM ' + table + ' LIMIT 1')).first() for table in TABLES):
        raise RuntimeError('Autopilot contains decisions or evidence; restore a verified backup instead')
    for table in reversed(TABLES):
        op.drop_table(table)
    if bind.dialect.name == 'postgresql':
        for table in ('autopilot_evidence', 'autopilot_finance_entries'):
            op.execute('DROP FUNCTION guard_' + table + '()')
