"""Daily SKU evidence from local captures and completed action records."""
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy import select, tuple_

from ..marketplace_work_models import MarketplaceFact as Fact
from ..mp_action_models import MPAction
from ..security import permissions
from ..report_schemas import ReportPeriod
from . import calc_settings, attention_rules, lost_revenue, platform_core as core, platform_products, workspace_v2, sales_settlement, wb_funnel_days
from .marketplace_reports import today
from .insights_v3 import daily_captures
from .offer_units import confirmed_factor
from .prices_v2 import ozon_units
from .xlsx_export import finish, sheet, workbook

MOSCOW = ZoneInfo('Europe/Moscow')
EVENTS = {'price': 'Смена цены', 'promo_join': 'Вход в акцию', 'promo_leave': 'Выход из акции',
          'stockout': 'Оффер без остатка'}
MONEY = {
    'order_amount': 'Сумма заказов', 'sales_amount': 'Сумма продаж', 'seller_price': 'Цена продавца',
    'buyer_price': 'Цена покупателя', 'ad_spend': 'Расход на рекламу',
}
COUNTS = {
    'orders': 'Заказано, шт.', 'sales': 'Продано, шт.', 'buyouts': 'Выкуплено, шт.', 'returns': 'Возвраты, шт.',
    'stock': 'Остаток на конец дня, шт.', 'ad_orders': 'Заказы с рекламы', 'rating': 'Рейтинг',
    'reviews': 'Отзывы за день',
}
PERCENT = {'drr': 'ДРР, %', 'spp': 'Скидка площадки, %'}
FUNNEL = {'funnel_opens': 'Открытия карточки', 'funnel_cart': 'Добавления в корзину',
          'funnel_orders': 'Заказы по воронке', 'funnel_to_cart': 'Конверсия в корзину, %',
          'funnel_to_order': 'Конверсия в заказ, %'}
DISPLAY_FUNNEL = {key: name for key, name in (wb_funnel_days.COUNTS | wb_funnel_days.PERCENTAGES).items() if name in FUNNEL}


def number(value):
    try:
        value = Decimal(str(value))
        return value if value.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def total(values):
    return sum(values) if values and all(value is not None for value in values) else None


def ratio(top, base, scale=1):
    if top is not None and base is not None and base > 0:
        return lost_revenue.round_money(Decimal(top)*scale/base)
    return None


def order_prices(provider, row):
    raw = row.raw
    if provider == 'wb':
        return number(raw.get('priceWithDisc') or raw.get('discountedPrice')), number(raw.get('finishedPrice'))
    if provider == 'ozon':
        for item in raw.get('products') or []:
            if str(item.get('sku')) == row.external_sku:
                price = number(item.get('price'))
                financial = (raw.get('financial_data') or {}).get('products') or []
                buyer = next((number(p.get('client_price')) for p in financial
                              if str(p.get('product_id')) == row.external_sku), None)
                return price, buyer
    if provider == 'ym':
        for item in raw.get('items') or []:
            if str(item.get('id')) == row.source_id.rsplit(':', 1)[-1]:
                price = item.get('prices') or {}
                payment = price.get('payment')
                subsidy = price.get('subsidy')
                buyer = number(payment.get('value') if isinstance(payment, dict) else payment)
                discount = number(subsidy.get('value') if isinstance(subsidy, dict) else subsidy)
                return buyer + discount if buyer is not None and discount is not None else None, buyer
    return None, None


def weighted(samples):
    if not samples:
        return None
    return ratio(sum(price for price, _ in samples), sum(units for _, units in samples))


def per_offer(db, tenant, offers, window, money):
    keys = {(offer.account_id, offer.external_sku): (offer, provider) for offer, provider in offers}
    kinds = ['sales', 'orders', 'ads', 'reviews', 'funnel', 'funnel_day'] + (['prices'] if money else [])
    grouped = defaultdict(lambda: defaultdict(list))
    for row in db.scalars(select(Fact).where(Fact.tenant_id == tenant,
        tuple_(Fact.account_id, Fact.external_sku).in_(list(keys)), Fact.kind.in_(kinds),
        Fact.day.between(window.since, window.until)).order_by(Fact.day, Fact.id)):
        grouped[row.account_id, row.external_sku][row.day].append(row)
    covers = lost_revenue.covered_days(db, tenant, {offer.account_id for offer, _ in offers}, window,
                                     ('sales', 'orders', 'ads', 'reviews'))
    stock = lost_revenue.stock_history(db, tenant, offers, window)
    prices = {}
    if money:
        for account, day, payload in daily_captures(db, tenant, {offer.account_id for offer, _ in offers},
                                                     'prices', window.since, window.until):
            for row in payload.get('rows', []):
                external = str(row.get('sku'))
                if (account, external) in keys and row.get('kind') == 'prices':
                    prices[account, external, day] = number(row.get('amount'))
    return grouped, covers, stock, prices


def day_evidence(offer, provider, facts, covered, stock, show_money, price_snapshot):
    data = defaultdict(list)
    factor = confirmed_factor(offer)
    for row in facts:
        data[row.kind].append(row)
    sales = [row for row in data['sales'] if row.category == 'sale']
    returns = [row for row in data['sales'] if row.category == 'return']
    orders = [row for row in data['orders'] if row.category == 'ordered']

    def sum_rows(rows, attr, kind, scale=1):
        if not rows:
            return 0 if kind in covered else None
        value = total([getattr(row, attr) for row in rows])
        return abs(value) * scale if value is not None and scale is not None else None

    result = {
        'orders': sum_rows(orders, 'quantity', 'orders', factor),
        'sales': sum_rows(sales, 'quantity', 'sales', factor),
        'returns': sum_rows(returns, 'quantity', 'sales', factor),
        'stock': stock.stock_end * factor if stock is not None and factor else None,
        'ad_orders': sum_rows(data['ads'], 'quantity', 'ads'),
        'reviews': len(data['reviews']) if data['reviews'] or 'reviews' in covered else None,
        'rating_sum': sum(row.quantity for row in data['reviews'] if row.quantity is not None),
        'rating_count': sum(row.quantity is not None for row in data['reviews']),
        # On WB gross realization is recorded on the buyout day. Elsewhere
        # sale/accrual day cannot stand in for a daily buyout observation.
        'buyouts': sum_rows(sales, 'quantity', 'sales', factor) if provider == 'wb' else None,
    }
    if show_money:
        order_components = [(row, *order_prices(provider, row)) for row in orders]
        result['order_amount'] = total([(seller if seller is not None else buyer) * row.quantity
            if (seller is not None or buyer is not None) and row.quantity else row.amount
            for row, seller, buyer in order_components]) if orders else (0 if 'orders' in covered else None)
        result['sales_amount'] = sum_rows(sales, 'amount', 'sales')
        result['ad_spend'] = sum_rows(data['ads'], 'amount', 'ads')
        seller_samples, buyer_samples = [], []
        if factor:
            for row, seller, buyer in order_components:
                if row.quantity and seller is not None:
                    seller_samples.append((seller * row.quantity, row.quantity * factor))
                if row.quantity and buyer is not None:
                    buyer_samples.append((buyer * row.quantity, row.quantity * factor))
            paired = [(seller*row.quantity, buyer*row.quantity, row.quantity*factor)
                      for row, seller, buyer in order_components
                      if row.quantity and seller is not None and buyer is not None]
            if not seller_samples or not buyer_samples:
                actual_seller, actual_buyer, actual_pairs = [], [], []
                for row in sales:
                    if not row.quantity:
                        continue
                    if provider == 'ozon':
                        _, seller, buyer, _ = ozon_units(row.raw, row.external_sku)
                        if not buyer:
                            buyer = None
                    else:
                        seller = row.amount
                        raw_price = number(row.raw.get('finishedPrice')) if provider == 'wb' else None
                        buyer = raw_price * row.quantity if raw_price is not None else None
                    if seller is not None:
                        actual_seller.append((seller, row.quantity * factor))
                    if buyer is not None:
                        actual_buyer.append((buyer, row.quantity * factor))
                    if seller is not None and buyer is not None:
                        actual_pairs.append((seller, buyer, row.quantity * factor))
                paired = paired or actual_pairs
                seller_samples = seller_samples or actual_seller
                buyer_samples = buyer_samples or actual_buyer
            prices = [row.amount for row in data['prices'] if row.amount is not None]
            current = prices[-1] if prices else price_snapshot
            if current is not None:
                seller_samples = [(current, factor)]
        else:
            paired = []
        result.update(seller=seller_samples, buyer=buyer_samples, paired=paired)
    return result


def weekly(grouped, offers, window):
    buckets = defaultdict(list)
    for offer, provider in offers:
        if provider != 'wb':
            continue
        for day, rows in grouped[offer.account_id, offer.external_sku].items():
            if day < window.since:
                continue
            for row in rows:
                if row.kind == 'funnel':
                    buckets[day].append(row.raw.get('selected') or {})
    results = []
    for day, snapshots in sorted(buckets.items()):
        views, opens, cart, orders = (total([number(row.get(key)) for row in snapshots])
                                     for key in ('viewCount', 'openCount', 'cartCount', 'orderCount'))
        results.append(dict(since=day-timedelta(days=6), until=day, views=views, opens=opens, cart=cart, orders=orders,
                            to_cart=ratio(cart, opens, 100), to_order=ratio(orders, cart, 100)))
    return results


def action_events(db, tenant, identity, offers, window, show_money):
    kinds = ('price', 'promo_join', 'promo_leave') if show_money else ('promo_join', 'promo_leave')
    left = datetime.combine(window.since, time.min, MOSCOW)
    right = datetime.combine(window.until+timedelta(days=1), time.min, MOSCOW)
    # SQLite stores the session values as UTC, PostgreSQL compares instants.
    if db.get_bind().dialect.name == 'sqlite':
        left, right = [stamp.astimezone(ZoneInfo('UTC')) for stamp in (left, right)]
    keys = {(provider, value) for offer, provider in offers
            for value in (offer.external_sku, offer.article) if value}
    events = defaultdict(set)
    for row in db.scalars(select(MPAction).where(MPAction.tenant_id == tenant, MPAction.status == 'done',
        MPAction.kind.in_(kinds), MPAction.finished_at >= left, MPAction.finished_at < right)):
        external = row.payload.get('external_sku') if row.provider == 'wb' else row.payload.get('offer_id')
        if row.payload.get('sku_id') == identity or row.subject == identity or (row.provider, str(external)) in keys:
            day = row.finished_at.replace(tzinfo=row.finished_at.tzinfo or ZoneInfo('UTC')).astimezone(MOSCOW).date()
            events[day, row.provider].add(row.kind)
    return events


def known_sum(values):
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def period_ratio(rows, numerator, denominator):
    pairs = [(row[numerator], row[denominator]) for row in rows
             if row.get(numerator) is not None and row.get(denominator) is not None]
    return ratio(sum(top for top, _ in pairs), sum(base for _, base in pairs), 100)


def period_kpis(rows):
    metrics = [row['metrics'] for row in rows]
    result = {key: known_sum(row.get(key) for row in metrics) for key in ('orders', 'order_amount', 'ad_spend')}
    result.update(
        buyout_rate=period_ratio(metrics, 'buyouts', 'orders'),
        drr=period_ratio(metrics, 'ad_spend', 'sales_amount'),
        stock=next((row['stock'] for row in reversed(metrics) if row['stock'] is not None), None),
        rating=ratio(sum(row['rating_sum'] for row in rows), sum(row['rating_count'] for row in rows)),
    )
    return result


def loss_kpis(estimates, show_money):
    values = defaultdict(list)
    for estimate in estimates:
        value = estimate.amount if show_money else estimate.units
        if value is not None:
            values[estimate.provider].append((value, dict(
                (row.day, contribution) for row, contribution in estimate.contributions(units=not show_money))))
    return values


def summarize_kpis(db, user, identity, window, previous_window, daily, history, settings, show_money, category):
    current_loss = loss_kpis(lost_revenue.estimates(db, user, [identity], window), show_money)
    previous_loss = loss_kpis(lost_revenue.estimates(db, user, [identity], previous_window), show_money)
    stock = workspace_v2.metrics(db, user['tenant_id'], [identity], window.since, window.until, stock_only=True)
    result = {}
    for provider, rows in daily.items():
        current, previous = period_kpis(rows), period_kpis(history[provider])
        channel = stock[identity]['channels'][provider]
        reason = None
        if channel['stock_fresh'] and channel['stock'] is not None:
            current['stock'] = channel['stock']
        elif current['stock'] is not None:
            day = next(row['day'] for row in reversed(rows) if row['metrics']['stock'] is not None)
            reason = f'Снимок на {day:%d.%m.%Y}'
        current['lost'] = known_sum(value for value, _ in current_loss[provider])
        previous['lost'] = known_sum(value for value, _ in previous_loss[provider])
        keys = ('orders', 'buyout_rate', 'stock', 'lost', 'rating')
        if show_money:
            keys += ('order_amount', 'ad_spend', 'drr')
        trends = {key: [row['metrics'].get(key) for row in rows] for key in keys}
        trends['buyout_rate'] = [period_ratio([row['metrics']], 'buyouts', 'orders') for row in rows]
        loss_by_day = defaultdict(Decimal)
        for _, contributions in current_loss[provider]:
            for day, value in contributions.items():
                loss_by_day[day] += value
        trends['lost'] = [loss_by_day.get(row['day'], 0 if current_loss[provider] and row['metrics']['stock'] is not None
                                        else None) for row in rows]
        provisional = any(row.get('provisional') for row in rows)
        signals = {
            'orders': None if provisional else attention_rules.metric_attention(settings, 'units', current['orders'], previous['orders']),
            'stock': attention_rules.evaluate(settings, 'stock', current['stock']),
        }
        if show_money:
            signals['lost'] = attention_rules.evaluate(settings, 'lost_revenue', current['lost'])
            signals['drr'] = attention_rules.metric_attention(settings, 'drr', current['drr'],
                                                              provider=provider, category=category)
        result[provider] = {key: dict(value=current[key], previous=previous[key], trend=trends[key],
                                     attention=signals.get(key), reason=reason if key == 'stock' else None)
                            for key in keys}
    return result


def pulse(db, user, identity, days):
    core.authorize(user, 'catalog.read')
    sku = platform_products.get(db, user, identity)
    end = today()-timedelta(days=1)
    window = ReportPeriod(since=end-timedelta(days=days-1), until=end)
    previous_window = ReportPeriod(since=window.since-timedelta(days=days), until=window.since-timedelta(days=1))
    tenant, show_money = user['tenant_id'], 'finance.read' in permissions(user)
    limits = sales_settlement.cutoffs(db, tenant, end+timedelta(days=1))
    compare_days = calc_settings.get(db, tenant, 'products.pulse_compare_days')
    extended = ReportPeriod(since=min(previous_window.since, window.since-timedelta(days=compare_days)), until=end)
    offers = lost_revenue.linked_offers(db, tenant, [identity])
    if not offers:
        return {'period': window, 'daily': [], 'weeks': [], 'finance_visible': show_money,
                'reason': 'Нет связанных офферов'}
    grouped, covers, stock, prices = per_offer(db, tenant, offers, extended, show_money)
    by_provider = defaultdict(list)
    for offer, provider in offers:
        by_provider[provider].append(offer)
    stock_by_day = {identity: {row.day: row for row in rows} for identity, rows in stock.items()}
    settings = attention_rules.read(db, user)
    events = action_events(db, tenant, identity, offers, window, show_money)
    daily, previous = defaultdict(list), defaultdict(list)
    sales_history = {}
    for offset in range((end-extended.since).days+1):
        day = extended.since+timedelta(days=offset)
        for provider, related in sorted(by_provider.items()):
            observed = [stock_by_day.get(offer.id, {}).get(day) for offer in related]
            rows = []
            for offer, observation in zip(related, observed):
                covered = {kind for kind in ('sales', 'orders', 'ads', 'reviews')
                           if day in covers.get((offer.account_id, kind), ())}
                rows.append(day_evidence(offer, provider, grouped[offer.account_id, offer.external_sku][day],
                                         covered, observation, show_money, prices.get((offer.account_id, offer.external_sku, day))))
            metrics = {key: total([row[key] for row in rows]) for key in
                       ('orders', 'sales', 'buyouts', 'returns', 'stock', 'ad_orders', 'reviews')}
            if provider == 'wb':
                funnel = wb_funnel_days.metrics([fact for offer in related
                    for fact in grouped[offer.account_id, offer.external_sku][day] if fact.kind == 'funnel_day'])
                metrics.update({name: funnel[key] for key, name in DISPLAY_FUNNEL.items()})
            metrics['rating'] = ratio(sum(row['rating_sum'] for row in rows), sum(row['rating_count'] for row in rows))
            before = sales_history.get((day-timedelta(days=compare_days), provider))
            sales_history[day, provider] = metrics['sales']
            signals = {}
            provisional = day > limits[provider]
            if before and metrics['sales'] is not None and not provisional:
                signals['sales'] = attention_rules.metric_attention(settings, 'units', metrics['sales'], before)
            signals['stock'] = attention_rules.evaluate(settings, 'stock', metrics['stock'])
            if show_money:
                metrics.update((key, total([row[key] for row in rows])) for key in ('order_amount', 'sales_amount', 'ad_spend'))
                metrics['seller_price'] = weighted([sample for row in rows for sample in row['seller']])
                metrics['buyer_price'] = weighted([sample for row in rows for sample in row['buyer']])
                paired = [sample for row in rows for sample in row['paired']]
                seller = sum(price for price, _, _ in paired)
                buyer = sum(price for _, price, _ in paired)
                metrics['spp'] = ratio(seller-buyer, seller, 100)
                metrics['drr'] = ratio(metrics['ad_spend'], metrics['sales_amount'], 100)
                signals['drr'] = attention_rules.metric_attention(settings, 'drr', metrics['drr'],
                                                                 provider=provider, category=sku.category)
            entry = dict(day=day, provider=provider, metrics=metrics, provisional=provisional,
                         rating_sum=sum(row['rating_sum'] for row in rows),
                         rating_count=sum(row['rating_count'] for row in rows))
            if day < window.since:
                if day >= previous_window.since:
                    previous[provider].append(entry)
                continue
            if any(row is not None and not row.in_stock for row in observed):
                events[day, provider].add('stockout')
            daily[provider].append(dict(entry, attention={key: value for key, value in signals.items() if value},
                                        events=sorted(events[day, provider])))
    kpis = summarize_kpis(db, user, identity, window, previous_window, daily, previous, settings, show_money, sku.category)
    daily_rows = sorted((row for rows in daily.values() for row in rows), key=lambda row: (row['day'], row['provider']))
    known = (any(value is not None for row in daily_rows for value in row['metrics'].values())
             or any(tile['value'] is not None for provider in kpis.values() for tile in provider.values()))
    weeks = weekly(grouped, offers, window)
    return {'period': window, 'daily': daily_rows, 'weeks': weeks, 'kpis': kpis, 'finance_visible': show_money,
            'reason': None if known or weeks else 'За выбранный период нет загруженных фактов'}


def export(db, user, identity, days):
    result = pulse(db, user, identity, days)
    labels = {**COUNTS, **FUNNEL, **({**MONEY, **PERCENT} if result['finance_visible'] else {})}
    book = workbook()
    columns = ['day', 'provider', *labels, 'status', 'events']
    rows = (dict(day=row['day'], provider=row['provider'], **row['metrics'],
                 status=sales_settlement.NOTE if row['provisional'] else '',
                 events=', '.join(EVENTS[key] for key in row['events'])) for row in result['daily'])
    kinds = {**dict.fromkeys(MONEY, 'money'), **dict.fromkeys([*PERCENT, 'funnel_to_cart', 'funnel_to_order'], 'percent')}
    sheet(book, 'По дням', rows, columns, {'day': 'Дата', 'provider': 'Площадка', 'status': 'Состояние данных', 'events': 'События', **labels},
          kinds=kinds)
    period = result['period']
    return finish(db, user, book, 'Пульт SKU.xlsx', [('Период с', period.since), ('Период по', period.until)],
                  action='products.pulse.exported', filters={'sku': identity, 'days': days})
