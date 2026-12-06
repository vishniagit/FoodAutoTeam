"""Tables introduced after v60 are outside earlier revision comparisons.

Current-head drift is checked separately without this filter. Older tests keep
checking every table, column and index belonging to their frozen revision.
"""
M19_TABLES = {'marketing_creators', 'marketing_placements', 'marketing_placement_items',
              'marketing_expense_links', 'marketing_dismissals', 'marketing_daily_runs',
              'short_links', 'short_link_clicks', 'short_link_days'}

AK12_TABLES = {
    'idea_committee_cases', 'assortment_committee_policies', 'assortment_material_snapshots',
    'assortment_meetings', 'assortment_meeting_members', 'assortment_agenda_items',
    'assortment_scores', 'assortment_votes', 'assortment_decisions',
    'assortment_decision_conditions', 'assortment_protocols', 'assortment_committee_commands',
}

AK3_TABLES = {'assortment_launch_plans', 'assortment_launch_milestones', 'assortment_launch_expenses',
              'assortment_launch_overages', 'assortment_launch_reviews'}

POST_V60_TABLES = {
    'platform_attention_settings',
    'marketplace_stock_days', 'marketplace_analytics_snapshots', 'marketplace_analytics_controls',
    'task_dependencies', 'task_mentions', 'task_telegram_deliveries',
    'role_policies',
    'task_approval_templates', 'task_approvals',
    'calculation_imports', 'calculation_source_rows', 'product_cost_versions', 'calculation_records',
    'cash_accounts', 'cash_categories', 'cash_imports', 'cash_rules', 'cash_recurring',
    'cash_payroll_grants', 'cash_policies', 'cash_monthly_plans', 'cash_entry_revisions',
    'sku_procurement_parameters', 'sku_procurement_parameter_history', 'local_accounts',
    'opex_entries',
    'autopilot_controls', 'autopilot_policies', 'autopilot_economics',
    'autopilot_actions', 'autopilot_evidence', 'autopilot_finance_entries',
    'marketplace_reports', 'marketplace_report_limits', 'marketplace_product_names',
    'discussion_messages', 'discussion_reads',
    'workspace_signal_rules', 'workspace_order_batches', 'workspace_product_details', 'workspace_reply_templates', 'workspace_task_schedules', 'workspace_processes', 'workspace_process_runs',
    'marketplace_accounts', 'marketplace_sync_streams', 'marketplace_sync_jobs',
    'marketplace_sync_pages', 'marketplace_offers', 'marketplace_facts',
    'marketplace_expense_imports',
    'warehouse_stock_snapshots', 'warehouse_stock_rows', 'integration_keys', 'onec_stock_attempts',
    'discovery_policies', 'discovery_searches', 'discovery_candidates',
    'saved_discoveries', 'manufacturer_profiles', 'development_dossiers',
    'lifecycle_policies', 'lifecycle_cases', 'b2b_product_tracks', 'b2b_product_evidence',
    # These revisions create tables through a loop, outside the literal-call scanner.
    'pnl_changes', 'pnl_plan_revisions',
    'group_chats', 'group_chat_events', 'group_chat_files', 'group_chat_members',
    'group_chat_message_files', 'group_chat_messages', 'group_chat_reads',
    'group_chat_revisions', 'group_chat_task_origins',
    # Linked financial source tables are also created through a dictionary loop.
    'finance_linked_sources', 'finance_source_jobs', 'finance_source_runs',
    'finance_source_applications', 'finance_source_items',
    'pnl_validation_runs', 'marketplace_normalization_runs', 'onec_stock_settings',
    # New platform (platform.slimteam.ru) tables, some created through helper loops.
    'platform_user_prefs', 'platform_login_attempts', 'mp_actions', 'mp_action_lanes', 'mp_categories',
    'mp_attributes', 'mp_attribute_values', 'ai_tables', 'ai_table_columns', 'ai_table_rows', 'ai_table_views',
    'ai_cell_runs', 'ai_table_cell_history', 'fact_sku_day', 'saved_reports_v3', 'dashboards_v3',
    'report_schedules_v3', 'report_deliveries_v3', 'report_questions_v3', 'unit_article_links', 'ff_norms',
    'idea_research_runs',  # IR23 market research of an idea
    'ai_table_source_views',  # T24
    'supplier_research_briefs',
    'supplier_research_runs',
    'supplier_research_sources',
    'supplier_candidate_evidence',
    'supplier_research_shortlists',
    'supplier_idea_rfqs', 'supplier_idea_rfq_events', 'supplier_offer_versions',
    'supplier_selection_decisions', 'supplier_sample_sourcing', 'supplier_selection_commands',
}

FIRST_POST_V60 = 'd5b0a2f83c71'


def _created_after_v60():
    """Literal op.create_table names in revisions from FIRST_POST_V60 onwards.

    Keeps new migrations out of frozen comparisons without editing this file;
    tables created through helpers stay in POST_V60_TABLES above.
    """
    import re
    from pathlib import Path
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root/'alembic.ini')); config.set_main_option('script_location', str(root/'apps'/'api'/'migrations'))
    scripts = ScriptDirectory.from_config(config)
    names = set()
    for revision in scripts.walk_revisions():
        ancestry = {r.revision for r in scripts.iterate_revisions(revision.revision, 'base')}
        if FIRST_POST_V60 in ancestry:
            names |= set(re.findall(r"create_table\(\s*['\"]([a-z0-9_]+)", Path(revision.path).read_text(encoding='utf-8')))
    return names


MS3_TABLES = {'marketplace_ad_clusters', 'marketplace_search_queries'}
EXT1_TABLES = {
    'external_read_tokens', 'external_webhooks', 'external_webhook_deliveries',
    'external_webhook_attempts', 'external_push_devices', 'external_push_preferences', 'external_push_receipts',
}


POST_V60_TABLES = MS3_TABLES | POST_V60_TABLES | _created_after_v60() | M19_TABLES | AK12_TABLES | AK3_TABLES | EXT1_TABLES

# Tables of the new platform; frozen head-pinned comparisons ignore them.
A16_TABLES = {'marketplace_stock_days', 'marketplace_analytics_snapshots', 'marketplace_analytics_controls'}
SA_TABLES = {'api_clients', 'api_client_usage', 'site_categories', 'site_products', 'site_product_categories',
             'site_hidden_reviews', 'site_profiles', 'product_tags', 'product_tag_assignments'}
SHOP_TABLES = {'shop_products'}

PLATFORM_TABLES = {'platform_attention_settings','task_dependencies', 'task_mentions', 'task_telegram_deliveries', 'task_approval_templates', 'task_approvals', 'platform_user_prefs', 'platform_login_attempts', 'mp_actions', 'mp_action_lanes', 'mp_categories',
                   'mp_attributes', 'mp_attribute_values', 'ai_tables', 'ai_table_columns', 'ai_table_rows', 'ai_table_views',
                   'ai_cell_runs', 'ai_table_cell_history', 'fact_sku_day', 'saved_reports_v3', 'dashboards_v3',
                   'report_schedules_v3', 'report_deliveries_v3', 'platform_read_snapshots',
                   'published_media', 'workspace_task_templates', 'inventory_expected_movements',
                   'fulfillment_decisions', 'onec_stock_attempts', 'platform_read_cache', 'platform_data_versions', 'report_questions_v3',
                   'unit_article_links', 'ff_norms', 'sku_status_events', 'role_policies',
                   'saved_views', 'custom_fields', 'custom_field_values',  # release 9
                   'company_task_types', 'automations', 'automation_runs', 'automation_cursors',
                   'import_templates', 'import_mapping_contexts', 'dictionary_entries',
                   'idea_research_runs',  # IR23
                   'ai_table_source_views',  # T24 system source views
                   'supplier_research_briefs',
                   'supplier_research_runs',
                   'supplier_research_sources',
                   'supplier_candidate_evidence',
                   'supplier_research_shortlists',
                   'supplier_idea_rfqs', 'supplier_idea_rfq_events', 'supplier_offer_versions',
    'supplier_selection_decisions', 'supplier_sample_sourcing', 'supplier_selection_commands',
                   } | A16_TABLES | M19_TABLES | AK12_TABLES | AK3_TABLES | MS3_TABLES | EXT1_TABLES


# MS2 is newer than both sets of pinned operating-schema checks.
PLATFORM_TABLES.add('marketplace_price_floors')
POST_V60_TABLES.add('marketplace_price_floors')
# MS4 promotion participation snapshots, likewise newer than the pinned heads.
PLATFORM_TABLES.add('marketplace_promo_items')
POST_V60_TABLES.add('marketplace_promo_items')
PLATFORM_TABLES.add('platform_calc_settings')
PLATFORM_TABLES.add('platform_integration_owners')
PLATFORM_TABLES.add('platform_system_health')
PLATFORM_TABLES.add('ai_global_settings')
POST_V60_TABLES.add('platform_calc_settings')

MX_TABLES = {'sku_code_aliases', 'catalog_matrix_previews', 'catalog_matrix_batches'}
PLATFORM_TABLES.update(MX_TABLES)
POST_V60_TABLES.update(MX_TABLES)


# Platform columns added to shared tables after the historical heads these tests pin.
PLATFORM_COLUMNS = {
    ('mp_actions', 'deferred_until'), ('mp_actions', 'deferred_by'), ('mp_actions', 'returned_at'),
    ('marketplace_sync_streams', 'connection_task_id'), ('marketplace_sync_streams', 'connection_requested_at'),
    ('api_clients', 'allowed_ips'), ('api_clients', 'purpose'), ('api_clients', 'profile'),
    ('marketplace_sync_streams', 'promo_state'), ('marketplace_offers', 'product_id'),
    ('price_economics_policies', 'storage_per_unit'), ('price_economics_policies', 'fact_source'),  # MS7
    ('tasks', 'parent_id'), ('tasks', 'schedule_id'), ('tasks', 'schedule_on'),
    ('workspace_task_schedules', 'weekdays'), ('workspace_task_schedules', 'interval_days'),
    ('workspace_task_schedules', 'anchor_on'), ('workspace_task_schedules', 'assignee_id'),
    ('tasks', 'approval_state'),
    ('workspace_signal_rules', 'assignee_id'), ('onec_stock_settings', 'notification_role'),
    ('cash_recurring', 'active'), ('cash_recurring', 'counterparty'),
    ('cash_accounts', 'bank_name'), ('cash_accounts', 'bank_number'), ('cash_accounts', 'bank_bic'),
    ('cash_accounts', 'currency'), ('cash_accounts', 'is_primary'), ('cash_accounts', 'statement_through'),
    ('tasks', 'due_at'),  # P31: nullable for tasks without a deadline
    ('onec_stock_settings', 'excluded_warehouses'), ('product_links', 'unit_factor'),
    ('skus', 'is_component'), ('notifications', 'subject'),
    ('approval_policies', 'forbid_self_decision'), ('workspace_task_schedules', 'move_to_workday'),
    ('skus', 'status_reason'), ('skus', 'status_note'), ('skus', 'resume_on'),  # S7 switch-off
    ('tasks', 'stage'), ('custom_fields', 'scope'),  # release 10
    ('ai_table_cell_history', 'change_id'),  # T21 undo
    ('ideas', 'committee_managed'),
    # PP3 permits samples before the supplier and SKU exist.
    ('supplier_samples', 'supplier_id'), ('supplier_samples', 'sku_id'),
    ('ideas', 'category'), ('ideas', 'audience'),  # IR23 market research inputs
    ('skus', 'policy_defaults'), ('skus', 'status_reason_label'), ('sku_status_events', 'reason_label'),  # ST
}
PLATFORM_INDEXES = {
    'ix_mp_actions_deferred_due',
    'ix_marketplace_offer_product',
    'ix_marketing_creators_tenant_id', 'ix_marketing_placements_tenant_id', 'ix_marketing_placement_plan',
    'ix_marketing_expense_placement', 'ix_short_links_tenant_id', 'ix_short_link_placement',
    'ix_short_link_clicks_tenant_id', 'ix_short_click_day', 'ix_short_click_link_day',
    'uq_short_link_auto_catalog', 'uq_short_link_auto_placement',
    'ix_marketplace_stock_days_period', 'ix_marketplace_stock_days_tenant_id',
    'ix_marketplace_analytics_snapshots_tenant_id', 'ix_marketplace_analytics_controls_tenant_id',
    'ix_tasks_parent', 'uq_tasks_schedule_day',
    'ix_audit_business_version', 'ix_marketplace_jobs_tenant_updated',
    'ix_marketplace_facts_tenant_updated', 'ix_fact_sku_day_tenant_updated',
    'ix_ai_history_change',  # T21 undo
    'ix_idea_research_runs_idea', 'ix_idea_research_runs_tenant_id', 'uq_idea_research_runs_job',  # IR23
    'ix_ai_table_source_views_tenant_id', 'ix_ai_source_views_owner',  # T24 system source views
}


def not_platform_object(obj, name, kind, reflected, compare_to):
    table = name if kind == 'table' else getattr(getattr(obj, 'table', None), 'name', None)
    if kind == 'column' and (table, name) in PLATFORM_COLUMNS: return False
    if kind == 'index' and name in PLATFORM_INDEXES: return False
    if kind == 'unique_constraint' and table == 'cash_accounts' and name == 'uq_cash_account_bank_number': return False
    return table not in (PLATFORM_TABLES | SA_TABLES | SHOP_TABLES)



def post_v60_object(obj, name, kind):
    table = name if kind == 'table' else getattr(getattr(obj, 'table', None), 'name', None)
    if kind == 'column' and (table, name) in PLATFORM_COLUMNS: return True
    if kind == 'index' and name in PLATFORM_INDEXES: return True
    if kind == 'column' and table == 'notifications' and name == 'last_event_at': return True
    if kind == 'column' and table == 'purchase_orders' and name == 'conditions_basis': return True
    if kind == 'index' and name == 'ix_notifications_tenant_event_id': return True
    return table in (POST_V60_TABLES | SA_TABLES | SHOP_TABLES)


def historical_table(connection, model):
    """Use only columns present at a pinned revision, retaining Python defaults.

    Current ORM inserts also include defaults for future columns. Reflection
    keeps fixtures honest without adding those columns to a historical schema.
    """
    from sqlalchemy import MetaData, Table
    table = Table(model.__tablename__, MetaData(), autoload_with=connection)
    for column in table.columns:
        original = model.__table__.columns.get(column.name)
        if original is not None and original.default is not None:
            column.default = original.default
    return table
