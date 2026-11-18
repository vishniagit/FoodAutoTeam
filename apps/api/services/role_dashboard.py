"""Permission-scoped local dashboard; no external freshness or trend inference."""
from ..security import effective_roles
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import load_only

from ..models import SKU, Task, now
from ..security import permissions
from ..workspace_models import ContentCard, DesignProject, FinanceLine, Idea, PurchaseOrder, Supplier
from ..domains.workload import ACTIVE, utc
from .task_visibility import query_visible_tasks, task_predicates

MAX_ROWS = 10000


def card(code, title, value, source, updated_at, *, reason=None, unit='count', basis='current_persisted_state'):
    return {'code': code, 'title': title, 'value': value, 'unit': unit, 'source': source,
            'updated_at': utc(updated_at).isoformat() if updated_at else None,
            'missing_reason': reason, 'basis': basis, 'trend': None,
            'trend_missing_reason': 'no_comparable_historical_snapshot'}


def aggregate(db, tenant, model, predicate):
    total, selected, updated = db.execute(select(func.count(model.id),
        func.count(model.id).filter(predicate), func.max(model.updated_at)).where(model.tenant_id == tenant)).one()
    return selected if total else None, updated, None if total else 'no_source_records'


def report(db, user):
    at = utc(now())
    start = at - timedelta(days=6)
    predicates = task_predicates(user)
    total, active_count, overdue_count, waiting_count, done_count, updated = db.execute(
        select(func.count(Task.id), func.count(Task.id).filter(Task.status.in_(ACTIVE)),
               func.count(Task.id).filter(Task.status.in_(ACTIVE), Task.due_at < at),
               func.count(Task.id).filter(Task.status == 'waiting'),
               func.count(Task.id).filter(Task.status == 'done'), func.max(Task.updated_at))
        .where(*predicates)).one()
    missing = None if total else 'no_visible_tasks'
    cards = []
    counts = [('active_tasks', 'Активные задачи', active_count, 'current_persisted_state'),
              ('overdue_tasks', 'Просроченные задачи', overdue_count, 'due_at_strictly_before_as_of'),
              ('waiting_tasks', 'Задачи в ожидании', waiting_count, 'current_persisted_state'),
              ('done_tasks', 'Завершено сейчас', done_count, 'current_status_snapshot_not_completion_history')]
    for code, title, value, basis in counts:
        cards.append(card(code, title, None if missing else value, 'tasks.visible', updated, reason=missing, basis=basis))
    allowed = permissions(user)
    tenant = user['tenant_id']
    # Two optional cards, selected by actual API permission, never by role alone.
    if 'finance.read' in allowed:
        from ..domains.finance import ARTICLES
        from .data_marts import build_pnl
        lines = db.scalars(select(FinanceLine).where(FinanceLine.tenant_id == tenant,
            FinanceLine.day >= start.date(), FinanceLine.day <= at.date()).order_by(FinanceLine.id).limit(MAX_ROWS + 1)).all()
        too_many = len(lines) > MAX_ROWS
        # P&L uses catalog identity/labels only; unrelated catalog size must not
        # turn a bounded ledger into a partial report or force catalog loading.
        sku_ids = {line.sku_id for line in lines if line.sku_id} if not too_many else set()
        skus = db.scalars(select(SKU).options(load_only(SKU.id, SKU.code, SKU.name, raiseload=True))
            .where(SKU.tenant_id == tenant, SKU.id.in_(sku_ids))).all() if sku_ids else []
        calculation = None if too_many else build_pnl(lines, {s.id: s for s in skus}, ARTICLES)
        fresh = max((utc(line.updated_at) for line in lines), default=None)
        reason = 'row_limit_exceeded' if too_many else ('no_source_records' if not lines else ('unresolved_ledger' if calculation['unmatched'] or not calculation['rows'] else None))
        for field, title in [('revenue', 'Чистая выручка за период'), ('profit', 'Расчётная прибыль за период')]:
            field_reason = reason or ('cost_missing' if field == 'profit' and not calculation['complete'] else None)
            cards.append(card(field, title, None if field_reason else calculation['totals'][field],
                'finance_lines:build_pnl', fresh, reason=field_reason, unit='RUB', basis='inclusive_business_dates_7d'))
    else:
        candidates = [
            ('content.read', ContentCard, ContentCard.status != 'approved', 'content_pending', 'Карточки без утверждения'),
            ('ideas.read', Idea, Idea.status == 'draft', 'idea_drafts', 'Идеи в черновике'),
            ('design.read', DesignProject, DesignProject.status != 'approved', 'design_pending', 'Дизайн без утверждения'),
            ('procurement.read', PurchaseOrder, PurchaseOrder.status.in_(['approved', 'ordered', 'in_transit']), 'orders_active', 'Заказы в работе'),
            ('suppliers.read', Supplier, Supplier.status == 'found', 'suppliers_found', 'Новые поставщики'),
            ('catalog.read', SKU, SKU.status != 'archived', 'catalog_current', 'Неархивные SKU'),
        ]
        for permission, model, predicate, code, title in candidates:
            if permission not in allowed or ('viewer' in effective_roles(user) and permission != 'catalog.read'):
                continue
            value, fresh, reason = aggregate(db, tenant, model, predicate)
            cards.append(card(code, title, value, model.__tablename__, fresh, reason=reason))
            if len(cards) == 6:
                break
    actions = db.scalars(query_visible_tasks(user).where(Task.status.in_(ACTIVE)).order_by(Task.due_at, Task.id).limit(8)).all()
    return {'as_of': at.isoformat(), 'period_start': start.date().isoformat(), 'period_end': at.date().isoformat(), 'cards': cards,
            'actions': [{'id': t.id, 'title': t.title, 'role': t.role, 'status': t.status,
                         'due_at': utc(t.due_at).isoformat() if t.due_at else None, 'overdue': bool(t.due_at and utc(t.due_at) < at)} for t in actions],
            'actions_total': active_count, 'actions_limit': 8,
            'scope': 'visible_tasks_and_permission_scoped_tenant_sources',
            'limitations': {'storage': 'local_persisted_database', 'external_realtime': False,
                            'trends': 'historical_snapshots_not_available', 'finance_row_limit': MAX_ROWS,
                            'completion_timestamp': 'not_available_snapshot_only'}}
