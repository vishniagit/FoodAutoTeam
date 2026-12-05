"""A7 local, read-only analyses. Unknown denominators never become zero.

Money uses Decimal and the same materialized facts/coverage as reports. Stock
is explicitly a current snapshot; it is not presented as historical inventory.
"""
import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from statistics import median
from urllib.parse import urlencode

from sqlalchemy import func, select
from ..models import SKU
from ..report_models import FactSKUDay
from ..report_schemas import ReportPeriod
from ..security import permissions
from . import calc_settings, platform_core as core
from .insights_v3 import decimal as dec, wire, ratio

PROVIDERS = {'all': 'Все площадки', 'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет', 'own': 'Свой склад'}
MONTHS = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь']


def val(cell):
    return dec(cell['value']) if cell and cell.get('value') is not None else None


def fmt(value, unit=''):
    return f'{value:,.2f}'.replace(',', ' ').replace('.', ',').removesuffix(',00') + (' '+unit if unit else '') if value is not None else 'нет данных'


def xyz_matrix(items):
    total = sum((max(val(r['revenue']) or 0, 0) for r in items), Decimal(0))
    return [dict(abc=a, xyz=x, count=sum(r.get('abc') == a and r.get('xyz') == x for r in items),
                 share=wire(ratio(sum((max(val(r['revenue']) or 0, 0) for r in items if r.get('abc') == a and r.get('xyz') == x), Decimal(0)), total)))
            for a in 'ABC' for x in 'XYZ']


def add_xyz(db, user, window, provider, items, *, matrix=True):
    from .abc_v2 import variation, variation_limits, xyz
    count = calc_settings.get(db, user['tenant_id'], 'abc.xyz_weeks')
    limits = variation_limits(db, user['tenant_id'])
    start = window.until-timedelta(days=7*count-1)
    rows, totals = core.aggregate(db, user, ReportPeriod(since=start, until=window.until), ['sku', 'day'], provider, metrics=['units'])
    weeks = defaultdict(lambda: [Decimal(0)]*count)
    for row in rows:
        value = val(row['metrics']['units'])
        if value is not None:
            weeks[row['dimensions']['sku']][(date.fromisoformat(row['dimensions']['day'])-start).days//7] += value
    for row in items:
        values = weeks[row['id']]
        cv = variation(values) if totals['units']['complete'] and values[0] > 0 else None
        row.update(xyz=xyz(cv, limits), variation=wire(cv*100) if cv is not None else None)
    return xyz_matrix(items) if matrix else []


def inventory_value(rows, costs, skus, at, threshold=90, monetary=True):
    from .turnover_v2 import band
    known = frozen = Decimal(0)
    complete = bool(rows)
    quantity_complete = bool(rows)
    frozen_ids = set()
    frozen_units = Decimal(0)
    units = Decimal(0)
    for row in rows:
        qty = dec(row['available']) if row.get('available') is not None else None
        days = dec(row['days']) if row.get('days') is not None else None
        cost = costs.value(skus.get(row['id']), at) if monetary else None
        valid = qty is not None and row.get('quantity_complete', True)
        value = qty*cost if valid and cost is not None else None
        # With no observed sales the cover is infinite, only if rate is known.
        stuck = valid and qty > 0 and (days is not None and days > threshold or days is None and row.get('daily') is not None and dec(row['daily']) == 0)
        row.update(inventory_value=wire(value), frozen=stuck)
        row['band'] = band(days) if valid and days is not None else 'stuck' if stuck else 'unknown'
        complete &= valid and (value is not None if monetary else True)
        quantity_complete &= valid
        if valid: units += qty
        if value is not None: known += value
        if stuck:
            frozen_ids.add(row['id']); frozen_units += qty
            if value is not None: frozen += value
    return dict(items=rows, value=wire(known) if complete and monetary else None,
                known_value=wire(known) if monetary and any(r['inventory_value'] is not None for r in rows) else None,
                known_frozen_value=wire(frozen) if monetary and any(r['inventory_value'] is not None for r in rows) else None,
                frozen_value=wire(frozen) if complete and monetary else None,
                units=wire(units) if quantity_complete else None, frozen_units=wire(frozen_units), frozen_count=len(frozen_ids),
                threshold=threshold, complete=complete, monetary=monetary)


def turnover(db, user, window, provider='all', threshold=90):
    from . import stock_v2, onec_stock
    from .product_cost_history import DatedCosts
    stock = stock_v2.overview(db, user, provider)
    rows = [dict(r) for r in stock['products']]
    from .sales_coverage import SalesCoverage
    from .marketplace_reports import today
    end = today()-timedelta(days=1)
    coverage = SalesCoverage(db, user['tenant_id'], end-timedelta(days=27), end)
    for row in rows:
        if not coverage.complete(row['provider'], end-timedelta(days=27), end):
            row['days'] = row['daily'] = None
    skus = {r.id: r for r in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']))}
    own = onec_stock.overview(db, user['tenant_id'])
    # Own warehouse participates once in the all-provider total, using converted
    # SKU.stock, maintained by the existing 1C importer (excluded stores respected).
    if provider == 'all' and own['snapshot']:
        for sku in skus.values():
            if sku.stock:
                rows.append(dict(id=sku.id, code=sku.code, name=sku.name, provider='own', available=sku.stock,
                                 days=None, daily=None, quantity_complete=True, snapshot_on=str(own['snapshot']['as_of'])))
    monetary = 'finance.read' in permissions(user)
    result = inventory_value(rows, DatedCosts(db, user['tenant_id'], skus), skus, window.until, threshold, monetary)
    result.update(sources=stock['sources'], missing=stock['missing'], as_of=stock.get('as_of'),
                  reason='Остатки берутся из последних загрузок, себестоимость — на конец выбранного периода. '
                         'Срок запаса на площадках считается по продажам за 28 дней. Для фулфилмента он не рассчитывается.')
    if provider == 'all' and own['snapshot']:
        result['sources'] = [*result['sources'], dict(provider='own', name=PROVIDERS['own'], updated_at=own['snapshot']['loaded_at'], as_of=str(own['snapshot']['as_of']))]
    if any(r['days'] is None and r.get('daily') is None and (r.get('available') or 0) > 0 for r in rows):
        result['complete'] = False
        result['frozen_value'] = None
    if not any(r.get('days') is not None or r.get('daily') is not None for r in rows):
        result['known_frozen_value'] = None
        result['frozen_count'] = result['frozen_units'] = None
    if stock['missing'] or provider == 'all' and not own['snapshot'] or any(r['provider'] == 'own' for r in rows):
        result['complete'] = False
        result['value'] = result['frozen_value'] = None
    result['stock_complete'] = result['units'] is not None and not stock['missing'] and (
        provider != 'all' or bool(own['snapshot']))
    return result


def forecast_month(actual, last28, at):
    remaining = calendar.monthrange(at.year, at.month)[1]-at.day
    return actual+last28/28*remaining if actual is not None and last28 is not None else None


def forecast(db, user, window, provider='all', *, stock=None):
    at = window.until
    _, mtd = core.aggregate(db, user, ReportPeriod(since=at.replace(day=1), until=at), provider=provider, metrics=['revenue_operational'])
    _, tempo = core.aggregate(db, user, ReportPeriod(since=at-timedelta(days=27), until=at), provider=provider, metrics=['revenue_operational'])
    from . import stock_v2
    rows = (stock if stock is not None else stock_v2.overview(db, user, provider))['products'] if 'catalog.read' in permissions(user) else []
    from .sales_coverage import SalesCoverage
    from .marketplace_reports import today
    stock_end = today()-timedelta(days=1)
    coverage = SalesCoverage(db, user['tenant_id'], stock_end-timedelta(days=27), stock_end)
    known = bool(rows) and all(coverage.complete(r['provider'], stock_end-timedelta(days=27), stock_end) and r.get('quantity_complete') for r in rows)
    ending_days = calc_settings.get(db, user['tenant_id'], 'supply.stockout_days', provider)
    thresholds = {source: calc_settings.get(db, user['tenant_id'], 'supply.stockout_days', source)
                  for source in {r['provider'] for r in rows}}
    ending = {r['id'] for r in rows if r.get('quantity_complete') and r['days'] is not None and dec(r['days']) <= thresholds[r['provider']]}
    return dict(revenue=wire(forecast_month(val(mtd['revenue_operational']), val(tempo['revenue_operational']), at)),
                ending=len(ending) if known else None, ending_days=ending_days, at=str(at), tempo_days=28,
                formula='Факт с начала месяца + выручка последних 28 дней / 28 × оставшиеся дни месяца. Оценка по темпу, без учёта сезонности.',
                reason='Остатки — текущий снимок, темп склада — последние 28 дней. Число заканчивающихся товаров недоступно при неполной истории продаж или остатков.')


def step_elasticity(before_price, after_price, before_units, after_units):
    if not before_price or not after_price or not before_units or after_units is None or before_price == after_price:
        return None
    return (after_units/before_units-1)/(after_price/before_price-1)


def elasticity(db, user, window, provider='all', *, sku_id=None):
    from . import price_effect_v2 as price
    from .sales_coverage import SalesCoverage
    tenant = user['tenant_id']
    min_steps = calc_settings.get(db, tenant, 'insights.elasticity_steps')
    chosen_weeks = calc_settings.get(db, tenant, 'channels.effect_weeks', provider)
    side_weeks = calc_settings.get(db, tenant, 'channels.effect_side', provider)
    sides = 'Две недели до / две после' if side_weeks == 2 else f'Недель до и после: {side_weeks}'
    reason = (f'Наблюдаемая связь цены и продаж. {sides}; контроль — выручка площадки. '
              f'Для медианы нужно ценовых ступеней: {min_steps}; история до {chosen_weeks} недель.')
    data, start = price.weekly(db, tenant, window.until, weeks=chosen_weeks, sku_id=sku_id, active_only=True,
                              provider=provider if sku_id else 'all')
    if not data:
        return dict(period=window, items=[], reason=reason)
    min_units = calc_settings.get(db, tenant, 'insights.elasticity_units')
    # The comparison still uses every sale on the SKU's marketplaces.
    markets = price.market_weeks(db, tenant, start, window.until, chosen_weeks,
                                 providers={p for _, p in data if provider in ('all', p)})
    coverage = SalesCoverage(db, tenant, start, window.until)
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_({s for s, _ in data})))}
    items = []
    for (sku_id, p), weeks in data.items():
        if provider != 'all' and p != provider: continue
        steps, points = [], []
        config = price.settings(db, tenant, p)
        for c in price.changes(weeks, **config):
            day = start+timedelta(days=c['week']*7)
            if not window.since <= day <= window.until or len(c['side']) != config['side_weeks'] or len(c['later']) != config['side_weeks'] or c['units_before'] < min_units: continue
            if not all(coverage.complete(p, start+timedelta(days=min(idx)*7), start+timedelta(days=max(idx)*7+6)) for idx in (c['side'], c['later'])): continue
            # Buyer price is weighted over the same two-week windows as units.
            def paid(idx):
                count = sum(weeks[i][0] for i in idx)
                return sum((weeks[i][2] for i in idx), Decimal(0))/count if count and all(weeks[i][2] > 0 for i in idx) else None
            before, after = paid(c['side']), paid(c['later'])
            value = step_elasticity(before, after, c['units_before'], c['units_after'])
            market = markets.get(p, [])
            control = price.change(price.mean([market[i] for i in c['later']]), price.mean([market[i] for i in c['side']])) if market else None
            if value is None or control is None: continue
            steps.append(value)
            points.extend([dict(day=str(day), price=wire(before), units=wire(c['units_before']), market_change=wire(dec(control))),
                           dict(day=str(day), price=wire(after), units=wire(c['units_after']), market_change=wire(dec(control)))])
        sku = skus.get(sku_id)
        if not sku: continue
        items.append(dict(id=sku_id, name=sku.name, code=sku.code, provider=p, steps=len(steps),
                          elasticity=wire(median(steps)) if len(steps) >= min_steps else None,
                          confidence='Наблюдаемая связь' if len(steps) >= min_steps else f'Мало данных: минимум {min_steps}', points=points))
    return dict(period=window, items=items, reason=reason)


def romi(ad_revenue, margin, spend):
    return (ad_revenue*margin/100-spend)/spend*100 if ad_revenue is not None and margin is not None and spend and spend > 0 else None


def margins(db, user, window, provider='all', dimension='provider'):
    rows, _ = core.aggregate(db, user, window, [dimension], provider, metrics=['revenue', 'profit_known', 'ads'])
    out = []
    for r in rows:
        revenue, profit, ads = (val(r['metrics'][m]) for m in ('revenue', 'profit_known', 'ads'))
        # profit_known already includes advertising; add it back to get the
        # contribution before advertising for ROMI (avoid subtracting it twice).
        contribution = profit+ads if profit is not None and ads is not None else None
        out.append(dict(id=r['dimensions'][dimension], revenue=wire(revenue), profit=wire(contribution), margin=wire(ratio(contribution, revenue))))
    return out


def advertising(db, user, window, provider='all'):
    from . import ads_v2
    data = ads_v2.overview(db, user, provider, window.since, window.until)
    sku_margins = {r['id']: r for r in margins(db, user, window, 'wb', 'sku')}
    for row in data['items']:
        margin = sku_margins.get(row['id'], {}).get('margin')
        row['romi'] = wire(romi(dec(row['ads_revenue']), dec(margin) if margin is not None else None, dec(row['spend'])))
    return data


def seasonality_index(months):
    values = [dec(r['value']) for r in months if r['value'] is not None]
    average = sum(values, Decimal(0))/len(values) if values else None
    return [dict(month=r['month'], value=r['value'], index=wire(ratio(dec(r['value']), average, 1)) if r['value'] is not None else None) for r in months]


def seasonality(db, user, window, provider='all'):
    first = db.scalar(select(func.min(FactSKUDay.day)).where(FactSKUDay.tenant_id == user['tenant_id'], FactSKUDay.day <= window.until,
        *([] if provider == 'all' else [FactSKUDay.provider == provider])))
    monetary = 'finance.read' in permissions(user)
    metric = 'revenue_operational' if monetary else 'units'
    months = []
    if first:
        start = max(first.replace(day=1), date(window.until.year-3, 1, 1))
        while start <= window.until:
            end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
            _, total = core.aggregate(db, user, ReportPeriod(since=start, until=min(end, window.until)), provider=provider, metrics=[metric])
            months.append(dict(month=str(start)[:7], value=wire(val(total[metric])) if end <= window.until else None))
            start = end+timedelta(days=1)
    result = seasonality_index(months)
    count = sum(r['index'] is not None for r in result)
    return dict(period=window, items=result, monetary=monetary, complete=count >= 12,
                reason=f'История с {first.strftime("%m.%Y")}: {count} полных месяцев. Индекс = месяц / среднее доступных полных месяцев. '
                       + ('Мало истории: сезонность оценится после 12 месяцев.' if count < 12 else 'Динамика может включать тренд и изменение ассортимента.') if first else 'Нет загруженной истории продаж')


def buyout(orders, sales, returns):
    return dict(buyout=wire(ratio(sales, orders)) if orders and sales is not None else None,
                returns_rate=wire(ratio(returns, sales)) if sales and returns is not None else None)


def buyouts(db, user, window, provider='all'):
    rows, _ = core.aggregate(db, user, window, ['sku'], provider, metrics=['units', 'returns'])
    skus = {r.id: r for r in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']))}
    items = []
    for r in rows:
        sku = skus.get(r['dimensions']['sku'])
        if sku:
            units, returns = val(r['metrics']['units']), val(r['metrics']['returns'])
            items.append(dict(id=sku.id, name=sku.name, units=wire(units), returns=wire(returns),
                              **buyout(None, units, returns)))
    # An arbitrary orders/sales ratio is not a matched buyout cohort. Use the
    # marketplace's funnel counters only when its stored period matches exactly.
    from .platform_sales_ui import funnel
    providers = [provider] if provider != 'all' else ['wb', 'ozon', 'ym']
    rates = []
    sku_counters = defaultdict(lambda: [Decimal(0), Decimal(0), True])
    seen_providers = defaultdict(set)
    required = defaultdict(set)
    for sku_id, p in db.execute(select(FactSKUDay.sku_id, FactSKUDay.provider).where(
            FactSKUDay.tenant_id == user['tenant_id'], FactSKUDay.grain == 'offer', FactSKUDay.day >= window.since,
            FactSKUDay.day <= window.until, *([] if provider == 'all' else [FactSKUDay.provider == provider])).distinct()):
        required[sku_id].add(p)
    for p in providers:
        f = funnel(db, user, window, p, compare=None)
        orders, sales = val(f['current'].get('orderCount')), val(f['current'].get('buyoutCount'))
        rates.append(dict(provider=p, orders=wire(orders), sales=wire(sales), **buyout(orders, sales, None)))
        for row in f['items']:
            seen_providers[row['id']].add(p)
            orders, sales = val(row['current'].get('orderCount')), val(row['current'].get('buyoutCount'))
            counter = sku_counters[row['id']]
            counter[2] &= orders is not None and sales is not None
            if orders is not None: counter[0] += orders
            if sales is not None: counter[1] += sales
    for row in items:
        counter = sku_counters.get(row['id'])
        if counter and counter[2] and required[row['id']] <= seen_providers[row['id']]:
            row.update(orders=wire(counter[0]), sales=wire(counter[1]), buyout=buyout(counter[0], counter[1], None)['buyout'])
    return dict(period=window, items=sorted(items, key=lambda r: -(dec(r['returns_rate']) if r['returns_rate'] is not None else -1)), providers=rates,
                reason='Площадки не передают идентификатор покупателя: когорт повторных покупок нет. Выкуп — счётчики воронки за совпадающий период; возвраты / продажи периода не являются когортой.')


def feedback_themes(db, user, window, provider='all'):
    from . import platform_feedback as feedback, review_insights_v2
    from collections import Counter
    previous = window.since-timedelta(days=(window.until-window.since).days+1)
    counts = [Counter(), Counter()]
    total = 0
    rows, limited = feedback.review_history(db, user, previous, window.until, provider)
    for row in rows:
        current = row['created_at'].date() >= window.since
        total += current
        for theme in review_insights_v2.themes(row['text'], row['rating'] or 5, False):
            counts[current][theme] += 1
    labels = {k: name for k, name, _ in review_insights_v2.THEMES} | {'other': 'Без пояснения'}
    return dict(items=[dict(title=labels[k], count=n, delta=n-counts[0][k]) for k, n in counts[1].most_common(3)], total=total,
                reason='Классификация по словарю тем; один отзыв может содержать несколько тем.' + (' История ограничена 10 000 отзывами.' if limited else ''))


def competition_count(db, user, provider):
    from . import competition
    rows = competition.overview(db, user)['items']
    compared, expensive = set(), set()
    for r in rows:
        if provider != 'all' and r['provider'] != provider: continue
        # Compare buyer prices only, on matching units/region/pack. Seller list
        # price and marketplace benchmarks are not a competitor median.
        for group in r['comparisons']:
            own = [dec(w['latest']['own_price']) for w in r['watches'] if w['comparable'] and w.get('latest') and w['latest'].get('own_price') is not None
                   and (w['region'], w['unit'], w['own_quantity']) == (group['region'], group['unit'], group['own_quantity'])]
            if not own or not dec(group['median']): continue
            key = r['sku_id'] or r['offer_id']
            compared.add(key)
            if median(own) > dec(group['median'])*Decimal('1.1'): expensive.add(key)
    return len(expensive), len(compared)


def read(db, user, since=None, until=None, relative='30d', provider='all', threshold=90):
    from .insights_v3 import parameters
    from . import platform_snapshots
    p = parameters(db, user, since=since, until=until, relative=relative, provider=provider)
    params = dict(since=p['since'], until=p['until'], provider=provider, threshold=threshold)
    return platform_snapshots.read(db, user, 'insight_analyses', params, compute)


def compute(db, user, since, until, provider='all', threshold=90):
    core.authorize(user, 'reports.read')
    window = core.period(since+':'+until)
    rights = permissions(user)
    money = 'finance.read' in rights
    items = []
    basis = f'{window.since:%d.%m.%Y}–{window.until:%d.%m.%Y} · {PROVIDERS[provider]}'
    def add(id, title, question, answer, href, numbers=(), reason=None, partial=False, available=True, extra='', spark=None):
        status = 'unavailable' if not available else 'partial' if partial else 'ok'
        sep = '&' if '?' in href else '?'
        items.append(dict(id=id, title=title, question=question, answer=answer if available else 'Нет данных', numbers=list(numbers) if available else [],
                          href=href+sep+urlencode(dict(period=since+':'+until, provider=provider)), status=status,
                          basis=basis+' · '+('полнота подтверждена' if status == 'ok' else 'неполные данные')+(' · '+extra if extra else ''), reason=reason, spark=spark))
    def number(label, value, unit=''):
        return dict(label=label, value=wire(dec(value)) if value is not None else None, unit=unit)
    if 'sales.read' in rights and money:
        from .platform_sales_ui import abc
        data = abc(db, user, window, provider)
        a = [r for r in data['items'] if r['abc'] == 'A']
        revenue = sum((val(r['revenue']) or 0 for r in data['items']), Decimal(0))
        share = ratio(sum((val(r['revenue']) or 0 for r in a), Decimal(0)), revenue)
        ax = sum(r['xyz'] == 'X' for r in a)
        add('abc', 'ABC/XYZ', 'Какие товары кормят, какие нестабильны', f'Главные (A): {len(a)} товаров = {fmt(share, "%")} выручки; стабильный спрос у {ax} из них', '/sales?tab=abc',
            [number('Товары A', len(a)), number('Доля выручки A', share, '%'), number('AX', ax)], available=share is not None,
            partial=any(r['xyz'] is None for r in data['items']), reason='XYZ: 8 полных недель, X ≤ 25 %, Y ≤ 50 % вариации; иначе Z. Для новых товаров мало истории.')
    if 'catalog.read' in rights:
        data = turnover(db, user, window, provider, threshold)
        value = dec(data['known_value']) if data['known_value'] is not None else None
        frozen = dec(data['known_frozen_value']) if data['known_frozen_value'] is not None else None
        frozen_count = fmt(data['frozen_count'])
        answer = f'По известным остаткам {fmt(value, "₽")}; запас > {threshold} дней: {fmt(frozen, "₽")} ({frozen_count} товаров)' if money else f'В остатках {fmt(dec(data["units"]) if data["units"] is not None else None, "шт")}; запас > {threshold} дней: {frozen_count} товаров'
        add('turnover', 'Оборачиваемость и замороженные деньги' if money else 'Оборачиваемость', 'Сколько лежит в остатках', answer, f'/supply?tab=turnover&threshold={threshold}',
            [number('Товары с запасом выше порога', data['frozen_count'])], available=bool(data['items']), partial=not data['complete'], reason=data['reason'], extra=f'порог {threshold} дней; текущий снимок')
    if {'sales.read', 'procurement.read', 'catalog.read'} <= rights:
        data = forecast(db, user, window, provider)
        amount = dec(data['revenue']) if data['revenue'] is not None else None
        months = ('январь', 'февраль', 'март', 'апрель', 'май', 'июнь',
                  'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь')
        label = f"{months[window.until.month - 1]} {window.until.year}"
        projection = f'Прогноз выручки за {label} по темпу последних 28 дней: {fmt(amount, "₽")}. ' if money else ''
        ending = f'За {data["ending_days"]} дней закончатся товары: {data["ending"]}.' if data['ending'] is not None else 'Для прогноза остатков нужны 28 дней истории продаж и актуальные остатки.'
        answer = projection + ending
        add('forecast', 'Прогноз выручки и остатков' if money else 'Прогноз остатков', 'Когда закончится товар', answer, '/supply?tab=replenishment&ending=1',
            [number(f"Закончатся за {data['ending_days']} дней", data['ending'])], available=data['ending'] is not None or amount is not None, partial=True, reason='Для прогноза нужны продажи с начала месяца, последние 28 дней продаж и актуальные остатки. Проверьте загрузку продаж и остатков.')
    if 'sales.read' in rights and money:
        data = elasticity(db, user, window, provider)
        known = [r for r in data['items'] if r['elasticity'] is not None]
        n = len({r['id'] for r in known if dec(r['elasticity']) < Decimal('-1.5')})
        add('elasticity', 'Эластичность цены', 'Как продажи реагируют на цену', f'Чувствительны к цене: {n} из {len({r["id"] for r in known})} товаров', '/sales?tab=elasticity',
            [number('Чувствительные товары', n)], available=bool(known), partial=len(known) < len(data['items']), reason=data['reason'])
    if money:
        data = [r for r in margins(db, user, window, provider) if r['margin'] is not None]
        best = max(data, key=lambda r: dec(r['margin'])) if data else None
        add('margin', 'Маржинальность по каналам', 'Где реально зарабатываем', f'Самая маржинальная — {PROVIDERS[best["id"]]} ({fmt(dec(best["margin"]), "%")})' if best else '', '/finance?tab=unit&group=provider',
            [number('Маржа', dec(best['margin']) if best else None, '%')], available=bool(best), partial=len(data) < (3 if provider == 'all' else 1), reason='Маржа до рекламы, % = прибыль до расходов на рекламу ÷ выручка по начислениям × 100. Проверьте загрузку начислений, себестоимости и расходов на рекламу.')
    if 'sales.read' in rights and money and provider in ('ozon', 'ym'):
        # U22: Ozon/ЯМ campaign statistics are not loaded; ad spend comes from finance charges per SKU.
        from .platform_sales_ui import finance_ads
        data = finance_ads(db, user, window, provider)
        spend, drr = val(data['summary']['spend']), val(data['summary']['drr'])
        add('ads', 'Эффективность рекламы: ДРР и ROMI', 'Окупается ли реклама по товарам', f'Расход {fmt(spend, "₽")}; ДРР {fmt(drr, "%")} по {len(data["items"])} товарам', '/sales?tab=ads',
            [number('ДРР рекламы', drr, '%')], available=bool(data['items']), partial=True, reason=data['reason'])
    elif 'sales.read' in rights and money:
        data = advertising(db, user, window, provider)
        known = [r for r in data['items'] if r['romi'] is not None]
        n = sum(dec(r['romi']) >= 0 for r in known)
        drr = ratio(sum((dec(r['spend']) for r in data['items']), Decimal(0)), sum((dec(r['ads_revenue']) for r in data['items']), Decimal(0)))
        add('ads', 'Эффективность рекламы: ДРР и ROMI', 'Окупается ли реклама по товарам', f'ДРР {fmt(drr, "%")}; окупается {n} из {len(data["items"])} товаров', '/sales?tab=ads',
            [number('ДРР рекламы', drr, '%'), number('Окупается', n)], available=bool(data['items']), partial=True,
            reason=f'Только WB. Нет маржи у {len(data["items"])-len(known)} товаров; ROMI — оценка по юнит-марже.')
    if 'reviews.read' in rights:
        data = feedback_themes(db, user, window, provider)
        add('feedback', 'Темы отзывов', 'О чём жалуются покупатели', '; '.join(f'{r["title"]}: {r["count"]} ({r["delta"]:+d})' for r in data['items']) or 'Жалоб по словарю тем не найдено', '/feedback?tab=insights',
            available=data['total'] > 0, partial=True, reason=data['reason'] if data['total'] else 'Нет загруженных отзывов за период')
    if 'sales.read' in rights:
        data = seasonality(db, user, window, provider)
        known = [r for r in data['items'] if r['index'] is not None]
        best = max(known, key=lambda r: dec(r['index'])) if known else None
        worst = min(known, key=lambda r: dec(r['index'])) if known else None
        answer = f'Пик — {MONTHS[int(best["month"][5:])-1]}, провал — {MONTHS[int(worst["month"][5:])-1]}' if data['complete'] else f'Доступно {len(known)} полных месяцев: нужно 12 для оценки сезонности'
        add('seasonality', 'Сезонность', 'Когда готовить запас', answer, '/sales?tab=trends', available=bool(known), partial=not data['complete'], reason=data['reason'].split('Индекс')[0]+'Индекс = месяц / среднее.', spark=[r['index'] for r in known])
        data = buyouts(db, user, window, provider)
        worst = [r for r in data['items'] if r['returns_rate'] is not None][:3]
        add('buyout', 'Выкуп и возвраты', 'Какие товары чаще возвращают', '; '.join(r['name']+': '+fmt(dec(r['returns_rate']), '%') for r in worst), '/sales?tab=funnel',
            available=bool(worst), partial=any(r['buyout'] is None for r in data['providers']), reason=data['reason'])
        n, total = competition_count(db, user, provider)
        add('competition', 'Сравнение с конкурентами', 'Цена и позиции против ниши', f'Дороже медианы > 10 %: {n} из {total} товаров', '/sales?tab=prices&priceTab=competition',
            [number('Дороже медианы', n)], available=total > 0, partial=True, reason='Текущие сопоставимые наблюдения покупателей (не более 48 часов), одинаковые регион и упаковка.' if total else 'Нет сопоставимых наблюдений. Загрузить конкурентов на вкладке «Конкуренты».', extra='текущий снимок')
    return dict(period=window, items=items)
