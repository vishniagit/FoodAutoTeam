"""Launch plan, milestones, budget evidence and review snapshots."""

from alembic import op
import sqlalchemy as sa

revision = 'ak3a1b2c3d4e'
down_revision = 'pp1a1b2c3d4e'
branch_labels = depends_on = None


def upgrade():
    op.create_table('assortment_launch_plans',
        sa.Column('decision_id', sa.String(), nullable=False),
        sa.Column('idea_id', sa.String(), nullable=False),
        sa.Column('idea_version', sa.Integer(), nullable=False),
        sa.Column('launched_on', sa.Date(), nullable=True),
        sa.Column('dossier_id', sa.String(), nullable=True),
        sa.Column('forecast', sa.JSON(), nullable=False),
        sa.Column('estimate', sa.JSON(), nullable=False),
        sa.Column('estimate_version', sa.Integer(), nullable=False),
        sa.Column('confirmed_by', sa.String(), nullable=True),
        sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['decision_id'], ['assortment_decisions.id']),
        sa.ForeignKeyConstraint(['dossier_id'], ['development_dossiers.id']),
        sa.ForeignKeyConstraint(['idea_id'], ['ideas.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'decision_id')
    )
    op.create_index(op.f('ix_assortment_launch_plans_dossier_id'), 'assortment_launch_plans', ['dossier_id'], unique=False)
    op.create_index(op.f('ix_assortment_launch_plans_idea_id'), 'assortment_launch_plans', ['idea_id'], unique=False)
    op.create_index(op.f('ix_assortment_launch_plans_tenant_id'), 'assortment_launch_plans', ['tenant_id'], unique=False)
    op.create_table('assortment_launch_milestones',
        sa.Column('plan_id', sa.String(), nullable=False),
        sa.Column('kind', sa.String(length=40), nullable=False),
        sa.Column('role', sa.String(length=40), nullable=False),
        sa.Column('assignee_id', sa.String(), nullable=True),
        sa.Column('due_on', sa.Date(), nullable=True),
        sa.Column('reason', sa.String(length=2000), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('task_id', sa.String(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['assignee_id'], ['employees.id']),
        sa.ForeignKeyConstraint(['plan_id'], ['assortment_launch_plans.id']),
        sa.ForeignKeyConstraint(['task_id'], ['tasks.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'plan_id', 'kind')
    )
    op.create_index(op.f('ix_assortment_launch_milestones_tenant_id'), 'assortment_launch_milestones', ['tenant_id'], unique=False)
    op.create_table('assortment_launch_expenses',
        sa.Column('plan_id', sa.String(), nullable=False),
        sa.Column('article', sa.String(length=30), nullable=False),
        sa.Column('source_id', sa.String(), nullable=False),
        sa.Column('order_id', sa.String(), nullable=True),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['order_id'], ['purchase_orders.id']),
        sa.ForeignKeyConstraint(['plan_id'], ['assortment_launch_plans.id']),
        sa.ForeignKeyConstraint(['source_id'], ['opex_entries.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'source_id')
    )
    op.create_index(op.f('ix_assortment_launch_expenses_plan_id'), 'assortment_launch_expenses', ['plan_id'], unique=False)
    op.create_index(op.f('ix_assortment_launch_expenses_tenant_id'), 'assortment_launch_expenses', ['tenant_id'], unique=False)
    op.create_table('assortment_launch_overages',
        sa.Column('plan_id', sa.String(), nullable=False),
        sa.Column('estimate_version', sa.Integer(), nullable=False),
        sa.Column('fingerprint', sa.String(length=64), nullable=False),
        sa.Column('amount', sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['plan_id'], ['assortment_launch_plans.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_assortment_launch_overages_plan_id'), 'assortment_launch_overages', ['plan_id'], unique=False)
    op.create_index(op.f('ix_assortment_launch_overages_tenant_id'), 'assortment_launch_overages', ['tenant_id'], unique=False)
    op.create_table('assortment_launch_reviews',
        sa.Column('plan_id', sa.String(), nullable=False),
        sa.Column('days', sa.Integer(), nullable=False),
        sa.Column('fingerprint', sa.String(length=64), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('author', sa.String(length=200), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['plan_id'], ['assortment_launch_plans.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'plan_id', 'days', 'fingerprint')
    )
    op.create_index(op.f('ix_assortment_launch_reviews_tenant_id'), 'assortment_launch_reviews', ['tenant_id'], unique=False)

    dialect = op.get_context().dialect.name
    if dialect == 'postgresql':
        op.execute("CREATE FUNCTION ak3_launch_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ "
                   "BEGIN RAISE EXCEPTION 'Launch evidence is append-only'; END; $$")
        for table in ('assortment_launch_reviews', 'assortment_launch_overages'):
            op.execute(f'CREATE TRIGGER ak3_launch_immutable BEFORE UPDATE OR DELETE ON {table} '
                       'FOR EACH ROW EXECUTE FUNCTION ak3_launch_immutable()')
    elif dialect == 'sqlite':
        for table in ('assortment_launch_reviews', 'assortment_launch_overages'):
            for action in ('update', 'delete'):
                op.execute(f'CREATE TRIGGER {table}_no_{action} BEFORE {action.upper()} ON {table} '
                           "BEGIN SELECT RAISE(ABORT, 'Launch evidence is append-only'); END")


def downgrade():
    op.drop_table('assortment_launch_reviews')
    op.drop_table('assortment_launch_overages')
    op.drop_table('assortment_launch_expenses')
    op.drop_table('assortment_launch_milestones')
    op.drop_table('assortment_launch_plans')
    if op.get_context().dialect.name == 'postgresql':
        op.execute('DROP FUNCTION ak3_launch_immutable()')
