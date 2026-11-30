"""Workspace v2 routes and compatibility imports in registration order."""
from fastapi import Depends

from ..security import require
from .workspace_finance import router as workspace_finance_router
from .workspace_v2_router import router
from .workspace_v2_directory import (
    days_word, products, products_export, products_pipeline, products_ideas, IdeaEdit,
    products_idea_edit, products_samples, supply_suppliers, SupplierTerms, supply_supplier_terms,
    supply_rfq, supply_orders, supply_lots, supply_sourcing, supply_shipments, team_people,
    team_knowledge, team_processes, team_process_create, team_process_edit, team_process_launch,
    team_process_cancel,
)
from .workspace_v2_product_views import (
    product_documents_registry, product_specs, product_attributes, product_readiness,
    products_fill, FillInput, FillManyInput, products_fill_many, ArchiveInput, products_archive,
    product_fill, products_attention, unmatched, LinkOffer, link, content_audit, product_content,
    product_documents, ContentTask, product_content_task, summary, product_tasks,
    ProductTaskInput, ProductTasksInput, create_product_tasks, create_product_task,
    product_supply, product_orders, product_changes, product_duplicates, MergeInput,
    merge_products, product_tab, weekly, product_reviews, stock_view,
)
from .workspace_v2_work import (
    day, today_metrics, integrations, task_queue, StepInput, ChecklistInput, task_checklist,
    ScheduleInput, ScheduleEdit, task_schedules, task_schedule_create, task_schedule_edit,
    task_export, tasks_time, task_time, task, DueInput, task_due, search, or_order, rules,
    RuleConfig, configure, evaluate,
)
from .workspace_v2_buying import (
    supply_period, supply_basis, supply_cover, supply_line, supply_inputs, recommendations,
    order_conditions, OrderLine, OrderBatch, order_preview, validate_orders, create_orders,
)
from .workspace_v2_catalog_edit import (
    ProductEdit, edit_product, update_product_data, BundleEdit, edit_bundle,
    update_product_bundle,
)
from .workspace_v2_readouts import (
    sales_overview, sales_abc, sales_geo, sales_month, sales_funnel, sales_price_effect,
    sales_trends, sales_channels, team_rules, supply_wb, supply_turnover, supply_stuck,
    supply_stock, supply_ozon_plan, sales_signals, sales_price_index, sales_prices, morning_brief,
    sales_reviews, price_preview, PriceChangeTask, price_change_task, sales_promos, sales_ads,
    sales_questions, sales_review_insights, template_dict, review_templates, ReplyTemplateBody,
    save_review_template, ReviewAnswered, review_answered, settings_audit, settings_overview,
    ACCESS_AREAS, settings_roles, sales_clients, settings_digest, team_workload, team_roles,
)


# Financial routes retain the parent prefix, tags and public operation IDs.
router.include_router(workspace_finance_router)


@router.get('/settings/preparation')
def deployment_preparation(user=Depends(require('automation.write'))):
    from ..services.deployment_preparation import overview
    return overview(user)
