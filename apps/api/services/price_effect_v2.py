"""Selling price and units by week, and what sales did after a price change.

Prices come from the sales themselves, as on the price page: the seller
price is the one the seller set (WB after the seller's discount), the buyer
price is what the buyer paid after the marketplace's own discount. Weeks are
full weeks ending yesterday.

A price change is a step of at least 5 % in the seller price between the
week before and the week after a change week; the change week itself mixes
both prices and is left out of the comparison. The change week is the first week off a level that held the week before
(within 3 %), and the new level must hold the week after too, so a one-week
promotion is not a change. Units
and revenue per week are compared over up to two weeks on each side. A
change in the last week has no «after» yet and is listed as too early to
judge. Products selling under 5 units a week before the change are left
out: a few units either way read as huge swings.

The whole marketplace moves too (season, its own promotions), so each change
is set against the marketplace's revenue (all its sales) over the same weeks: the verdict is
on the product's revenue relative to the marketplace — 5 % or more better or
worse, or about the same. Promotions, ads and stock-outs of the product
itself still move its sales, so this is a hint, not a proof. The buyer price on both sides shows whether buyers saw
the change: a marketplace discount can absorb a seller's rise.
"""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select, func
from . import calc_settings
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from .money_v2 import catalog, PROVIDERS
from .prices_v2 import ozon_units
from .marketplace_reports import today as moscow_today
from .sales_coverage import SalesCoverage
from .price_effect_conclusions import conclusion

WEEKS = calc_settings.PARAMETERS['channels.effect_weeks'].default
STEP = Decimal(calc_settings.PARAMETERS['channels.effect_step_pct'].default) / 100
HOLD = Decimal(calc_settings.PARAMETERS['channels.effect_hold_pct'].default) / 100
SIDE = calc_settings.PARAMETERS['channels.effect_side'].default
ZERO = Decimal(0)


def raw_sales_days(db, tenant, start, until, sku_id=None, active_only=False, *, by_offer=False, provider='all'):
    """Observed sales by product, marketplace and day; account-specific links."""
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant,
        *([] if provider == 'all' else [Account.provider == provider])))}
    # Resolve the same account-specific links while selecting only the fields used here.
    from ..models import SKU
    link_query = select(Offer.account_id, Offer.external_sku, Offer.sku_id).join(
        SKU, (SKU.id == Offer.sku_id) & (SKU.tenant_id == Offer.tenant_id)).where(
        Offer.tenant_id == tenant, Offer.account_id.in_(accounts))
    if sku_id:
        link_query = link_query.where(Offer.sku_id == sku_id)
    if active_only:
        link_query = link_query.where(SKU.status == 'active')
    offers = {(account, external): sku for account, external, sku in db.execute(link_query)}
    out = {}
    query = select(Fact.account_id, Fact.external_sku, Fact.day, Fact.quantity, Fact.raw).where(
        Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.category == 'sale', Fact.day >= start, Fact.day <= until)
    if not offers:
        return {}
    from sqlalchemy import tuple_
    query = query.where(tuple_(Fact.account_id, Fact.external_sku).in_(offers))
    for account_id, external, day, quantity, raw in db.execute(query):
        account, sku = accounts[account_id], offers[(account_id, external)]
        raw = raw or {}
        if account.provider == 'ym':
            units = abs(quantity or 0)
            from .yandex_market import compensated  # Market pays back its discounts: the seller sold before them.
            seller = abs(Decimal(str(raw.get('deliveredPriceSumWithVatAndDiscounts') or 0)))+compensated(raw, units)
            buyer = ZERO  # Realization does not establish the buyer's price.
        elif account.provider == 'wb':
            units = abs(quantity or 0) or 1
            seller = abs(Decimal(str(raw.get('priceWithDisc') or 0)))*units
            buyer = abs(Decimal(str(raw.get('finishedPrice') or 0)))*units
        else:
            units, seller, buyer, _ = ozon_units(raw, external)
        if not units or not seller: continue
        key = (account.id, external) if by_offer else (sku, account.provider)
        bucket = out.setdefault(key, {}).setdefault(day, [0, ZERO, ZERO])
        bucket[0] += units; bucket[1] += seller; bucket[2] += buyer
    return out


def sales_days(db, tenant, start, until, sku_id=None, active_only=False, *, provider='all'):
    """Normalized price evidence, built with the facts worker, never accrual prices."""
    from ..report_models import FactSKUDay as Daily
    from ..models import SKU
    query = select(Offer.sku_id, Account.provider, Daily.day, func.sum(Daily.seller_units),
                   func.sum(Daily.seller_amount), func.sum(Daily.buyer_amount)).select_from(Daily).join(
        Offer, (Offer.tenant_id == Daily.tenant_id) & (Offer.account_id == Daily.account_id) & (Offer.external_sku == Daily.offer)).join(
        SKU, (SKU.id == Offer.sku_id) & (SKU.tenant_id == Daily.tenant_id)).join(
        Account, (Account.id == Daily.account_id) & (Account.tenant_id == Daily.tenant_id)).where(
        Daily.tenant_id == tenant, Daily.day >= start, Daily.day <= until)
    if sku_id:
        query = query.where(Offer.sku_id == sku_id)
    if active_only:
        query = query.where(SKU.status == 'active')
    if provider != 'all':
        query = query.where(Account.provider == provider)
    # Before the first rebuild, retain the legacy evidence and never invent zeros.
    period = (Daily.tenant_id == tenant, Daily.day >= start, Daily.day <= until)
    ready, missing = db.execute(select(
        select(Daily.id).where(*period, Daily.seller_units.is_not(None)).exists(),
        select(Daily.id).where(*period, Daily.seller_units.is_(None)).exists(),
    )).one()
    if not ready or missing:
        return raw_sales_days(db, tenant, start, until, sku_id, active_only, provider=provider)
    result = {}
    for sku, provider, day, units, seller, buyer in db.execute(query.group_by(Offer.sku_id, Account.provider, Daily.day)):
        if units and seller:
            result.setdefault((sku, provider), {})[day] = [int(units), seller, buyer or ZERO]
    return result


def weekly(db, tenant, until, weeks=None, sku_id=None, active_only=False, *, provider='all'):
    """{(sku_id, provider): [[units, seller sum, buyer sum] per week]}."""
    if weeks is None:
        weeks = calc_settings.get(db, tenant, 'channels.effect_weeks', provider)
    start = until-timedelta(days=7*weeks-1)
    out = {}
    for key, days in sales_days(db, tenant, start, until, sku_id, active_only, provider=provider).items():
        rows = out.setdefault(key, [[0, ZERO, ZERO] for _ in range(weeks)])
        for day, values in days.items():
            bucket = rows[(day-start).days//7]
            for i, value in enumerate(values): bucket[i] += value
    return out, start


def market_weeks(db, tenant, start, until, weeks=WEEKS, *, providers=None):
    """{provider: [revenue per week]} of all sales on each marketplace, summed in the database."""
    accounts = {a.id: a.provider for a in db.scalars(select(Account).where(Account.tenant_id == tenant,
        *([Account.provider.in_(providers)] if providers is not None else [])))}
    if not accounts:
        return {}
    out = {}
    for account_id, day, amount in db.execute(select(Fact.account_id, Fact.day, func.sum(func.abs(Fact.amount))).where(
            Fact.tenant_id == tenant, Fact.account_id.in_(accounts), Fact.kind == 'sales', Fact.category == 'sale',
            Fact.day >= start, Fact.day <= until).group_by(Fact.account_id, Fact.day)):
        out.setdefault(accounts[account_id], [ZERO]*weeks)[(day-start).days//7] += Decimal(str(amount or 0))
    return out


def series(weeks, start):
    """Weeks for people: dates, units and average prices (None without sales)."""
    out = []
    for i, (units, seller, buyer) in enumerate(weeks):
        begin = start+timedelta(days=7*i)
        out.append({'start': str(begin), 'end': str(begin+timedelta(days=6)), 'units': units,
                    'seller': str((seller/units).quantize(Decimal('1'))) if units else None,
                    'buyer': str((buyer/units).quantize(Decimal('1'))) if units and buyer else None})
    return out


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values, ZERO)/len(values) if values else None


def changes(weeks, *, step=STEP, hold=HOLD, side_weeks=SIDE):
    """Price steps in one product's weeks: (week, before, after, units and revenue per week on each side)."""
    price = [(s/u) if u else None for u, s, _ in weeks]
    paid = [(b/u) if u and b else None for u, _, b in weeks]
    found, w, n = [], 1, len(weeks)
    held = lambda a, b: a is not None and b is not None and abs(a/b-1) <= hold
    while w < n:
        before, now = price[w-1], price[w]
        last = w+1 >= n
        after = now if last else price[w+1]
        # The change week is the first one off a level that held the week before;
        # the new level is the next week's and must hold a week too (no promotions).
        if (before is None or now is None or after is None or held(now, before) or abs(after/before-1) < step
                or (w >= 2 and price[w-2] is not None and not held(price[w-2], before))
                or (w+2 < n and price[w+2] is not None and not held(price[w+2], after))):
            w += 1; continue
        # Weeks without sales count as zero on both sides.
        side = list(range(max(0, w-side_weeks), w))
        later = [] if last else list(range(w+1, min(n, w+1+side_weeks)))
        units = lambda idx: mean([Decimal(weeks[i][0]) for i in idx])
        revenue = lambda idx: mean([weeks[i][1] for i in idx])
        found.append({'week': w, 'before': before, 'after': after, 'pending': last, 'side': side, 'later': later,
                      'buyer_before': paid[w-1], 'buyer_after': paid[w] if last else paid[w+1],
                      'units_before': units(side), 'units_after': units(later) if later else None,
                      'revenue_before': revenue(side), 'revenue_after': revenue(later) if later else None})
        w += 2
    return found


def change(after, before):
    return round(float((after-before)*100/before), 1) if after is not None and before else None


def relative(own, market):
    """The product's change against the marketplace's, in percent: +10 % while the marketplace fell 10 % is +22 %."""
    if own is None or market is None or market <= -100: return None
    return round(((100+own)/(100+market)-1)*100, 1)


def verdict(c, versus):
    """What the change did: revenue against the marketplace 5 % or more better or worse, or about the same."""
    if c['pending'] or versus is None: return 'early'
    return 'better' if versus >= 5 else 'worse' if versus <= -5 else 'same'


def settings(db, tenant, provider):
    return {
        'step': calc_settings.get(db, tenant, 'channels.effect_step_pct', provider) / 100,
        'hold': calc_settings.get(db, tenant, 'channels.effect_hold_pct', provider) / 100,
        'side_weeks': calc_settings.get(db, tenant, 'channels.effect_side', provider),
    }


def report(db, user, sku_id=None, *, until=None, evidence=False, provider='all', active_only=None):
    tenant = user['tenant_id']
    until = until or moscow_today()-timedelta(days=1)
    active_only = not sku_id if active_only is None else active_only
    selected = provider
    base_weeks = calc_settings.get(db, tenant, 'channels.effect_weeks', selected)
    durations = {p: calc_settings.get(db, tenant, 'channels.effect_weeks', p)
                 for p in (calc_settings.PROVIDERS if selected == 'all' else (selected,))}
    week_count = max([base_weeks, *durations.values()])
    data, start = weekly(db, tenant, until, weeks=week_count, sku_id=sku_id, active_only=active_only, provider=selected)
    _, skus, photos = catalog(db, tenant)
    # The marketplace's revenue per week, from every sale on it (not only the product asked for).
    market = market_weeks(db, tenant, start, until, week_count, providers={p for _, p in data})
    coverage = SalesCoverage(db, tenant, start, until)
    items = []
    for (sku, provider), weeks in data.items():
        s = skus[sku]
        offset = max(0, len(weeks) - durations.get(provider, base_weeks))
        start_for_provider = start + timedelta(weeks=offset)
        minimum = calc_settings.get(db, tenant, 'channels.effect_min_units', provider)
        m = market.get(provider, [ZERO]*len(weeks))[offset:]
        for c in changes(weeks[offset:], **settings(db, tenant, provider)):
            if c['units_before'] is None or c['units_before'] < minimum: continue
            ours = change(c['revenue_after'], c['revenue_before'])
            theirs = change(mean([m[i] for i in c['later']]), mean([m[i] for i in c['side']])) if c['later'] else None
            versus = relative(ours, theirs)
            begin = start_for_provider+timedelta(days=7*c['week'])
            q = lambda v: str(v.quantize(Decimal('1'))) if v is not None else None
            item = {'id': sku, 'code': s.code, 'name': s.name, 'photo_url': photos.get(sku), 'provider': provider,
                          'channel': PROVIDERS.get(provider, provider), 'week': str(begin), 'week_end': str(begin+timedelta(days=6)),
                          'price_before': q(c['before']), 'price_after': q(c['after']), 'price_change': change(c['after'], c['before']),
                          'buyer_before': q(c['buyer_before']), 'buyer_after': q(c['buyer_after']), 'buyer_change': change(c['buyer_after'], c['buyer_before']),
                          'units_before': str(c['units_before'].quantize(Decimal('.1'))) if c['units_before'] is not None else None,
                          'units_after': str(c['units_after'].quantize(Decimal('.1'))) if c['units_after'] is not None else None,
                          'units_change': change(c['units_after'], c['units_before']),
                          'revenue_before': q(c['revenue_before']), 'revenue_after': q(c['revenue_after']),
                          'revenue_change': ours, 'market_change': theirs, 'versus_market': versus, 'verdict': verdict(c, versus)}
            if evidence:
                item['evidence'] = {key: str(c[raw]) if c[raw] is not None else None
                    for key, raw in (('price_before', 'before'), ('price_after', 'after'),
                                     ('units_before', 'units_before'), ('units_after', 'units_after'),
                                     ('revenue_before', 'revenue_before'), ('revenue_after', 'revenue_after'))}
            complete = bool(c['side'] and c['later']) and all(coverage.complete(provider,
                start_for_provider+timedelta(days=7*min(indices)), start_for_provider+timedelta(days=7*max(indices)+6))
                for indices in (c['side'], c['later']))
            item['conclusion'] = conclusion(item, len(c['side']), len(c['later']), complete)
            items.append(item)
    items.sort(key=lambda i: (i['week'], i['name'], i['provider']), reverse=True)
    out = {'since': str(start), 'until': str(until), 'weeks': week_count, 'step': int(settings(db, tenant, selected)['step']*100),
           'min_units': calc_settings.get(db, tenant, 'channels.effect_min_units', selected), 'items': items, 'active_only': active_only,
           'counts': {v: sum(1 for i in items if i['verdict'] == v) for v in ('better', 'same', 'worse', 'early')}}
    if sku_id:
        out['series'] = [{'provider': p, 'channel': PROVIDERS.get(p, p), 'weeks': series(w[-durations.get(p, base_weeks):], start + timedelta(weeks=max(0, len(w)-durations.get(p, base_weeks))))} for (s, p), w in sorted(data.items(), key=lambda kv: kv[0][1]) if s == sku_id]
    return out
