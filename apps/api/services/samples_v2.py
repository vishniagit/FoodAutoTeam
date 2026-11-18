"""Supplier samples on one screen: where each one is, what to do next and who
may do it. Read-only; actions go through the /samples endpoints."""
from ..security import effective_roles
from sqlalchemy import select
from ..models import SKU, now
from ..sample_models import SupplierSample
from ..workspace_models import Supplier
from ..security import permissions
from ..services.employee_references import referenced_employees

STAGES = {'requested': ('Запрошен', 'Отметить отправку и трек-номер'), 'shipped': ('В пути', 'Отметить получение'),
          'received': ('Получен', 'Оценить по критериям'), 'evaluated': ('Оценён', 'Решение продакта: принять или отклонить'),
          'accepted': ('Принят', ''), 'rejected': ('Отклонён', '')}
OPEN = ('requested', 'shipped', 'received', 'evaluated')


def item(db, s, user, person):
    from ..domains.samples import serialize
    d = serialize(db, s, user, employee=person)
    label, next_step = STAGES.get(s.status, (s.status, ''))
    scores = (s.evaluation or {}).get('scores') or []
    can_work, can_decide = d['can_work'] and 'samples.write' in permissions(user), d['can_decide'] and 'samples.write' in permissions(user)
    work = {'requested': 'ship', 'shipped': 'receive', 'received': 'evaluate'}.get(s.status)
    action = work if work and can_work else 'decide' if s.status == 'evaluated' and can_decide else None
    return {'id': s.id, 'version': s.version, 'status': s.status, 'stage': label, 'next': next_step, 'action': action,
            'sku_id': s.sku_id, 'sku_name': d['sku_name'], 'sku_code': d['sku_code'], 'supplier_name': d['supplier_name'],
            'assignee_name': d['assignee_name'], 'quantity': s.quantity, 'due_on': s.due_on.isoformat(),
            'late': s.status in OPEN[:3] and s.due_on < now().date(), 'tracking': s.tracking, 'criteria': s.criteria, 'note': s.note,
            'scores': scores, 'average': round(sum(x['score'] for x in scores) / len(scores), 1) if scores else None,
            'summary': (s.evaluation or {}).get('reason', ''), 'decision': s.decision_reason}


def listing(db, user, sku_id=None):
    tenant = user['tenant_id']
    q = select(SupplierSample).where(SupplierSample.tenant_id == tenant)
    if sku_id: q = q.where(SupplierSample.sku_id == sku_id)
    rows = list(db.scalars(q.order_by(SupplierSample.due_on, SupplierSample.created_at)))
    people = referenced_employees(db, tenant, (r.assignee_id for r in rows))
    items = [item(db, s, user, people.get(s.assignee_id)) for s in rows]
    items.sort(key=lambda i: (i['status'] not in OPEN, OPEN.index(i['status']) if i['status'] in OPEN else 0))
    allowed = permissions(user)
    products = [{'id': p.id, 'code': p.code, 'name': p.name, 'draft': p.status == 'draft'} for p in db.scalars(
        select(SKU).where(SKU.tenant_id == tenant, SKU.status != 'archived').order_by(SKU.status != 'draft', SKU.name))]
    suppliers = [{'id': s.id, 'name': s.name} for s in db.scalars(select(Supplier).where(Supplier.tenant_id == tenant, Supplier.status != 'blocked').order_by(Supplier.name))]
    product = next((p for p in products if p['id'] == sku_id), None) if sku_id else None
    return {'items': items, 'products': products, 'suppliers': suppliers, 'product': product,
            'can': {'request': 'samples.write' in allowed, 'decide': 'samples.write' in allowed and bool(effective_roles(user) & {'product_manager', 'head', 'admin'})}}
