"""Suppliers on one screen: where each one is in the funnel from first contact
to regular work, its terms, quotes with the full cost of a unit, samples,
open orders and the contract. Writes go through the /suppliers endpoints,
except terms, which are edited here."""
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from ..models import SKU
from ..workspace_models import Supplier, Quote, PurchaseOrder, Receipt
from ..sample_models import SupplierSample
from ..contract_models import SupplierContract
from ..security import permissions
from .operations import claim, owned, money
from .supplier_quote_page import quote_totals
from .audit import log
from .pipeline_v2 import num

STATUS = {'found': 'Найден', 'rfq': 'Запрос КП', 'quoted': 'КП получено', 'samples': 'Образцы', 'evaluation': 'Оценка', 'contract': 'Договор', 'active': 'Работаем', 'blocked': 'Заблокирован'}
NEXT = {'found': ('rfq', 'Запрос КП отправлен', 'Отправить запрос коммерческого предложения'), 'rfq': ('quoted', 'КП получено', 'Ждём КП — внесите предложение, когда придёт'),
        'quoted': ('samples', 'Запросили образцы', 'Сравнить КП и запросить образцы'), 'samples': ('evaluation', 'Образцы на оценке', 'Получить и оценить образцы'),
        'evaluation': ('contract', 'Готовим договор', 'Решить по итогам оценки'), 'contract': ('active', 'Договор подписан', 'Подписать договор'), 'blocked': ('found', 'Разблокировать', '')}
CONTRACT = {'draft': 'черновик', 'review': 'на проверке', 'approved': 'согласован', 'signed': 'подписан', 'rejected': 'отклонён'}
OPEN_ORDERS = ('draft', 'approved', 'in_transit')


def listing(db, user):
    tenant = user['tenant_id']
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    orders = list(db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant)))
    receipts = list(db.scalars(select(Receipt).where(Receipt.tenant_id == tenant)))
    quotes = list(db.scalars(select(Quote).where(Quote.tenant_id == tenant).order_by(Quote.created_at.desc())))
    samples = list(db.scalars(select(SupplierSample).where(SupplierSample.tenant_id == tenant)))
    contracts = list(db.scalars(select(SupplierContract).where(SupplierContract.tenant_id == tenant).order_by(SupplierContract.created_at)))
    allowed = permissions(user)
    items = []
    for s in db.scalars(select(Supplier).where(Supplier.tenant_id == tenant).order_by(Supplier.name)):
        mine = [o for o in orders if o.supplier_id == s.id]
        ids = {o.id for o in mine}
        facts = [r for r in receipts if r.order_id in ids]
        received, defects = sum(r.received for r in facts), sum(r.defective for r in facts)
        open_orders = [o for o in mine if o.status in OPEN_ORDERS]
        offer = []
        for q in (q for q in quotes if q.supplier_id == s.id):
            total, unit = quote_totals(q)
            sku = skus.get(q.sku_id)
            offer.append({'id': q.id, 'sku_id': q.sku_id, 'sku_name': sku.name if sku else 'Товар удалён', 'sku_code': sku.code if sku else '', 'quantity': q.quantity,
                          'unit_price': num(q.unit_price), 'currency': q.currency, 'unit_rub': num(unit) if unit is not None else None, 'total_rub': num(total),
                          'rate_date': q.rate_date.isoformat(), 'source': q.source})
        mine_samples = [x for x in samples if x.supplier_id == s.id]
        contract = next((c for c in reversed(contracts) if c.supplier_id == s.id), None)
        step = NEXT.get(s.status)
        moves = ([{'status': step[0], 'label': step[1]}] if step else []) + ([{'status': 'blocked', 'label': 'Заблокировать'}] if s.status != 'blocked' else [])
        items.append({'id': s.id, 'name': s.name, 'country': s.country, 'language': s.language, 'lead_days': s.lead_days, 'moq': s.moq, 'pack_size': s.pack_size,
                      'status': s.status, 'status_label': STATUS.get(s.status, s.status), 'version': s.version, 'next': step[2] if step else '', 'moves': moves,
                      'quality': num(money(100 - Decimal(defects) / received * 100)) if received else None, 'received': received,
                      'quotes': offer, 'samples': {'open': sum(x.status not in ('accepted', 'rejected') for x in mine_samples), 'accepted': sum(x.status == 'accepted' for x in mine_samples), 'rejected': sum(x.status == 'rejected' for x in mine_samples)},
                      'orders': {'open': len(open_orders), 'sum': num(sum((o.quantity * o.unit_cost for o in open_orders), Decimal(0))), 'all': len(mine)},
                      'contract': CONTRACT.get(contract.status, contract.status) if contract else None})
    products = [{'id': p.id, 'name': p.name, 'code': p.code} for p in sorted(skus.values(), key=lambda p: (p.status != 'draft', p.name)) if p.status != 'archived']
    return {'items': items, 'statuses': [{'key': k, 'label': v, 'count': sum(i['status'] == k for i in items)} for k, v in STATUS.items()], 'products': products,
            'can': {'write': 'suppliers.write' in allowed, 'samples': 'samples.read' in allowed}}


def terms(db, user, supplier_id, body):
    s = owned(db, Supplier, supplier_id, user['tenant_id'])
    keys = ('country', 'language', 'lead_days', 'moq', 'pack_size')
    before = {k: getattr(s, k) for k in keys}
    claim(db, s, body.version)
    for k in keys: setattr(s, k, getattr(body, k))
    after = {k: getattr(s, k) for k in keys}
    log(db, user, 'supplier.terms_changed', {'id': s.id, 'before': {k: v for k, v in before.items() if after[k] != v}, 'after': {k: v for k, v in after.items() if before[k] != v}})
    return {'id': s.id, 'version': s.version}
