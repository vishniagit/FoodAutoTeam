from fastapi import APIRouter, Depends, Request
from ...security import actor, db_session
from ...services import platform
from .schemas import Health, Me, Prefs
from .users import router as users_router
from .events import router as events_router
from .actions import router as actions_router
from .tables import router as tables_router
from .reports import router as reports_router
from .explain import router as explain_router
from .marketplace_analytics import router as marketplace_analytics_router
from .myday import router as myday_router
from .tasks import router as tasks_router
from .products import router as products_router
from .catalog_matrix import router as catalog_matrix_router
from .sales import router as sales_router
from .sales_reports import router as sales_reports_router
from .finance import router as finance_router
from .finance_input import router as finance_input_router
from .bank_statements import router as bank_statements_router
from .expenses import router as expenses_router
from .finance_advanced import router as finance_advanced_router
from .feedback import router as feedback_router
from .supply import router as supply_router
from .procurement import router as procurement_router
from .procurement_ops import router as procurement_ops_router
from .settings import router as settings_router
from .site import router as site_router
from .shop import router as shop_router
from .calculations import router as calculations_router
from .search import router as search_router
from .factory import router as factory_router
from .new_products import router as new_products_router
from .assortment_committee import router as committee_router
from .supplier_research import router as supplier_research_router
from .supplier_offers import router as supplier_offers_router
from .supplier_selection import router as supplier_selection_router
from .team import router as team_router
from .autopilot import router as autopilot_router
from .admin_knowledge import router as admin_knowledge_router
from .customization import router as customization_router
from .automations import router as automations_router
from .external_access import router as external_access_router

router = APIRouter(prefix='/v3', tags=['platform-v3'])


@router.get('/me', response_model=Me)
def me(user=Depends(actor), db=Depends(db_session)):
    return platform.me(db, user)


@router.put('/me/prefs', response_model=Prefs)
def prefs(body: Prefs, user=Depends(actor), db=Depends(db_session)):
    return platform.save_prefs(db, user, body)


@router.get('/health', response_model=Health)
def health(request: Request, user=Depends(actor), db=Depends(db_session)):
    return platform.health(db, user, request.app.version)


router.include_router(users_router)
router.include_router(customization_router)
router.include_router(automations_router)
router.include_router(events_router)
router.include_router(actions_router)
router.include_router(tables_router)

router.include_router(reports_router)
router.include_router(explain_router)
router.include_router(marketplace_analytics_router)
router.include_router(myday_router)
router.include_router(tasks_router)
router.include_router(catalog_matrix_router)
router.include_router(products_router)
router.include_router(sales_router)
from .price_rules import router as price_rules_router
router.include_router(price_rules_router)
router.include_router(sales_reports_router)

router.include_router(finance_router)
router.include_router(finance_input_router)
router.include_router(bank_statements_router)
router.include_router(expenses_router)
router.include_router(finance_advanced_router)
router.include_router(feedback_router)
router.include_router(supply_router)
router.include_router(procurement_router)
router.include_router(procurement_ops_router)
router.include_router(settings_router)
router.include_router(external_access_router)
router.include_router(calculations_router)
router.include_router(search_router)
router.include_router(factory_router)
router.include_router(supplier_research_router)
router.include_router(supplier_offers_router)
router.include_router(supplier_selection_router)
router.include_router(admin_knowledge_router)
router.include_router(team_router)
router.include_router(autopilot_router)
from .editor import router as editor_router
router.include_router(editor_router)
from .design import router as design_router
router.include_router(design_router)
from .catalog import router as catalog_router
router.include_router(catalog_router)

from .task_tools import router as task_tools_router
router.include_router(task_tools_router)
from .jobs import router as jobs_router
router.include_router(jobs_router)
from .files_research import router as files_research_router
router.include_router(files_research_router)
# The fixed radar and discovery paths must precede /new-products/{kind}/{identity}.
router.include_router(new_products_router)
from .charts import router as charts_router
router.include_router(charts_router)
from .onec import router as onec_router
router.include_router(onec_router)
from .fulfillment import router as fulfillment_router
router.include_router(fulfillment_router)
from .interaction import router as interaction_router
router.include_router(interaction_router)
from .unit_sync import router as unit_sync_router
router.include_router(unit_sync_router)

from .insights import router as insights_router
router.include_router(insights_router)
from .ai import router as ai_router
router.include_router(ai_router)

from .roles import router as roles_router
router.include_router(roles_router)
from .imports import router as imports_router
router.include_router(imports_router)
from .task_telegram import router as task_telegram_router
router.include_router(task_telegram_router)
from .marketing import router as marketing_router
router.include_router(marketing_router)
router.include_router(committee_router)

from .ads_search import router as ads_search_router
router.include_router(ads_search_router)

from .price_economics import router as price_economics_router
router.include_router(price_economics_router)
router.include_router(site_router)
router.include_router(shop_router)
