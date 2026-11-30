"""Compatibility API and shared workspace handlers used by the platform."""
from fastapi import Depends

from ..security import require
from .workspace_finance import compat_router as finance_router
from .workspace_v2_router import router
from .workspace_v2_product_views import products_attention as products_attention
from .workspace_v2_work import (
    day, integrations, ScheduleInput, ScheduleEdit, RuleConfig, rules,
)
from .workspace_v2_buying import (
    recommendations, supply_cover, supply_inputs, supply_line, order_preview, create_orders, OrderBatch,
)
from .workspace_v2_catalog_edit import (
    ProductEdit, edit_product, update_product_data, BundleEdit, edit_bundle, update_product_bundle,
)
from .workspace_v2_readouts import (
    sales_overview, sales_month, settings_overview, settings_roles, ACCESS_AREAS,
    sales_abc, sales_price_effect, sales_funnel, supply_wb, supply_stuck,
    supply_turnover, sales_trends, sales_channels,
)


__all__ = ['day', 'integrations', 'ScheduleInput', 'ScheduleEdit', 'RuleConfig', 'rules', 'recommendations', 'supply_cover', 'supply_inputs', 'supply_line', 'order_preview', 'create_orders', 'OrderBatch', 'ProductEdit', 'edit_product', 'update_product_data', 'BundleEdit', 'edit_bundle', 'update_product_bundle', 'sales_overview', 'sales_month', 'settings_overview', 'settings_roles', 'ACCESS_AREAS', 'sales_abc', 'sales_price_effect', 'sales_funnel', 'supply_wb', 'supply_stuck', 'supply_turnover', 'sales_trends', 'sales_channels']

router.include_router(finance_router)


@router.get('/settings/preparation')
def deployment_preparation(user=Depends(require('automation.write'))):
    from ..services.deployment_preparation import overview
    return overview(user)
