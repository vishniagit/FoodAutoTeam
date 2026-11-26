"""WB advertising: spend by product and campaign against sales (ДРР —
ad spend as a share of revenue). Read-only; campaigns are run in the WB
cabinet."""
from datetime import timedelta
from decimal import Decimal
from . import product_names
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceStream as Stream
from .marketplace_reports import today as moscow_today
from .money_v2 import catalog

WEEK, DAYS = 7, 28


def share(part, whole):
    return str((part*100/whole).quantize(Decimal('.1'))) if whole else None


def overview(db, user, provider='all', since=None, until=None):
    tenant = user['tenant_id']
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == 'wb'))}
    if provider not in ('all','wb'): accounts = {}
    offers, skus, photos = catalog(db, tenant)
    stream = db.scalar(select(Stream).where(Stream.tenant_id == tenant, Stream.kind == 'ads', Stream.account_id.in_(accounts or [''])))
    end = until or moscow_today()-timedelta(days=1)
    week = since or end-timedelta(days=WEEK-1)
    before = week-(end-week)-timedelta(days=1)
    first = before if since else end-timedelta(days=DAYS-1)

    def key(account_id, nm):
        offer = offers.get((account_id, nm))
        return offer.sku_id if offer and offer.sku_id else 'wb:'+nm
    products, campaigns, days = {}, {}, {}
    for f in db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.kind == 'ads', Fact.account_id.in_(accounts or ['']), Fact.day >= first, Fact.day <= end)):
        raw, spend = f.raw or {}, f.amount or Decimal(0)
        d = days.setdefault(str(f.day), {'day': str(f.day), 'spend': Decimal(0), 'orders': 0})
        d['spend'] += spend; d['orders'] += f.quantity or 0
        if f.day < before: continue
        current = f.day >= week
        k = key(f.account_id, f.external_sku)
        p = products.setdefault(k, {'key': k, 'nm_ids': set(), 'name': raw.get('name') or '', 'spend': Decimal(0), 'spend_before': Decimal(0),
                                    'views': 0, 'clicks': 0, 'orders': 0, 'ads_revenue': Decimal(0), 'campaigns': set()})
        c = campaigns.setdefault(f.category, {'id': f.category, 'name': raw.get('campaign_name') or raw.get('advert_name') or '', 'spend': Decimal(0), 'spend_before': Decimal(0), 'views': 0, 'clicks': 0,
                                              'orders': 0, 'ads_revenue': Decimal(0), 'products': set(), 'last_day': None})
        if not c['name']: c['name']=raw.get('campaign_name') or raw.get('advert_name') or ''
        p['nm_ids'].add(f.external_sku)
        if not current:
            p['spend_before'] += spend; c['spend_before'] += spend
            continue
        p['campaigns'].add(f.category); c['products'].add(k)
        for target in (p, c):
            target['spend'] += spend; target['views'] += int(raw.get('views') or 0); target['clicks'] += int(raw.get('clicks') or 0)
            target['orders'] += f.quantity or 0; target['ads_revenue'] += Decimal(str(raw.get('sum_price') or 0))
        if spend: c['last_day'] = max(c['last_day'] or str(f.day), str(f.day))
    # Revenue of the same products on WB for the week (seller price of sales).
    revenue = {}
    for account_id, nm, amount in db.execute(select(Fact.account_id, Fact.external_sku, Fact.amount).where(
            Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.account_id.in_(accounts or ['']), Fact.day >= week, Fact.day <= end)):
        k = key(account_id, nm)
        revenue[k] = revenue.get(k, Decimal(0))+abs(amount or 0)
    items = []
    for p in products.values():
        # Only what advertised or sold from ads this week; last week stays in totals.
        if not p['spend'] and not p['orders']: continue
        sku = skus.get(p['key'])
        r = revenue.get(p['key'], Decimal(0))
        items.append({'id': p['key'] if sku else None, 'name': product_names.display(sku.name if sku else None, p['name'], 'WB '+', '.join(sorted(p['nm_ids']))),
                      'code': sku.code if sku else '', 'photo_url': photos.get(p['key']) if sku else None, 'nm_ids': sorted(p['nm_ids']),
                      'spend': str(p['spend'].quantize(Decimal('.01'))), 'spend_before': str(p['spend_before'].quantize(Decimal('.01'))),
                      'views': p['views'], 'clicks': p['clicks'], 'ctr': share(Decimal(p['clicks']), Decimal(p['views'])),
                      'cpc': str((p['spend']/p['clicks']).quantize(Decimal('.1'))) if p['clicks'] else None,
                      'orders': p['orders'], 'cpo': str((p['spend']/p['orders']).quantize(Decimal('.01'))) if p['orders'] and p['spend'] else None,
                      'ads_revenue': str(p['ads_revenue'].quantize(Decimal('.01'))), 'revenue': str(r.quantize(Decimal('.01'))),
                      'drr': share(p['spend'], r), 'campaigns': sorted(p['campaigns'])})
    items.sort(key=lambda i: -Decimal(i['spend']))
    campaign_list = [{**c, 'spend': str(c['spend'].quantize(Decimal('.01'))), 'spend_before': str(c['spend_before'].quantize(Decimal('.01'))),
                      'ads_revenue': str(c['ads_revenue'].quantize(Decimal('.01'))), 'products': len(c['products']),
                      'cpo': str((c['spend']/c['orders']).quantize(Decimal('.01'))) if c['orders'] and c['spend'] else None,
                      'drr_ads': share(c['spend'], c['ads_revenue'])} for c in campaigns.values() if c['spend'] or c['orders']]
    campaign_list.sort(key=lambda c: -Decimal(c['spend']))
    spend = sum((Decimal(i['spend']) for i in items), Decimal(0))
    total_revenue = sum(revenue.values(), Decimal(0))
    return {'since': str(week), 'until': str(end), 'enabled': bool(stream and stream.enabled), 'updated_at': stream.last_success_at if stream else None,
            'error': stream.error if stream else None, 'next_request_at': stream.next_request_at if stream else None, 'items': items, 'campaigns': campaign_list,
            'days': [{**d, 'spend': str(d['spend'].quantize(Decimal('.01')))} for d in sorted(days.values(), key=lambda d: d['day'])],
            'summary': {'spend': str(spend.quantize(Decimal('.01'))), 'spend_before': str(sum((p['spend_before'] for p in products.values()), Decimal(0)).quantize(Decimal('.01'))),
                        'revenue': str(total_revenue.quantize(Decimal('.01'))), 'drr': share(spend, total_revenue),
                        'orders': sum(i['orders'] for i in items), 'campaigns': sum(1 for c in campaign_list if Decimal(c['spend']) > 0)},
            'limitation': 'Статистика Ozon Performance пока не подключена к загрузкам рекламы.'}
