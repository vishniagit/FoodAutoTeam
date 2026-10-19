"""Payments to suppliers on one screen: each approved order with its payment
schedule, what is paid, what is due and what is late. Payments are recorded by
hand after the bank; nothing is paid from here. Writes go through the
/order-payments endpoints, which keep an unchangeable history."""
from datetime import timedelta
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, func
from ..models import SKU, Task
from ..order_payment_models import OrderPaymentPlan as Plan
from ..workspace_models import PurchaseOrder as Order, Supplier
from ..security import permissions
from . import order_payments as service
from .recurring_v2 import today
from .tasks_v2 import ACTIVE

STATUS = {'none': 'Нет графика', 'draft': 'График не подтверждён', 'ready': 'К оплате', 'paid': 'Оплачен', 'cancelled': 'График отменён', 'broken': 'График не читается'}
ORDER = {'approved': 'Согласован', 'in_transit': 'В пути', 'received': 'Принят'}


def listing(db, user, order_id=None, offset=0, limit=100):
    service.authorize(user)
    tenant, perms, day = user['tenant_id'], permissions(user), today()
    query = select(Order).where(Order.tenant_id == tenant, Order.status.in_(service.STATES))
    if order_id: query = query.where(Order.id == order_id)
    total_count = db.scalar(select(func.count()).select_from(query.subquery()))
    orders = list(db.scalars(query.order_by(Order.expected_on.desc(), Order.id).offset(offset).limit(limit)))
    plans = {p.order_id: p for p in db.scalars(select(Plan).where(Plan.tenant_id == tenant, Plan.order_id.in_([o.id for o in orders])))} if orders else {}
    suppliers = {s.id: s.name for s in db.scalars(select(Supplier).where(Supplier.tenant_id == tenant, Supplier.id.in_({o.supplier_id for o in orders})))}
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_({o.sku_id for o in orders})))}
    tasks = {t.object_ref: t.id for t in db.scalars(select(Task).where(Task.tenant_id == tenant, Task.source == 'purchase_payment', Task.status.in_(ACTIVE), Task.object_ref.in_({o.id for o in orders})))}
    week = day+timedelta(days=7)
    items, overdue, soon = [], Decimal(0), Decimal(0)
    for o in orders:
        total = Decimal(service.money(service.cents(o.unit_cost)*o.quantity))
        sku = skus.get(o.sku_id)
        item = {'order_id': o.id, 'order_version': o.version, 'order_status': ORDER.get(o.status, o.status), 'supplier': suppliers.get(o.supplier_id, 'Поставщик удалён'),
                'supplier_id': o.supplier_id, 'sku_name': sku.name if sku else 'Товар удалён', 'quantity': o.quantity, 'total': str(total),
                'expected_on': o.expected_on.isoformat(), 'task_id': tasks.get(o.id), 'plan': None, 'state': 'none', 'paid': '0.00', 'remaining': str(total),
                'next_due': None, 'late': False}
        p = plans.get(o.id)
        if p:
            try:
                view = service.present(db, user, p)
            except HTTPException as error:
                item.update(state='broken', problem=error.detail)
                items.append(item); continue
            remaining = Decimal(view['total'])-Decimal(view['paid'])
            stages = []
            for s in view['stages']:
                left = Decimal(s['remaining'])
                late = view['status'] == 'ready' and left > 0 and s['due_on'] < day.isoformat()
                if view['status'] == 'ready' and left > 0:
                    if late: overdue += left
                    elif s['due_on'] < week.isoformat(): soon += left
                stages.append({**s, 'late': late})
            due = [s['due_on'] for s in stages if Decimal(s['remaining']) > 0]
            state = 'cancelled' if view['status'] == 'cancelled' else 'paid' if remaining == 0 else view['status']
            item.update(plan={'id': p.id, 'version': view['version'], 'status': view['status'], 'source_ref': view['source_ref'], 'source_note': view['source_note'],
                              'current': view['source_current'], 'stages': stages}, state=state, paid=view['paid'], remaining=str(remaining),
                        next_due=min(due) if due and state == 'ready' else None, late=any(s['late'] for s in stages))
        items.append(item)
    rank = {'ready': 0, 'draft': 1, 'none': 2, 'broken': 3, 'paid': 4, 'cancelled': 5}
    items.sort(key=lambda i: (rank[i['state']], not i['late'], i['next_due'] or '9999', i['expected_on']))
    return {'items': items, 'pagination': {'offset': offset, 'limit': limit, 'total': total_count, 'has_more': offset+limit < total_count}, 'summary_scope': 'current_page', 'summary': {'overdue': str(overdue), 'week': str(soon), 'no_plan': sum(i['state'] == 'none' for i in items),
            'unconfirmed': sum(i['state'] == 'draft' for i in items)}, 'statuses': STATUS, 'today': day.isoformat(),
            'can': {'terms': bool(perms & {'procurement.order.write', 'finance.write'}), 'pay': 'finance.write' in perms}}
