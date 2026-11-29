import os
from alembic import context
from sqlalchemy import engine_from_config, pool
from apps.api.models import Base
from apps.api import workspace_v2_models
from apps.api import module_visibility_models
from apps.api import marketplace_work_models, ads_search_models
from apps.api import marketing_models
from apps.api import discussion_models
from apps.api import committee_models
from apps.api import committee_launch_models
from apps.api import workspace_models  # register domain tables in migration metadata
from apps.api import sample_models, radar_models, contract_models, notification_models, disposal_models, calendar_models, food_models, approval_policy_models, norm_models, attachment_models, packaging_models, content_quality_models, forecast_models, cost_models, experiment_models, change_models, review_analysis_models, analytics_models, stream_models, onboarding_models, effort_models, ai_models, prompt_models, queue_models, knowledge_models, retention_models, rfq_models, quality_expiry_models
from apps.api import process_map_models, dashboard_history_models, digest_models, defect_models, receipt_evidence_models, allocation_models, signal_models, price_economics_models, supply_risk_models, catalog_quality_models, process_uat_models
from apps.api import monthly_adoption_models, forecast_quality_models, forecast_quality_job_models
from apps.api import design_revision_models, task_transition_models, raci_models, rule_config_models, sku_attribute_models, core_field_provenance_models, order_payment_models
from apps.api import payout_reconciliation_models
from apps.api import sku_launch_models
from apps.api import warehouse_stock_models
from apps.api import supplier_sku_models,finance_mapping_models,buyer_conversation_models,shipment_models
from apps.api import personal_delivery_models
from apps.api import automatic_capture_models
from apps.api import access_policy_models
from apps.api import discovery_models
from apps.api import lifecycle_models
from apps.api import marketplace_report_models
from apps.api import autopilot_models, opex_models
from apps.api import calculation_models
from apps.api import local_account_models
from apps.api import cash_audit_models, competition_models, pnl_models
from apps.api import assistant_models
from apps.api import ai_job_models
from apps.api import supplier_research_models
from apps.api import supplier_offer_models, supplier_selection_models
from apps.api import chat_models, expense_models
from apps.api import pnl_validation_models
from apps.api import finance_source_models
from apps.api import unit_sync_models
from apps.api import platform_models
from apps.api import mp_action_models
from apps.api import ai_table_models, report_models, marketplace_analytics_models
from apps.api import platform_snapshot_models
from apps.api import published_media_models
from apps.api import custom_models
from apps.api import automation_models
from apps.api import role_policy_models
from apps.api import import_models, catalog_matrix_models, site_models
from apps.api import system_health_models

config = context.config
target_metadata = Base.metadata

def run(connection):
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=connection.dialect.name == 'sqlite', compare_type=True)
    with context.begin_transaction():
        context.run_migrations()

if context.is_offline_mode():
    context.configure(url=os.getenv('DATABASE_URL',config.get_main_option('sqlalchemy.url')),target_metadata=target_metadata,literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
elif config.attributes.get('connection') is not None:
    run(config.attributes['connection'])
else:
    section = config.get_section(config.config_ini_section)
    section['sqlalchemy.url'] = os.getenv('DATABASE_URL',section['sqlalchemy.url'])
    engine = engine_from_config(section,prefix='sqlalchemy.',poolclass=pool.NullPool)
    with engine.connect() as connection:
        run(connection)

