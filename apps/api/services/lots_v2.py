"""Lots on the own warehouse by shelf life: what remains of each received batch,
how much of its life is left, what is in quarantine and what is being written
off. Writes go through the quarantine and disposal endpoints."""
from . import calc_settings
from ..security import effective_roles
from sqlalchemy import select
from ..models import SKU
from ..workspace_models import PurchaseOrder as Order, Receipt, Supplier
from ..disposal_models import InventoryDisposal as Disposal
from ..security import permissions
from .recurring_v2 import today
from ..cost_models import LotCost

SOON = calc_settings.PARAMETERS['documents.lots_soon'].default
DISPOSAL = {'pending': 'Ждёт согласования', 'approved': 'Согласовано, ждёт проведения', 'executed': 'Списано', 'rejected': 'Отклонено'}
WAY = {'destruction': 'Уничтожение', 'supplier_return': 'Возврат поставщику', 'other': 'Другое'}


def state(lot, day, soon=SOON):
    if lot.remaining <= 0: return 'empty'
    if lot.expires_on <= day: return 'expired'
    if lot.quarantined: return 'quarantine'
    return 'soon' if (lot.expires_on-day).days <= soon else 'ok'


def listing(db, user):
    soon = calc_settings.get(db, user['tenant_id'], 'documents.lots_soon')
    tenant, day, perms = user['tenant_id'], today(), permissions(user)
    rows = db.execute(select(Receipt, Order, SKU).join(Order, (Order.id == Receipt.order_id) & (Order.tenant_id == Receipt.tenant_id))
        .join(SKU, (SKU.id == Order.sku_id) & (SKU.tenant_id == Receipt.tenant_id)).where(Receipt.tenant_id == tenant)
        .order_by(Receipt.expires_on, Receipt.created_at)).all()
    suppliers = {s.id: s.name for s in db.scalars(select(Supplier).where(Supplier.tenant_id == tenant))}
    disposals = {}
    for d in db.scalars(select(Disposal).where(Disposal.tenant_id == tenant).order_by(Disposal.created_at.desc())):
        disposals.setdefault(d.receipt_id, []).append(d)
    manager = bool(effective_roles(user) & {'head', 'admin'})
    costs = {c.receipt_id: c for c in db.scalars(select(LotCost).where(LotCost.tenant_id == tenant))} if 'finance.read' in perms else {}
    write = 'procurement.write' in perms
    items = []
    for lot, order, sku in rows:
        key = state(lot, day, soon)
        life = (lot.expires_on-lot.created_at.date()).days
        left = (lot.expires_on-day).days
        open_ = [d for d in disposals.get(lot.id, []) if d.status in ('pending', 'approved')]
        actions = []
        if write and key != 'empty':
            if key != 'expired': actions.append('release' if lot.quarantined else 'quarantine')
            if (lot.quarantined or key == 'expired') and lot.remaining-sum(d.quantity for d in open_) > 0: actions.append('dispose')
        items.append({'id': lot.id, 'version': lot.version, 'lot': lot.lot, 'state': key, 'sku_id': sku.id, 'sku_name': sku.name, 'sku_code': sku.code,
                      'supplier': suppliers.get(order.supplier_id, 'Поставщик удалён'), 'order_id': order.id, 'received_on': lot.created_at.date().isoformat(),
                      'received': lot.received, 'defective': lot.defective, 'remaining': lot.remaining, 'expires_on': lot.expires_on.isoformat(),
                      'days_left': left, 'life_left': max(0, min(100, round(left*100/life))) if life > 0 else 0,
                      'quarantine_reason': lot.quarantine_reason if lot.quarantined else '', 'note': lot.note, 'actions': actions,
                      'cost': {'unit': str(costs[lot.id].unit_cost), 'status': costs[lot.id].status} if lot.id in costs else None,
                      'disposals': [{'id': d.id, 'version': d.version, 'reference': d.reference, 'quantity': d.quantity, 'reason': d.reason,
                                     'way': WAY.get(d.disposition, d.disposition), 'status': d.status, 'status_name': DISPOSAL.get(d.status, d.status),
                                     'actions': (['approve', 'reject'] if d.status == 'pending' else ['execute', 'reject'] if d.status == 'approved' else []) if manager and write else []}
                                    for d in disposals.get(lot.id, [])]})
    live = [i for i in items if i['state'] != 'empty']
    units = lambda k: sum(i['remaining'] for i in live if i['state'] == k)
    return {'items': items, 'summary': {'soon': units('soon'), 'expired': units('expired'), 'quarantine': units('quarantine'), 'ok': units('ok'),
            'pending': sum(1 for i in items for d in i['disposals'] if d['status'] in ('pending', 'approved'))},
            'soon_days': soon, 'today': day.isoformat(), 'can': {'write': write, 'approve': manager and write, 'costs': 'finance.read' in perms}}
