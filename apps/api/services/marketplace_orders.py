"""Normalize fully downloaded order windows; partial jobs never replace data."""
from datetime import date, datetime
from sqlalchemy import delete
from ..connectors.http import ResponseError
from ..connectors.marketplace_orders import MOSCOW
from ..marketplace_work_models import MarketplaceFact as Fact


def capture(db, job, account, rows):
    from .marketplace_work import save_fact, upsert_offer
    records = {}
    for raw in rows:
        if account.provider == 'wb':
            identity, sku = raw.get('srid'), raw.get('nmId')
            if not identity or not sku or not isinstance(raw.get('isCancel'), bool):
                raise ResponseError('invalid_wb_order')
            try: day = date.fromisoformat(str(raw['date'])[:10])
            except (KeyError, ValueError): raise ResponseError('invalid_order_date') from None
            key = str(identity)
            prior = records.get(key)
            if prior and str(prior[-1].get('lastChangeDate', '')) > str(raw.get('lastChangeDate', '')): continue
            records[key] = (str(sku), day, 'cancelled' if raw['isCancel'] else 'ordered', 1, raw)
        else:
            identity, schema = raw.get('posting_number'), raw.get('_schema')
            products = raw.get('products')
            if not identity or schema not in ('fbo', 'fbs') or not isinstance(products, list) or not products or not isinstance(raw.get('status'), str):
                raise ResponseError('invalid_ozon_order')
            try:
                at = datetime.fromisoformat(str(raw.get('created_at') or raw.get('in_process_at')).replace('Z', '+00:00'))
                if at.tzinfo is None: raise ValueError()
                day = at.astimezone(MOSCOW).date()
            except (ValueError, TypeError): raise ResponseError('invalid_order_date') from None
            for product in products:
                sku, quantity = product.get('sku'), product.get('quantity')
                if not sku or isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
                    raise ResponseError('invalid_order_quantity')
                key = schema+':'+str(identity)+':'+str(sku)
                if key in records and records[key][-1] != raw: raise ResponseError('conflicting_order_pages')
                records[key] = (str(sku), day, 'cancelled' if raw['status'] == 'cancelled' else 'ordered', quantity, raw)
    if account.provider == 'ozon':
        # Both FBO and FBS are complete before removing vanished/cancelled rows.
        db.execute(delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id,
                                     Fact.kind == 'orders', Fact.day >= job.since, Fact.day <= job.until))
        db.flush()
    count = 0
    for identity, (sku, day, category, quantity, raw) in records.items():
        if not job.since <= day <= job.until: continue
        upsert_offer(db, account, sku)
        save_fact(db, job, identity, sku, day, category, None, quantity, raw)
        count += 1
    job.result = {'order_lines': count, 'unit': 'marketplace_unit', 'cancelled_excluded_from_metrics': True}
