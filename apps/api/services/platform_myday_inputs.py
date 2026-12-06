"""Actionable input counts. The request actor determines every queue's scope."""
from sqlalchemy import func, select

from ..models import Approval, Task, now
from ..security import permissions
from ..workspace_models import PurchaseOrder
from . import (
    durable_read_cache, platform_autopilot, platform_feedback, platform_myday_finance,
    platform_procurement, platform_product_sections, platform_snapshots, platform_tasks,
)
from .access_scope_guard import has_whole_workspace
from .serialized_cache import SerializedCache

TTL_SECONDS = 30
_cache = SerializedCache(size=64)


def count(db, query):
    return db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))


def approvals(db, user, kinds):
    from ..domains import approvals as workflow

    rows = db.scalars(select(Approval).where(
        Approval.tenant_id == user['tenant_id'], Approval.status == 'pending',
        Approval.object_type.in_(kinds),
    ))
    items = {kind: set() for kind in kinds}
    for row in rows:
        if workflow.is_visible(row, user, db):
            view = workflow.approval_dict(row, user, db)
            if view['effective_status'] == 'pending' and view['can_decide']:
                items[row.object_type].add(row.object_id)
    return items


def collect(db, user, day):
    tenant = user['tenant_id']
    grants = permissions(user)
    whole = has_whole_workspace(user)
    items = []

    def add(key, total, href):
        if total:
            items.append({'key': key, 'count': total, 'href': href})

    overdue = platform_tasks.listing_query(db, user, scope='mine', overdue=True).with_only_columns(Task.id)
    add('overdue_tasks', count(db, overdue), '/tasks?tab=list&scope=mine&overdue=true')
    if 'tasks.write' in grants:
        waiting = platform_tasks.listing_query(db, user, view='approvals_mine').where(
            Task.approval_state == 'in_review').with_only_columns(Task.id)
        add('task_approvals', count(db, waiting), '/tasks?tab=list&view=approvals_mine')

    can_decide = {'approvals.read', 'approvals.decide'} <= grants
    finance_read = whole and 'finance.read' in grants
    finance = finance_read and 'finance.write' in grants
    orders = whole and 'procurement.read' in grants
    kinds = [kind for allowed, kind in ((finance_read, 'expense_request'), (orders, 'purchase_order')) if allowed]
    decisions = approvals(db, user, kinds) if can_decide and kinds else {}

    if finance:
        for key, total, href in platform_myday_finance.pending_inputs(db, user, day):
            add(key, total, href)
        from . import bank_statements, calc_settings
        threshold = calc_settings.get(db, tenant, 'channels.bank_statement_stale_days')
        for account in bank_statements.accounts(db, user):
            last = account['statement_through']
            if last and (age := (day - last).days) >= threshold:
                items.append({'key': 'bank_statement_stale', 'count': age, 'detail': account['name'],
                              'href': bank_statements.HREF})
    add('expense_approvals', len(decisions.get('expense_request', ())), '/finance?tab=requests')

    if orders:
        pending = decisions.get('purchase_order', set())
        if 'procurement.write' in grants and platform_procurement.can_approve_orders(user):
            pending.update(db.scalars(select(PurchaseOrder.id).where(
                PurchaseOrder.tenant_id == tenant, PurchaseOrder.status == 'draft')))
        add('order_approvals', len(pending), '/supply?tab=orders')
    if whole and {'procurement.read', 'procurement.write'} <= grants:
        add('procurement_parameters', platform_procurement.missing_parameters(db, user, day), '/supply?tab=parameters&missing=true')
    if whole and {'procurement.read', 'procurement.write'} <= grants:
        total, has_unmatched = platform_procurement.pending_article_counts(db, user)
        href = '/supply?tab=warehouse#warehouse-article-matching' if has_unmatched else '/supply?tab=fulfillment'
        add('fulfillment_articles', total, href)

    if {'reviews.read', 'reviews.write'} <= grants:
        add('unanswered_feedback', platform_feedback.unanswered_count(db, user), '/feedback?tab=feed&unanswered=true')
    if whole and {'autopilot.read', 'mp_actions.read', 'mp_actions.write'} <= grants:
        add('autopilot_queue', platform_autopilot.pending_decision_count(db, user), '/autopilot?tab=queue')
    if whole and {'catalog.read', 'catalog.write'} <= grants:
        add('unlinked_cards', len(platform_product_sections.matching(db, user)['unlinked']),
            '/products?tab=matching')
    return {'items': items}


def read(db, user):
    instant = now()
    mark = platform_snapshots.access_key(db, user, at=instant)
    key = (db.get_bind(), user['tenant_id'], user['id'])
    if durable_read_cache.cacheable(db):
        hit = _cache.get(key, mark, TTL_SECONDS)
        if hit is not None:
            return hit
    data = collect(db, user, instant.astimezone(platform_snapshots.MOSCOW).date())
    if durable_read_cache.cacheable(db):
        _cache.put(key, mark, data)
    return data
