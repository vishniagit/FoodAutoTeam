"""Who supplies each product: the primary supplier and reserves with the terms
for that product (lead time, minimum order, pack). Products without a primary
supplier are shown first. Writes go through /supplier-sku-conditions/pair."""
from ..security import effective_roles
from sqlalchemy import select
from ..models import SKU
from ..workspace_models import Supplier, Quote
from ..supplier_sku_models import SupplierSKUCondition as Binding
from ..security import permissions
from . import supplier_sku_conditions as service
from .supplier_quote_page import quote_totals
from .operations import money
from .recurring_v2 import today
from .procurement_conditions import Context

STATE = {'none': 'Нет основного поставщика', 'single': 'Только основной', 'covered': 'Есть резерв'}
ROLE = {'primary': 'Основной', 'reserve': 'Резервный', 'unassigned': 'Без роли'}


def listing(db, user):
    service.authorize(user)
    tenant = user['tenant_id']
    suppliers = {s.id: s for s in db.scalars(select(Supplier).where(Supplier.tenant_id == tenant))}
    prices = {}
    for q in db.scalars(select(Quote).where(Quote.tenant_id == tenant).order_by(Quote.created_at)):
        _, unit = quote_totals(q)
        if unit is not None: prices[(q.supplier_id, q.sku_id)] = str(money(unit))
    bindings = {}
    for b in db.scalars(select(Binding).where(Binding.tenant_id == tenant).order_by(Binding.assignment, Binding.updated_at.desc())):
        bindings.setdefault(b.sku_id, []).append(b)
    view = Context(db, tenant, today())
    items = []
    for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status != 'archived').order_by(SKU.name)):
        own = bindings.get(s.id, [])
        rows = [{'id': b.id, 'version': b.version, 'supplier_id': b.supplier_id, 'supplier': suppliers[b.supplier_id].name if b.supplier_id in suppliers else 'Поставщик удалён',
                 'supplier_blocked': b.supplier_id in suppliers and suppliers[b.supplier_id].status == 'blocked', 'assignment': b.assignment, 'role': ROLE[b.assignment],
                 'state': b.state, 'lead_days': b.lead_days, 'moq': b.moq, 'pack_units': b.pack_units, 'conditions': b.conditions, 'source_ref': b.source_ref,
                 'outdated': view.binding_state(b) != 'current', 'source_state': view.binding_state(b), 'effective_on': b.effective_on.isoformat(), 'price': prices.get((b.supplier_id, s.id)), 'resolved_conditions': view.resolve(s.id, b.supplier_id) if b.supplier_id in suppliers else None} for b in own]
        active = [r for r in rows if r['state'] == 'active' and not r['supplier_blocked'] and not r['outdated']]
        # Keep the registered identity for a version-checked replacement;
        # canonical primary selection below alone decides usable current terms.
        primary = next((r for r in rows if r['assignment'] == 'primary' and r['state'] == 'active'), None)
        effective_supplier = view.primary(s.id)
        state = 'none' if not effective_supplier else 'covered' if any(r['assignment'] == 'reserve' and r['supplier_id'] != effective_supplier and not r['outdated'] for r in active) else 'single'
        items.append({'sku_id': s.id, 'sku_version': s.version, 'name': s.name, 'code': s.code, 'state': state, 'state_name': 'Обновите условия основного' if primary and primary['outdated'] else STATE[state],
                      'primary_id': primary['id'] if primary else None, 'conditions_supplier_id': effective_supplier, 'conditions_supplier_name': suppliers[effective_supplier].name if effective_supplier else None, 'bindings': sorted(rows, key=lambda r: (r['state'] != 'active', ['primary', 'reserve', 'unassigned'].index(r['assignment'])))})
    rank = {'none': 0, 'single': 1, 'covered': 2}
    items.sort(key=lambda i: (rank[i['state']], i['name'].casefold()))
    choices = [{'id': s.id, 'name': s.name, 'version': s.version, 'lead_days': s.lead_days, 'moq': s.moq, 'pack_size': s.pack_size}
               for s in sorted(suppliers.values(), key=lambda s: s.name) if s.status != 'blocked']
    write = 'suppliers.write' in permissions(user) and bool(effective_roles(user) & {'buyer', 'head', 'admin'})
    return {'items': items, 'suppliers': choices, 'prices': [{'supplier_id': k[0], 'sku_id': k[1], 'unit': v} for k, v in prices.items()],
            'summary': {k: sum(i['state'] == k for i in items) for k in STATE}, 'today': today().isoformat(), 'can': {'write': write}}
