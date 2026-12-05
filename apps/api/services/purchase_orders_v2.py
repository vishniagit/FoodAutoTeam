"""Orders to suppliers on one screen: every order with its stage, what has been
received against it, the tasks it raised and the next step. Writes go through
the /purchase-orders endpoints; nothing here reaches marketplaces."""
from ..security import effective_roles
from datetime import date
from decimal import Decimal
from sqlalchemy import select
from ..models import SKU, Task
from ..workspace_models import PurchaseOrder as Order, Quote, Receipt, Supplier
from ..security import permissions
from .operations import money
from .supplier_quote_page import quote_totals
from .recurring_v2 import today
from .tasks_v2 import ACTIVE
from .procurement_conditions import Context, approval_state

STATUS = {'draft': 'На согласовании', 'approved': 'Согласован', 'in_transit': 'Едет от поставщика', 'received': 'Принят', 'cancelled': 'Отменён'}
# Tasks the order raises along the way (see domains/supply.py); they link back here.
KINDS = {'purchase_order_approve': 'Согласовать заказ', 'purchase_payment': 'Подготовить оплату', 'supply_delayed': 'Разобрать перенос',
         'acceptance_mismatch': 'Сверить приёмку', 'quality_claim': 'Претензия по браку'}
OPEN = ('draft', 'approved', 'in_transit')


def manager(user):
    return bool(effective_roles(user) & {'head', 'admin'})


def next_step(o, late, accepted):
    if o.status == 'draft': return 'Руководитель согласует заказ, затем финансы готовят оплату'
    if o.status == 'approved': return 'Поставщик отгрузил — перенесите дату и закройте задачу, если срок прошёл' if late else 'Когда поставщик отгрузит, нажмите «Отметить: отгружен»'
    if o.status == 'in_transit':
        part = f'Принято {accepted} из {o.quantity} шт. — примите остаток' if accepted else 'Примите товар на склад: количество, брак, партия и срок годности'
        return ('Срок поставки прошёл — уточните у поставщика и перенесите дату. ' if late else '')+part
    return ''


def actions(o, user):
    perms = permissions(user)
    if 'procurement.write' not in perms or o.status not in OPEN: return []
    found = []
    if o.status == 'draft' and manager(user): found.append('approve')
    if o.status == 'approved': found.append('ship')
    if o.status in {'approved', 'in_transit'}: found.append('receive')
    return found+['reschedule', 'cancel']


def listing(db, user, by_supplier=None, by_sku=None, order_id=None):
    tenant = user['tenant_id']
    perms = permissions(user)
    cost = 'finance.read' in perms or 'buyer' in effective_roles(user)
    query = select(Order).where(Order.tenant_id == tenant)
    if order_id is not None: query = query.where(Order.id == order_id)
    orders = list(db.scalars(query.order_by(Order.expected_on.desc(), Order.created_at.desc()).limit(500)))
    ids = [o.id for o in orders]
    suppliers = {s.id: s for s in db.scalars(select(Supplier).where(Supplier.tenant_id == tenant))}
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    receipts, tasks = {}, {}
    if ids:
        for r in db.scalars(select(Receipt).where(Receipt.tenant_id == tenant, Receipt.order_id.in_(ids)).order_by(Receipt.created_at)):
            receipts.setdefault(r.order_id, []).append(r)
        for t in db.scalars(select(Task).where(Task.tenant_id == tenant, Task.source.in_(KINDS), Task.object_ref.in_(ids)).order_by(Task.created_at)):
            tasks.setdefault(t.object_ref, []).append(t)
    day = today()
    view = Context(db, tenant, day)
    items = []
    for o in orders:
        got = receipts.get(o.id, [])
        accepted = sum(r.received for r in got)
        defective = sum(r.defective for r in got)
        late = o.status in ('approved', 'in_transit') and o.expected_on < day
        sku, supplier = skus.get(o.sku_id), suppliers.get(o.supplier_id)
        item = {'id': o.id, 'version': o.version, 'status': o.status, 'stage': STATUS.get(o.status, o.status), 'late': late,
                'sku_id': o.sku_id, 'sku_name': sku.name if sku else 'Товар удалён', 'sku_code': sku.code if sku else '',
                'supplier_id': o.supplier_id, 'supplier_name': supplier.name if supplier else 'Поставщик удалён',
                'quantity': o.quantity, 'accepted': accepted, 'defective': defective, 'outstanding': max(0, o.quantity-accepted),
                'expected_on': o.expected_on.isoformat(), 'created_on': o.created_at.date().isoformat(), 'approved': bool(o.approved_by), 'note': o.note,
                'next': next_step(o, late, accepted), 'actions': actions(o, user),
                'receipts': [{'id': r.id, 'on': r.created_at.date().isoformat(), 'received': r.received, 'defective': r.defective, 'lot': r.lot,
                              'expires_on': r.expires_on.isoformat(), 'note': r.note} for r in got],
                'tasks': [{'id': t.id, 'title': t.title, 'kind': KINDS[t.source], 'open': t.status in ACTIVE} for t in tasks.get(o.id, [])]}
        current = view.resolve(o.sku_id, o.supplier_id) if sku and supplier else None
        item['conditions'] = current
        item['conditions_basis'] = o.conditions_basis or {}
        item['conditions_blocker'] = approval_state(o, current) if current and o.status == 'draft' else 'Товар или поставщик недоступен' if o.status == 'draft' else None
        if o.status == 'draft' and item['conditions_blocker']:
            item['actions'] = [a for a in item['actions'] if a != 'approve']
            if current and current['ready'] and 'procurement.write' in perms:
                item['actions'].insert(0, 'refresh_conditions')
            item['next'] = item['conditions_blocker']
        if cost: item.update(unit_cost=str(o.unit_cost), total=str(money(o.quantity*o.unit_cost)))
        items.append(item)
    # Open orders by the day they are due, closed ones after, latest first.
    opened = sorted((i for i in items if i['status'] in OPEN), key=lambda i: i['expected_on'])
    closed = [i for i in items if i['status'] not in OPEN]
    can_create = 'procurement.order.write' in perms
    choices = {}
    if can_create:
        prices = {}
        for q in db.scalars(select(Quote).where(Quote.tenant_id == tenant).order_by(Quote.created_at)):
            _, unit = quote_totals(q)
            if unit is not None: prices[(q.supplier_id, q.sku_id)] = str(money(unit))
        choices = {'suppliers': [{'id': s.id, 'name': s.name, 'moq': s.moq, 'pack_size': s.pack_size, 'lead_days': s.lead_days}
                                 for s in sorted(suppliers.values(), key=lambda s: s.name) if s.status != 'blocked'],
                   'products': sorted(({'id': s.id, 'name': s.name, 'code': s.code} for s in skus.values() if s.status not in ('paused', 'archived')), key=lambda s: s['name']),
                   'prices': [{'supplier_id': k[0], 'sku_id': k[1], 'unit_cost': v} for k, v in prices.items()],
                   # The primary supplier of each product from "Who supplies", with its lead time for that product.
                   'primary': [{'sku_id': s.id, 'supplier_id': primary, 'lead_days': view.resolve(s.id, primary)['lead_days']} for s in skus.values() if (primary := view.primary(s.id))]}
    open_sum = sum((Decimal(i['total']) for i in opened), Decimal(0)) if cost else None
    return {'items': opened+closed, 'statuses': [{'key': k, 'label': v, 'count': sum(i['status'] == k for i in items)} for k, v in STATUS.items()],
            'late': sum(i['late'] for i in items), 'open_sum': str(money(open_sum)) if open_sum is not None else None,
            'filter': {'supplier': suppliers[by_supplier].name if by_supplier in suppliers else None, 'sku': skus[by_sku].name if by_sku in skus else None},
            'today': day.isoformat(), 'can': {'create': can_create, 'write': 'procurement.write' in perms, 'approve': manager(user), 'cost': cost}, **choices}
