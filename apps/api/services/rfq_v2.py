"""Requests for quotes on one screen: each request with its stage, deadline,
the text to send and what happened. Sending is manual; the system records
it. Writes go through the /rfqs endpoints."""
from sqlalchemy import select
from ..models import SKU, now
from ..workspace_models import Supplier, Quote
from ..rfq_models import RFQRequest, RFQEvent
from ..security import permissions
from .rfq import utc
from .supplier_quote_page import quote_totals
from .pipeline_v2 import num

STATUS = {'draft': 'Черновик', 'waiting': 'Ждём ответ', 'responded': 'Ответ получен', 'closed': 'Закрыт', 'cancelled': 'Отменён'}
NEXT = {'draft': 'Скопировать текст, отправить поставщику и отметить отправку', 'waiting': 'Ждём ответ до срока; когда придёт — записать', 'responded': 'Сравнить предложение и закрыть запрос'}
EVENTS = {'created': 'Создан черновик', 'draft_updated': 'Черновик обновлён', 'outgoing': 'Отправлен', 'incoming': 'Получен ответ', 'close': 'Закрыт', 'cancel': 'Отменён'}


def listing(db, user):
    tenant = user['tenant_id']
    suppliers = {s.id: s for s in db.scalars(select(Supplier).where(Supplier.tenant_id == tenant))}
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    rows = list(db.scalars(select(RFQRequest).where(RFQRequest.tenant_id == tenant).order_by(RFQRequest.created_at.desc()).limit(200)))
    events = {}
    for e in db.scalars(select(RFQEvent).where(RFQEvent.tenant_id == tenant, RFQEvent.request_id.in_([r.id for r in rows])).order_by(RFQEvent.created_at, RFQEvent.id)):
        events.setdefault(e.request_id, []).append(e)
    quotes = list(db.scalars(select(Quote).where(Quote.tenant_id == tenant).order_by(Quote.created_at.desc())))
    moment = now()
    items = []
    for r in rows:
        supplier, sku = suppliers.get(r.supplier_id), skus.get(r.sku_id)
        snap = r.source_snapshot or {}
        stale = r.status in ('draft', 'waiting', 'responded') and (not supplier or not sku or supplier.version != snap.get('supplier', {}).get('version') or sku.version != snap.get('sku', {}).get('version'))
        offers = []
        for q in quotes:
            if q.supplier_id == r.supplier_id and q.sku_id == r.sku_id:
                _, unit = quote_totals(q)
                offers.append({'id': q.id, 'label': f'{q.quantity} шт. · {num(q.unit_price)} {q.currency} · за ед. {num(unit)} ₽ · {q.source}'})
        history = [{'kind': e.kind, 'label': EVENTS.get(e.kind, e.kind), 'at': utc(e.occurred_at).isoformat(), 'source': e.source, 'note': e.note,
                    'unit_rub': (e.data or {}).get('quote', {}).get('unit_tco')} for e in events.get(r.id, [])]
        items.append({'id': r.id, 'version': r.version, 'status': r.status, 'stage': STATUS.get(r.status, r.status), 'next': ('Поставщик или товар изменились — обновить черновик' if r.status == 'draft' else 'Источники изменились — для новой отправки создайте новый запрос') if stale else NEXT.get(r.status, ''),
                      'supplier_id': r.supplier_id, 'supplier_name': supplier.name if supplier else snap.get('supplier', {}).get('name', ''), 'blocked': bool(supplier and supplier.status == 'blocked'),
                      'sku_id': r.sku_id, 'sku_name': sku.name if sku else snap.get('sku', {}).get('name', ''), 'sku_code': sku.code if sku else '',
                      'quantity': r.quantity, 'deadline_at': utc(r.deadline_at).isoformat(), 'late': r.status == 'waiting' and utc(r.deadline_at) < moment,
                      'cycle': r.cycle, 'text': r.text, 'conditions': r.conditions, 'conditions_source': r.conditions_source, 'stale': stale,
                      'supplier_version': supplier.version if supplier else None, 'sku_version': sku.version if sku else None, 'quotes': offers, 'history': history})
    return {'items': items, 'statuses': [{'key': k, 'label': v, 'count': sum(i['status'] == k for i in items)} for k, v in STATUS.items()],
            'suppliers': [{'id': s.id, 'name': s.name, 'version': s.version, 'moq': s.moq} for s in sorted(suppliers.values(), key=lambda s: s.name) if s.status != 'blocked'],
            'products': [{'id': p.id, 'name': p.name, 'code': p.code, 'version': p.version} for p in sorted(skus.values(), key=lambda p: (p.status != 'draft', p.name)) if p.status != 'archived'],
            'can': {'write': 'suppliers.write' in permissions(user)}}
