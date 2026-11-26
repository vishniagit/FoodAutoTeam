"""Bounded local search. No connectors or financial calculations on keystrokes."""
from fastapi import HTTPException
from sqlalchemy import or_, select
from ..models import SKU, Task
from ..marketplace_work_models import MarketplaceOffer
from ..ai_table_models import AITable
from ..report_models import SavedReport
from ..security import permissions
from .search import contains_text
from .task_visibility import query_visible_tasks
from .calculation_center import whole_workspace
from . import ai_tables, catalog_codes, reports_v3


def search(db, user, q):
    whole_workspace(user)
    if not q:
        return {'items': []}
    grants, items = permissions(user), []
    def append(kind, rows, title='name', subtitle=None):
        for row in rows:
            items.append({'kind': kind, 'id': row.id, 'title': getattr(row, title),
                          'subtitle': getattr(row, subtitle) if subtitle else None})
    if 'catalog.read' in grants:
        offer = select(MarketplaceOffer.id).where(MarketplaceOffer.tenant_id == user['tenant_id'],
            MarketplaceOffer.sku_id == SKU.id,
            contains_text(db, (MarketplaceOffer.article, MarketplaceOffer.external_sku), q)).exists()
        from .assortment import DEMO_CODES
        condition, rank = catalog_codes.search_condition(db, user['tenant_id'], q)
        query = select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.code.not_in(('shared', '__shared__')),
            or_(condition, offer))
        if user['tenant_id'] != 'demo':
            query = query.where(SKU.code.not_in(DEMO_CODES))
        append('product', db.scalars(query.order_by(rank, SKU.name, SKU.id).limit(8)), subtitle='code')
    if 'tasks.read' in grants:
        append('task', db.scalars(query_visible_tasks(user).where(contains_text(db, (Task.title,), q))
                                 .order_by(Task.due_at, Task.id).limit(8)), title='title')
    from ..workspace_models import Supplier, PurchaseOrder
    if 'suppliers.read' in grants:
        append('supplier', db.scalars(select(Supplier).where(Supplier.tenant_id == user['tenant_id'],
            contains_text(db, (Supplier.name,), q)).order_by(Supplier.name, Supplier.id).limit(8)))
    if 'procurement.read' in grants:
        query = select(PurchaseOrder, Supplier.name, SKU.name).join(Supplier,
            (Supplier.id == PurchaseOrder.supplier_id) & (Supplier.tenant_id == PurchaseOrder.tenant_id)).join(SKU,
            (SKU.id == PurchaseOrder.sku_id) & (SKU.tenant_id == PurchaseOrder.tenant_id)).where(
            PurchaseOrder.tenant_id == user['tenant_id'],
            contains_text(db, (PurchaseOrder.id, PurchaseOrder.note, Supplier.name, SKU.name, SKU.code), q))
        for order, supplier, product in db.execute(query.order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.id).limit(8)):
            items.append({'kind': 'purchase_order', 'id': order.id, 'title': f'Заказ {order.id[:8]} · {product}',
                          'subtitle': supplier})
    for model, kind, permission, check in [(AITable, 'table', 'tables.read', ai_tables.can_access),
                                           (SavedReport, 'report', 'reports.read', reports_v3.can_access)]:
        if permission not in grants:
            continue
        # ACL is checked before the eight-result cap; private matches cannot
        # push an accessible document out of the result set.
        found = []
        for row in db.scalars(select(model).where(model.tenant_id == user['tenant_id'], model.deleted_at.is_(None),
                contains_text(db, (model.name,), q)).order_by(model.name, model.id)):
            if not check(row, user):
                continue
            if kind == 'report':
                try:
                    reports_v3.document(db, user, model, row.id)
                except HTTPException as error:
                    if error.status_code in (403, 404):
                        continue
                    raise
            found.append(row)
            if len(found) == 8:
                break
        append(kind, found)
    if {'team.read', 'tasks.read'} <= grants:
        from .platform_team import knowledge_rows
        for row in knowledge_rows(db, user, q)[:8]:
            items.append({'kind': 'knowledge', 'id': row['document']['id'],
                          'title': row['content']['title'], 'subtitle': row['content']['owner']})
    return {'items': items}
