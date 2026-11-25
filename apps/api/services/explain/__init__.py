"""Dispatch explanations using the permissions of the underlying screen."""
from fastapi import HTTPException

from .. import attention_rules
from . import finance, myday, reports, sales, supply, marketing, products, new_products, secondary_finance


def explain(db, user, body):
    tenant = body.filters.get('tenant_id')
    if tenant is not None:
        if tenant != user['tenant_id']:
            raise HTTPException(404, 'Организация не найдена')
        body = body.model_copy(update={'filters': {k: v for k, v in body.filters.items() if k != 'tenant_id'}})
    adapters = {
        'pnl': finance.pnl_adapter, 'budget': finance.budget_adapter, 'cashflow': finance.cash_adapter,
        'unit': finance.unit_adapter, 'marketplace_finance': finance.marketplace_finance,
        'report': reports.report_adapter, 'myday_kpi': myday.myday_adapter,
        'supply': supply.explain, 'marketing': marketing.explain, 'products': products.explain,
        'new_products': new_products.explain, 'cash_forecast': secondary_finance.cash,
        'unit_scenarios': secondary_finance.unit,
    }
    from . import secondary_sales, operational, tables, ads_search, lost_revenue, promo_margin, card_audit
    adapters.update({
        'sales_analysis': secondary_sales.explain,
        'work_queue': operational.work_queue,
        'ai_table': tables.explain,
        'ads_clusters': ads_search.clusters,
        'search_queries': ads_search.search,
        'tasks': operational.tasks,
        'content_queue': operational.content,
        'feedback': operational.feedback,
        'synchronizations': operational.synchronizations,
        'role_people': operational.role_people,
        'lost_revenue': lost_revenue.explain,
        'promo_margin': promo_margin.explain,
        'card_audit': card_audit.explain,
    })
    settings = attention_rules.read(db, user)
    if body.source == 'sales_summary':
        for view, adapter in (('marketplace', sales.stored_report), ('prices', sales.prices), ('geo', sales.geography), ('funnel', sales.funnel)):
            if body.filters.get('view') == view:
                return adapter(db, user, body, settings)
        return reports.report_adapter(db, user, body, settings, sales=True)
    return adapters[body.source](db, user, body, settings)
