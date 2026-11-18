"""M19 marketing calendar, expense associations and short links."""
from alembic import op
import sqlalchemy as sa

revision = "b19a1b2c3d4e"
down_revision = "a16a1b2c3d4e"
branch_labels = depends_on = None


def upgrade():
    op.create_table('marketing_creators',
        sa.Column('name', sa.String(length=300), nullable=False),
        sa.Column('platform', sa.String(length=20), nullable=False),
        sa.Column('url', sa.String(length=1000), nullable=False),
        sa.Column('audience', sa.Integer(), nullable=True),
        sa.Column('contact', sa.String(length=500), nullable=False),
        sa.Column('note', sa.String(length=4000), nullable=False),
        sa.Column('aliases', sa.JSON(), nullable=False),
        sa.Column('archived', sa.Boolean(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'name', 'platform', name='uq_marketing_creator')
    )
    op.create_index(op.f('ix_marketing_creators_tenant_id'), 'marketing_creators', ['tenant_id'], unique=False)
    op.create_table('marketing_daily_runs',
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint('tenant_id')
    )
    op.create_table('marketing_placements',
        sa.Column('creator_id', sa.String(), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('format', sa.String(length=20), nullable=False),
        sa.Column('planned_on', sa.Date(), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('planned_cost', sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column('erid', sa.String(length=200), nullable=True),
        sa.Column('reach', sa.Integer(), nullable=True),
        sa.Column('views', sa.Integer(), nullable=True),
        sa.Column('note', sa.String(length=4000), nullable=False),
        sa.Column('created_by', sa.String(length=200), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('source_expense_id', sa.String(), nullable=True),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['creator_id'], ['marketing_creators.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'source_expense_id', name='uq_marketing_import_source')
    )
    op.create_index('ix_marketing_placement_plan', 'marketing_placements', ['tenant_id', 'planned_on'], unique=False)
    op.create_index(op.f('ix_marketing_placements_tenant_id'), 'marketing_placements', ['tenant_id'], unique=False)
    op.create_table('marketing_dismissals',
        sa.Column('opex_entry_id', sa.String(), nullable=False),
        sa.Column('placement_id', sa.String(), nullable=False),
        sa.ForeignKeyConstraint(['placement_id'], ['marketing_placements.id']),
        sa.PrimaryKeyConstraint('opex_entry_id', 'placement_id')
    )
    op.create_table('marketing_expense_links',
        sa.Column('opex_entry_id', sa.String(), nullable=False),
        sa.Column('placement_id', sa.String(), nullable=False),
        sa.Column('amount_share', sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column('matched_by', sa.String(length=20), nullable=False),
        sa.Column('created_by', sa.String(length=200), nullable=False),
        sa.CheckConstraint('amount_share > 0', name='ck_marketing_expense_share'),
        sa.ForeignKeyConstraint(['placement_id'], ['marketing_placements.id']),
        sa.PrimaryKeyConstraint('opex_entry_id', 'placement_id')
    )
    op.create_index('ix_marketing_expense_placement', 'marketing_expense_links', ['placement_id'], unique=False)
    op.create_table('marketing_placement_items',
        sa.Column('placement_id', sa.String(), nullable=False),
        sa.Column('sku_id', sa.String(), nullable=False),
        sa.Column('providers', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(['placement_id'], ['marketing_placements.id']),
        sa.PrimaryKeyConstraint('placement_id', 'sku_id')
    )
    op.create_table('short_links',
        sa.Column('code', sa.String(length=8), nullable=False),
        sa.Column('provider', sa.String(length=10), nullable=False),
        sa.Column('sku_id', sa.String(), nullable=False),
        sa.Column('external_sku', sa.String(length=120), nullable=False),
        sa.Column('target_url', sa.String(length=500), nullable=False),
        sa.Column('placement_id', sa.String(), nullable=True),
        sa.Column('label', sa.String(length=300), nullable=False),
        sa.Column('auto', sa.Boolean(), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('deactivated_by_user', sa.Boolean(), nullable=False),
        sa.Column('created_by', sa.String(length=200), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['placement_id'], ['marketing_placements.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code', name='uq_short_link_code')
    )
    op.create_index('ix_short_link_placement', 'short_links', ['placement_id'], unique=False)
    op.create_index(op.f('ix_short_links_tenant_id'), 'short_links', ['tenant_id'], unique=False)
    op.create_index('uq_short_link_auto_catalog', 'short_links', ['tenant_id', 'provider', 'sku_id'], unique=True, sqlite_where=sa.text('placement_id IS NULL AND auto'), postgresql_where=sa.text('placement_id IS NULL AND auto'))
    op.create_index('uq_short_link_auto_placement', 'short_links', ['tenant_id', 'placement_id', 'provider', 'sku_id'], unique=True, sqlite_where=sa.text('placement_id IS NOT NULL AND auto'), postgresql_where=sa.text('placement_id IS NOT NULL AND auto'))
    op.create_table('short_link_clicks',
        sa.Column('link_id', sa.String(), nullable=False),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('referrer_host', sa.String(length=253), nullable=True),
        sa.Column('device', sa.String(length=10), nullable=False),
        sa.Column('visitor_hash', sa.String(length=64), nullable=False),
        sa.Column('is_bot', sa.Boolean(), nullable=False),
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['link_id'], ['short_links.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_short_click_day', 'short_link_clicks', ['day'], unique=False)
    op.create_index('ix_short_click_link_day', 'short_link_clicks', ['link_id', 'day'], unique=False)
    op.create_index(op.f('ix_short_link_clicks_tenant_id'), 'short_link_clicks', ['tenant_id'], unique=False)
    op.create_table('short_link_days',
        sa.Column('link_id', sa.String(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('clicks', sa.Integer(), nullable=False),
        sa.Column('unique_visitors', sa.Integer(), nullable=False),
        sa.Column('bot_clicks', sa.Integer(), nullable=False),
        sa.Column('last_click_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['link_id'], ['short_links.id']),
        sa.PrimaryKeyConstraint('link_id', 'day')
    )


    # Attach/import holds the journal row lock. Guard subsequent journal edits,
    # including source refreshes that do not pass through the marketing API.
    if op.get_context().dialect.name == 'postgresql':
        op.execute("""
            CREATE FUNCTION check_marketing_expense_shares() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF NEW.amount < COALESCE((SELECT SUM(amount_share) FROM marketing_expense_links
                                          WHERE opex_entry_id = OLD.id), 0) THEN
                    RAISE EXCEPTION 'marketing expense shares exceed the journal amount' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END $$
        """)
        op.execute("""
            CREATE TRIGGER check_marketing_expense_shares BEFORE UPDATE OF amount ON opex_entries
            FOR EACH ROW WHEN (NEW.amount < OLD.amount) EXECUTE FUNCTION check_marketing_expense_shares()
        """)
    elif op.get_context().dialect.name == 'sqlite':
        op.execute("""
            CREATE TRIGGER check_marketing_expense_shares BEFORE UPDATE OF amount ON opex_entries
            FOR EACH ROW WHEN NEW.amount < OLD.amount AND NEW.amount < (
                SELECT ROUND(SUM(amount_share), 2) FROM marketing_expense_links WHERE opex_entry_id = OLD.id
            )
            BEGIN SELECT RAISE(ABORT, 'marketing expense shares exceed the journal amount'); END
        """)


def downgrade():
    if op.get_context().dialect.name == 'postgresql':
        op.execute('DROP TRIGGER check_marketing_expense_shares ON opex_entries')
        op.execute('DROP FUNCTION check_marketing_expense_shares()')
    elif op.get_context().dialect.name == 'sqlite':
        op.execute('DROP TRIGGER check_marketing_expense_shares')
    op.drop_table('short_link_days')
    op.drop_index(op.f('ix_short_link_clicks_tenant_id'), table_name='short_link_clicks')
    op.drop_index('ix_short_click_link_day', table_name='short_link_clicks')
    op.drop_index('ix_short_click_day', table_name='short_link_clicks')
    op.drop_table('short_link_clicks')
    op.drop_index('uq_short_link_auto_placement', table_name='short_links', sqlite_where=sa.text('placement_id IS NOT NULL AND auto'), postgresql_where=sa.text('placement_id IS NOT NULL AND auto'))
    op.drop_index('uq_short_link_auto_catalog', table_name='short_links', sqlite_where=sa.text('placement_id IS NULL AND auto'), postgresql_where=sa.text('placement_id IS NULL AND auto'))
    op.drop_index(op.f('ix_short_links_tenant_id'), table_name='short_links')
    op.drop_index('ix_short_link_placement', table_name='short_links')
    op.drop_table('short_links')
    op.drop_table('marketing_placement_items')
    op.drop_index('ix_marketing_expense_placement', table_name='marketing_expense_links')
    op.drop_table('marketing_expense_links')
    op.drop_table('marketing_dismissals')
    op.drop_index(op.f('ix_marketing_placements_tenant_id'), table_name='marketing_placements')
    op.drop_index('ix_marketing_placement_plan', table_name='marketing_placements')
    op.drop_table('marketing_placements')
    op.drop_table('marketing_daily_runs')
    op.drop_index(op.f('ix_marketing_creators_tenant_id'), table_name='marketing_creators')
    op.drop_table('marketing_creators')
