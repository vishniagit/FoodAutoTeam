"""Tables introduced after v60 are outside earlier revision comparisons.

Current-head drift is checked separately without this filter. Older tests keep
checking every table, column and index belonging to their frozen revision.
"""
POST_V60_TABLES = {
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
    'warehouse_stock_snapshots', 'warehouse_stock_rows', 'integration_keys',
    'discovery_policies', 'discovery_searches', 'discovery_candidates',
    'saved_discoveries', 'manufacturer_profiles', 'development_dossiers',
    'lifecycle_policies', 'lifecycle_cases', 'b2b_product_tracks', 'b2b_product_evidence',
}


def post_v60_object(obj, name, kind):
    table = name if kind == 'table' else getattr(getattr(obj, 'table', None), 'name', None)
    return table in POST_V60_TABLES
