"""Shipments to marketplace warehouses on one screen: every plan with what is
planned, sent and accepted, its history and the next step. Records are manual:
nothing is sent to marketplaces and stock does not move. Writes go through the
/shipment-plans endpoints."""
from ..security import effective_roles
from sqlalchemy import select
from ..models import SKU
from ..marketplace_work_models import MarketplaceAccount
from ..shipment_models import ShipmentPlan as Plan, ShipmentEvidence as Evidence
from ..security import permissions
from .marketplace_reports import today as moscow_today

STATUS = {'planned': 'Готовим', 'sent': 'Отправлено', 'final': 'Принято', 'cancelled': 'Отменён'}
ACTIONS = {'create': 'План создан', 'revise': 'План изменён', 'sent': 'Отправлено', 'accepted': 'Принято', 'cancel': 'Отменён'}
CHANNELS = {'wb': 'WB', 'ozon': 'Ozon'}


def status(p):
    if p.cancelled: return 'cancelled'
    if p.accepted_final: return 'final'
    return 'sent' if p.sent_units else 'planned'


def listing(db, user):
    tenant = user['tenant_id']
    can_write = 'procurement.write' in permissions(user) and bool(effective_roles(user) & {'logistician', 'head', 'admin'})
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    plans = list(db.scalars(select(Plan).where(Plan.tenant_id == tenant).order_by(Plan.planned_on.desc(), Plan.created_at.desc()).limit(300)))
    history = {}
    for e in db.scalars(select(Evidence).where(Evidence.tenant_id == tenant, Evidence.plan_id.in_([p.id for p in plans])).order_by(Evidence.version)):
        snap = e.snapshot if isinstance(e.snapshot, dict) else {}
        d = snap.get('declaration') or {}
        history.setdefault(e.plan_id, []).append({'action': e.action, 'label': ACTIONS.get(e.action, e.action), 'at': e.created_at.isoformat(),
            'units': d.get('units'), 'observed_on': d.get('observed_on'), 'final': bool(d.get('accepted_final')),
            'document': snap.get('source_ref', ''), 'note': snap.get('source_note', '')})
    today = moscow_today()
    items = []
    for p in plans:
        sku = skus.get(p.sku_id)
        key = status(p)
        current = bool(sku) and sku.version == p.sku_version and sku.status not in ('paused', 'archived')
        late = key == 'planned' and p.planned_on < today
        gap = key == 'final' and p.accepted_units < p.sent_units
        actions = []
        if key == 'planned':
            next_ = 'Товар изменился после планирования — обновите план перед отправкой' if not current else 'Срок отгрузки прошёл — отправьте или перенесите' if late else 'Собрать и отправить, затем отметить отправку'
            actions = (['sent'] if current else []) + (['revise'] if sku and sku.status not in ('paused', 'archived') else []) + ['cancel']
        elif key == 'sent':
            next_ = 'Отметить приёмку на складе площадки' if p.sent_units == p.planned_units else 'Отметить приёмку или досылку остатка'
            actions = (['sent'] if current and p.sent_units < p.planned_units else []) + ['accepted']
        elif gap:
            next_ = f'Принято меньше, чем отправлено, на {p.sent_units-p.accepted_units} шт. — логисту поставлена задача на сверку'
        else:
            next_ = ''
        items.append({'id': p.id, 'version': p.version, 'status': key, 'stage': STATUS[key], 'next': next_, 'late': late, 'gap': gap, 'task_id': p.task_id,
            'sku_id': p.sku_id, 'sku_name': sku.name if sku else 'Товар удалён', 'sku_code': sku.code if sku else '', 'sku_version': sku.version if sku else None,
            'source_current': current, 'channel': p.channel, 'account_label': p.account_label, 'origin_label': p.origin_label,
            'destination_label': p.destination_label, 'declared_slot': p.declared_slot, 'planned_on': p.planned_on.isoformat(),
            'planned_units': p.planned_units, 'sent_units': p.sent_units, 'accepted_units': p.accepted_units,
            'actions': actions if can_write else [], 'history': history.get(p.id, [])})
    # Open plans first, earliest shipping day first; finished ones after, latest first.
    opened = sorted((i for i in items if i['status'] in ('planned', 'sent')), key=lambda i: i['planned_on'])
    done = sorted((i for i in items if i['status'] not in ('planned', 'sent')), key=lambda i: i['planned_on'], reverse=True)
    accounts = [{'channel': CHANNELS[a.provider], 'label': a.label} for a in db.scalars(select(MarketplaceAccount).where(
        MarketplaceAccount.tenant_id == tenant, MarketplaceAccount.provider.in_(CHANNELS)).order_by(MarketplaceAccount.label))]
    products = sorted(({'id': s.id, 'name': s.name, 'code': s.code, 'version': s.version} for s in skus.values() if s.status not in ('paused', 'archived')), key=lambda s: s['name'])
    return {'items': opened + done, 'statuses': [{'key': k, 'label': v, 'count': sum(i['status'] == k for i in items)} for k, v in STATUS.items()],
            'accounts': accounts, 'products': products, 'today': today.isoformat(), 'can': {'write': can_write}}
