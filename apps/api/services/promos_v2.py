"""WB promo calendar: current and upcoming promos, how many of our items
take part and how many could. Read-only; joining is done in the WB cabinet."""
from datetime import datetime, timezone
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceStream as Stream


def moment(value):
    try: return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError: return None


def short(text, limit=400):
    """WB descriptions run long: cut at a word with an ellipsis."""
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rsplit(' ', 1)[0].rstrip(' ,.;:')+'…'


def overview(db, user):
    tenant = user['tenant_id']
    accounts = [a.id for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == 'wb'))]
    stream = db.scalar(select(Stream).where(Stream.tenant_id == tenant, Stream.kind == 'promos', Stream.account_id.in_(accounts or [''])))
    current = datetime.now(timezone.utc)
    items = []
    for f in db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.kind == 'promos', Fact.account_id.in_(accounts or ['']))):
        raw = f.raw or {}
        start, end = moment(raw.get('startDateTime')), moment(raw.get('endDateTime'))
        if end and end < current: continue
        number = lambda key: int(raw.get(key) or 0)
        items.append({'id': f.source_id, 'name': raw.get('name') or '', 'description': short(raw.get('description') or ''),
                      'advantages': [str(a) for a in raw.get('advantages') or []][:6], 'start': start.isoformat() if start else None, 'end': end.isoformat() if end else None,
                      'status': 'now' if start and start <= current else 'soon', 'auto': raw.get('type') == 'auto',
                      'in_total': number('inPromoActionTotal'), 'in_stock': number('inPromoActionLeftovers'),
                      'out_total': number('notInPromoActionTotal'), 'out_stock': number('notInPromoActionLeftovers'),
                      'participation': raw.get('participationPercentage'), 'excluded': number('exceptionProductsCount'),
                      'ranging': [{'condition': r.get('condition'), 'rate': r.get('participationRate'), 'boost': r.get('boost')} for r in raw.get('ranging') or []]})
    items.sort(key=lambda p: (p['status'] != 'now', p['start'] or ''))
    now_items = [p for p in items if p['status'] == 'now']
    return {'items': items, 'enabled': bool(stream and stream.enabled), 'updated_at': stream.last_success_at if stream else None,
            'error': stream.error if stream else None, 'next_request_at': stream.next_request_at if stream else None,
            # Counts per promo overlap (one item can be in several), so the
            # summary counts promos, not items.
            'summary': {'now': len(now_items), 'soon': len(items)-len(now_items), 'in_now': sum(p['in_total'] for p in now_items),
                        'thin': sum(1 for p in items if (p['participation'] or 0) < 10 and p['out_stock'])},
            'limitation': 'Акции Ozon — в «Ценах»: у каждого товара видно, в каких акциях Ozon он участвует.'}
