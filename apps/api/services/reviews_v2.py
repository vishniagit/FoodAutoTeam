"""Buyer reviews loaded from marketplaces: what to answer and how products are rated."""
from .marketplace_reports import today as moscow_today
from datetime import timedelta
from decimal import Decimal
from . import product_names
from sqlalchemy import select
from ..models import SKU, now
from ..workspace_models import Review
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceStream as Stream
from .money_v2 import catalog, PROVIDERS
from .review_replies_v2 import templates, suggest

OPEN = ('new', 'draft', 'escalated')


def overview(db, user, provider_filter='all', start=None, end=None, *, include_items=False):
    tenant = user['tenant_id']
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    offers, skus, photos = catalog(db, tenant)
    facts = {(accounts[a].provider, s): (day, raw, offers.get((a, external))) for a, s, day, raw, external in db.execute(select(Fact.account_id, Fact.source_id, Fact.day, Fact.raw, Fact.external_sku).where(
        Fact.tenant_id == tenant, Fact.kind == 'reviews')) if a in accounts}
    channel_provider = {'WB': 'wb', 'Ozon': 'ozon'}
    since = moscow_today()-timedelta(days=30)
    items, ratings = [], {}
    by_code = {t.code: t for t in templates(db, tenant)}
    reviews = list(db.scalars(select(Review).where(Review.tenant_id == tenant)))
    if provider_filter != 'all': reviews = [r for r in reviews if channel_provider.get(r.channel) == provider_filter]
    # Products without a marketplace offer (added by hand) are not in the catalog links.
    missing = {r.sku_id for r in reviews if r.sku_id and r.sku_id not in skus}
    if missing: skus = {**skus, **{s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_(missing)))}}
    for r in reviews:
        day, raw, offer = facts.get((channel_provider.get(r.channel, ''), r.source_id), (None, {}, None))
        when = day or r.created_at.date()
        if start and when < start or end and when > end: continue
        details = (raw or {}).get('productDetails') or {}
        product = skus.get(offer.sku_id if offer and offer.sku_id else r.sku_id)
        item = {'id': r.id, 'channel': r.channel, 'rating': r.rating, 'text': r.text, 'status': r.status, 'safety_flag': r.safety_flag,
                'day': str(day) if day else str(r.created_at.date()), 'answer': ((raw or {}).get('answer') or {}).get('text') or None,
                'sku_id': product.id if product else None,
                'name': product_names.display(product.name if product else None, offer.name if offer else None, product_names.fact_title(raw or {})),
                'code': product.code if product else details.get('supplierArticle') or '', 'photo_url': photos.get(product.id) if product else None,
                'version': r.version, 'draft': r.draft or None}
        if r.status in OPEN:
            item['suggestion'] = suggest(by_code, r.id, r.rating, r.text, r.safety_flag, product.name if product else details.get('productName') or 'Товар не связан')
        items.append(item)
        if product and day and day >= since:
            b = ratings.setdefault(product.id, [0, 0, 0])
            b[0] += 1; b[1] += r.rating; b[2] += 1 if r.rating <= 3 else 0
    open_items = [i for i in items if i['status'] in OPEN]
    # Safety first, then the lowest rating, newest first within a rating.
    open_items.sort(key=lambda i: i['day'], reverse=True)
    open_items.sort(key=lambda i: (not i['safety_flag'], i['rating']))
    answered = sorted((i for i in items if i['status'] not in OPEN), key=lambda i: i['day'], reverse=True)[:100]
    products = sorted(({'id': id, 'name': skus[id].name, 'code': skus[id].code, 'photo_url': photos.get(id), 'reviews': b[0],
                        'average': str((Decimal(b[1])/b[0]).quantize(Decimal('.01'))), 'negative': b[2]} for id, b in ratings.items() if id in skus),
                      key=lambda p: (Decimal(p['average']), -p['reviews']))
    from .marketplace_source_state import sources as source_states
    sources = [s for s in source_states(db, tenant, 'reviews') if s['provider'] in ('wb','ozon') and (provider_filter == 'all' or s['provider'] == provider_filter)]
    last30 = [i for i in items if i['day'] >= str(since)]
    return {**({'items': items} if include_items else {}), 'sources': sources, 'open': open_items, 'answered': answered, 'products': products,
            'summary': {'open': len(open_items), 'negative_open': sum(1 for i in open_items if i['rating'] <= 3), 'safety_open': sum(1 for i in open_items if i['safety_flag']),
                        'average_30': str((Decimal(sum(i['rating'] for i in last30))/len(last30)).quantize(Decimal('.01'))) if last30 else None, 'count_30': len(last30)}}
