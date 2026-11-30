"""Assemble Team View inputs from locally materialized marketplace evidence."""
from collections import defaultdict
from datetime import timedelta
from statistics import mean, median

from sqlalchemy import delete, false, func, or_, select

from ..models import SKU
from ..marketplace_work_models import MarketplaceFact as Raw, MarketplaceOffer as Offer
from ..marketplace_analytics_models import MarketplaceStockDay as StockDay
from ..report_models import FactSKUDay as Fact, BITS
from ..shipment_models import ShipmentPlan
from ..competition_models import CompetitionObservation as Observation, CompetitionWatch as Watch
from . import competition, money_v2
from .insights_v3 import daily_captures, stock_quantities
from .marketplace_analytics_rules import PARAMS, aggregate, total


def external_key(provider, offer, external):
    if provider == 'wb':
        return external
    return (offer.article if offer else '') or external.removeprefix('product:')


def offer_pairs(account_column, offer_column, pairs):
    """Match offer identifiers within their own accounts using one IN per account."""
    by_account = defaultdict(set)
    for account, offer in pairs:
        by_account[account].add(offer)
    return or_(false(), *((account_column == account) & offer_column.in_(sorted(offers))
                         for account, offers in sorted(by_account.items())))


def scope(model, tenant, ids):
    return model.tenant_id == tenant, model.account_id.in_(ids)


def load_offers(db, tenant, ids):
    return {(o.account_id, o.external_sku): o for o in db.scalars(select(Offer).where(*scope(Offer, tenant, ids)))}


def categorized_stock(payload, categories):
    observed = {str(offer): [] for offer in payload.get('offers', [])}
    for row in payload.get('rows', []):
        if row.get('kind') == 'stocks' and row.get('category') in categories:
            observed.setdefault(str(row['sku']), []).append(row.get('quantity'))
    return {key: total(amounts) for key, amounts in observed.items()}


def stock_projection(db, tenant, provider, ids, offers, start, end, p):
    """Build daily stock rows for both the worker and read-only reconciliation."""
    captures = daily_captures(db, tenant, ids, 'stocks', start, end,
                              first_before_hour=p.get('stock_capture_before_hour'))
    for account, day, payload in captures:
        quantities = defaultdict(list)
        links = defaultdict(set)
        categories = p.get('stock_categories')
        observed = categorized_stock(payload, categories) if categories else stock_quantities(payload)
        for external, amount in observed.items():
            offer = offers.get((account, external))
            key = external_key(provider, offer, external)
            quantities[key].append(amount)
            if offer and offer.sku_id:
                links[key].add(offer.sku_id)
        values = []
        for key, amounts in quantities.items():
            amount = total(amounts)
            if amount is not None:
                values.append(dict(tenant_id=tenant, account_id=account, provider=provider, day=day, offer_key=key,
                                   sku_id=next(iter(links[key])) if len(links[key]) == 1 else None,
                                   stock_end=int(amount), in_stock=amount > 0))
        yield account, day, values


def project_stock(db, tenant, provider, ids, offers, start, end, *, replace_period=False):
    base = delete(StockDay).where(*scope(StockDay, tenant, ids))
    if replace_period:
        db.execute(base.where(StockDay.day.between(start, end)))
    changed = 0
    for account, day, values in stock_projection(db, tenant, provider, ids, offers, start, end, PARAMS[provider]):
        if not replace_period:
            db.execute(base.where(StockDay.account_id == account, StockDay.day == day))
        if values:
            db.execute(StockDay.__table__.insert(), values)
        changed += 1
    return changed


def complete(row, field):
    if field == 'gross_sales':
        return complete(row, 'revenue_operational') and complete(row, 'returns_amount')
    bit = BITS['revenue_operational' if field == 'buyer_amount' else field]
    return bool(row and row.complete_mask & bit and row.completeness.get(field) is not False and
                getattr(row, field) is not None)


def fact_revenue(row, field):
    if not complete(row, field):
        return None
    if field == 'gross_sales':
        return float(row.revenue_operational + row.returns_amount)
    return float(getattr(row, field))


def provider_ready(db, tenant, ids, day, field):
    rows = list(db.scalars(select(Fact).where(*scope(Fact, tenant, ids), Fact.grain == 'provider', Fact.day == day)))
    return {r.account_id for r in rows if complete(r, 'units') and complete(r, field)} == set(ids)



def wb_barcodes(db, tenant, ids, start, end, offers):
    codes = defaultdict(set, {key: {str(value) for value in offer.barcodes} for key, offer in offers.items()})
    barcode = Raw.raw['barcode'].as_string()
    query = select(Raw.account_id, Raw.external_sku, barcode).where(
        *scope(Raw, tenant, ids), Raw.kind == 'sales', Raw.day.between(start, end),
        barcode.is_not(None), barcode != '').distinct()
    for account, external, value in db.execute(query):
        codes[account, external].add(str(value))
    return codes

def sold_days(db, tenant, provider, ids, start, end, p, split):
    """Read facts first; fill older missing days from locally retained sales jobs."""
    field = p['revenue_field']
    projections = defaultdict(dict)
    buckets = {}
    for row in db.scalars(select(Fact).where(*scope(Fact, tenant, ids), Fact.day.between(start, end),
                                           Fact.grain.in_(('provider', 'offer'))).execution_options(yield_per=500)):
        if row.grain == 'provider':
            buckets[row.account_id, row.day] = (complete(row, 'units'), complete(row, field))
        elif row.offer:
            projections[row.account_id, row.offer][row.day] = (
                float(row.units) if complete(row, 'units') else None,
                fact_revenue(row, field))
    older = {}
    for account in ids:
        if any((account, start + timedelta(days=i)) not in buckets for i in range((end-start).days + 1)):
            for day, known in money_v2.complete_days(db, tenant, account, 'sales', start, end).items():
                if (account, day) not in buckets:
                    older[account, day] = known
                    buckets[account, day] = (known, known and field != 'revenue')
    if older:
        for (account, _), days in projections.items():
            for day in [day for day in days if older.get((account, day))]:
                del days[day]
    barcodes = defaultdict(set)
    pieces = defaultdict(dict)
    if older or split:
        for account, external, day, qty, amount, category, raw in db.execute(
            select(Raw.account_id, Raw.external_sku, Raw.day, Raw.quantity, Raw.amount, Raw.category, Raw.raw).where(
                *scope(Raw, tenant, ids), Raw.kind == 'sales', Raw.day.between(start, end),
                ).execution_options(yield_per=500)
        ):
            absent = older.get((account, day), False)
            separate = (account, external) in split
            if not absent and not separate:
                continue
            units = abs(qty or 0) if category != 'return' else 0
            if field == 'buyer_amount':
                if provider == 'wb':
                    value = float(raw['finishedPrice']) * units if raw.get('finishedPrice') is not None else None
                else:
                    from .price_effect_v2 import ozon_units
                    _, _, value, _ = ozon_units(raw, external)
                    value = float(value)
            elif field == 'gross_sales':
                value = 0 if category == 'return' else float(amount) if amount is not None else None
            else:
                value = float(amount or 0) if field == 'revenue_operational' else None
            if absent:
                entries = projections[account, external]
                old = entries.get(day, (0, 0))
                entries[day] = old[0] + units, total((old[1], value))
            if separate:
                barcode = str(raw.get('barcode') or '')
                barcodes[account, external].add(barcode)
                entries = pieces[account, external, barcode]
                old = entries.get(day, (0, 0))
                entries[day] = old[0] + units, total((old[1], value))
    return projections, buckets, pieces, barcodes


def current_inputs(db, tenant, provider, accounts, offers, end, start, p, *, live_until=None):
    price, stock, external, index, transit = {}, defaultdict(list), {}, {}, defaultdict(int)
    ids = list(accounts)
    observations = defaultdict(list)
    ranked = select(Observation.id, func.row_number().over(partition_by=Observation.watch_id, order_by=(
        Observation.observed_at.desc(), Observation.created_at.desc(), Observation.id.desc())).label('rank')).where(
        Observation.tenant_id == tenant)
    if live_until is not None:
        ranked = ranked.where(Observation.observed_at < live_until)
    ranked = ranked.subquery()
    for watch, observed in db.execute(select(Watch, Observation).join(Observation, Observation.watch_id == Watch.id)
        .join(ranked, ranked.c.id == Observation.id).where(Watch.tenant_id == tenant, Watch.provider == provider,
            Watch.enabled.is_(True), ranked.c.rank == 1, Observation.available.is_(True), Observation.condition == 'regular')):
        observations[watch.offer_id].append(float(observed.price / watch.rival_quantity * watch.own_quantity))
    kinds = []
    if p.get('price_source') != 'closing_snapshot':
        kinds.append('prices')
    if p.get('stock_capture_before_hour') is None:
        kinds.append('stocks')
    current = select(Raw).where(*scope(Raw, tenant, ids), Raw.kind.in_(kinds)).order_by(
        Raw.updated_at.desc(), Raw.id).execution_options(yield_per=500)
    if live_until is not None:
        current = current.where(Raw.day < live_until.date())
    facts = db.scalars(current) if kinds else ()
    for fact in facts:
        key = fact.account_id, fact.external_sku
        if fact.kind == 'prices' and key not in price:
            price[key] = float(fact.amount) if fact.amount is not None else None
            guide = competition.benchmark(accounts[fact.account_id], fact.raw)
            external[key] = float(guide['price']) if guide['price'] else None
            data = (fact.raw.get('price_indexes') or {}).get('external_index_data') or {}
            market_index = competition.exact(data.get('price_index_value', data.get('price_index')))
            if market_index is not None:
                index[key] = float(market_index)
        elif fact.kind == 'stocks' and fact.category == ('quantity' if provider == 'wb' else 'available_stock_count'):
            stock[key].append(fact.quantity)
            if provider == 'ozon':
                transit[key] += (fact.raw.get('transit_stock_count') or 0) + (fact.raw.get('requested_stock_count') or 0)
    for key, offer in offers.items():
        if external.get(key) is None and observations.get(offer.id):
            external[key] = median(observations[offer.id])
    price_history, price_captures = defaultdict(dict), set()
    for account, day, payload in daily_captures(db, tenant, ids, 'prices', start, end):
        price_captures.add((account, day))
        for row in payload.get('rows', []):
            if row.get('kind') == 'prices' and row.get('amount') is not None:
                price_history[account, str(row['sku'])][day] = float(row['amount'])
    return price, stock, external, index, transit, price_history, price_captures


def inputs(db, tenant, provider, accounts, offers, end, p, *, projected_stock=None, live_until=None):
    ids = list(accounts)
    sales_end = end - timedelta(days=not p['window_end_inclusive'])
    windows = [sales_end - timedelta(days=i) for i in range(p['trend_days'])]
    closing_stock = p.get('stock_capture_before_hour') is not None
    stock_offset = timedelta(days=closing_stock)
    wb_codes = wb_barcodes(db, tenant, ids, windows[-1], sales_end, offers) if provider == 'wb' else {}
    split = {key for key, codes in wb_codes.items() if len(codes) > 1}
    sales, covered, pieces, barcodes = sold_days(db, tenant, provider, ids, windows[-1], sales_end, p, split)
    closing_price = p.get('price_source') == 'closing_snapshot'
    price_end = sales_end if closing_price else end
    prices, stocks, rivals, indexes, transit, old_prices, price_captures = current_inputs(
        db, tenant, provider, accounts, offers, price_end, windows[-1], p, live_until=live_until)
    past_stock = defaultdict(dict)
    stock_days = set()
    if projected_stock is None:
        stock_end = end if closing_stock else end + timedelta(days=1)
        query = select(StockDay).where(*scope(StockDay, tenant, ids), StockDay.day.between(windows[-1], stock_end))
        for row in db.scalars(query.execution_options(yield_per=500)):
            past_stock[row.account_id, row.offer_key][row.day] = row.stock_end
            stock_days.add(row.day)
    else:
        for account, day, values in projected_stock:
            for row in values:
                past_stock[account, row['offer_key']][day] = row['stock_end']
                stock_days.add(day)
    known_skus = dict(db.execute(select(SKU.id, SKU.name).where(SKU.tenant_id == tenant)).all())
    supplies = defaultdict(list)
    for plan in db.scalars(select(ShipmentPlan).where(ShipmentPlan.tenant_id == tenant, ShipmentPlan.channel == ('WB' if provider == 'wb' else 'Ozon'),
            ShipmentPlan.cancelled.is_(False), ShipmentPlan.accepted_final.is_(False))):
        quantity = plan.planned_units - plan.accepted_units
        if quantity > 0:
            supplies[plan.sku_id, plan.account_label].append((plan.planned_on, quantity))
    groups = defaultdict(list)
    roster = {key for key, offer in offers.items()
              if key in stocks or key in prices or offer.barcodes or provider == 'wb' and offer.article
              or (past_stock.get((key[0], external_key(provider, offer, key[1])), {}).get(end) or 0) > 0}
    for key in roster | set(sales) | set(stocks) | set(prices):
        groups[external_key(provider, offers.get(key), key[1])].append(key)
    items, abc_items = [], []
    used_supply = set()
    def latest(entries, until):
        latest_day = max((day for day in entries if day <= until), default=None)
        return entries.get(latest_day)

    for identity, keys in sorted(groups.items()):
        keys.sort()
        offers_here = [offers[key] for key in keys if key in offers]
        links = {o.sku_id for o in offers_here if o.sku_id in known_skus}
        sku = next(iter(links)) if len(links) == 1 else None
        name = next((o.name for o in offers_here if o.name), None)
        article = next((o.article for o in offers_here if o.article), None)
        head = {'row_key': identity, 'sku_id': sku, 'name': known_skus.get(sku) or name or article or identity,
                'nmID' if provider == 'wb' else 'offer_id': identity, 'catalog': any(key in roster for key in keys),
                'account_label': accounts[keys[0][0]].label if len({key[0] for key in keys}) == 1 else None}
        histories = {a: past_stock[a, identity] for a in {key[0] for key in keys}}
        history = {day: total(hist.get(day + stock_offset) for hist in histories.values()) for day in windows}
        shipment, present_stock = [], []
        for account, hist in histories.items():
            own = [(a, ext) for a, ext in keys if a == account]
            if closing_stock:
                present_stock.append(hist.get(end))
            else:
                available = [value for key in own if key in stocks for value in stocks[key]]
                present_stock.append(total(available) if available else hist.get(end + timedelta(days=1), hist.get(end)))
            in_transit = sum(transit[key] for key in own)
            if in_transit:
                shipment.append((None, in_transit))
            supply_key = sku, accounts[account].label
            if sku and supply_key not in used_supply:
                shipment.extend(supplies[supply_key])
                if supplies[supply_key]:
                    used_supply.add(supply_key)
        current_prices = [prices[k] for k in keys if prices.get(k) is not None]
        before_now = [v for key in keys if (v := latest(old_prices[key], price_end)) is not None]
        before_prev = [v for key in keys if (v := latest(old_prices[key], price_end-timedelta(days=30))) is not None]
        competitors = [rivals[k] for k in keys if rivals.get(k) is not None]
        price_indices = [indexes[k] for k in keys if k in indexes]
        availability = total(present_stock)
        if closing_price:
            # A successful price export omits offers without a listed price.
            current_prices = [old_prices[key].get(price_end, 0) for key in keys if (key[0], price_end) in price_captures]
        current_price = median(current_prices) if current_prices else None
        history_price = median(before_now) if before_now else current_price
        previous_price = median(before_prev) if before_prev else None
        if p.get('price_fallback') == 'current':
            history_price = previous_price = current_price
        extra = dict(stock_now=availability, inbound=shipment,
                     price_now=current_price if closing_price or current_price is not None else history_price,
                     price_at_now=history_price, price_at_prev=previous_price,
                     competitor_price_now=median(competitors) if competitors else None,
                     external_price_index=mean(price_indices) if price_indices else None)

        def calculations(barcode=None):
            per_day = {}
            for day in windows:
                amounts = [[], []]
                for key in keys:
                    usable = covered.get((key[0], day), (False, False))
                    if barcode is not None and key in split:
                        actual = pieces.get((*key, barcode), {}).get(day, (0, 0))
                        published = sales.get(key, {}).get(day)
                        split_units = total(pieces.get((*key, b), {}).get(day, (0, 0))[0] for b in barcodes[key])
                        if published and published[0] != split_units:
                            actual = (None, None)
                        if p['revenue_field'] == 'revenue':
                            actual = actual[0], None
                    elif barcode is not None and barcode not in (wb_codes.get(key) or {''}):
                        actual = (0, 0)
                    else:
                        actual = sales.get(key, {}).get(day, (0, 0))
                    for i, values in enumerate(amounts):
                        values.append(actual[i] if usable[i] else None)
                per_day[day] = tuple(total(a) for a in amounts)
            result = aggregate(provider, end, per_day, history, p)
            result['recovery_sales'] = total(per_day[d][0] for d in windows[:p['recovery_sales_window']])
            if provider == 'ozon':
                active_revenue = [per_day[d][1] for d, qty in history.items() if qty and per_day[d][1] is not None]
                normal = mean(active_revenue) if active_revenue else None
                if p['trend_normalization'] == 'availability_adjusted':
                    result['adjusted_revenue_series'] = [per_day[d][1] if history.get(d) else
                        normal if history.get(d) == 0 and per_day[d][1] is not None else None
                        for d in reversed(windows[:p['trend_days']])]
                else:
                    result['adjusted_revenue_series'] = result['revenue_series']
            return result

        whole = {**head, **extra, **calculations()}
        if provider == 'wb':
            abc_items.append(whole)
            codes = sorted({b for key in keys for b in wb_codes.get(key, set()) | barcodes[key]})
            if len(codes) <= 1:
                items.append(dict(whole, barcode=codes[0] if codes else ''))
            else:
                stock_now = availability if p['stock_scope'] == 'offer' else None
                for code in codes:
                    items.append({**head, **extra, **calculations(code), 'barcode': code,
                                  'row_key': identity + ':' + code, 'stock_now': stock_now, 'inbound': []})
        else:
            items.append(whole)
    return items, abc_items if provider == 'wb' else None, len(stock_days)
