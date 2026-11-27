"""Local-only change attribution. Inclusive equal windows, Decimal arithmetic.

Provider rows certify coverage but never contribute amounts. Query count is
independent of SKU count; enrichment is batched across the entire selection.
"""
from collections import defaultdict
from functools import lru_cache
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import case, func, select
from ..models import SKU
from ..workspace_v2_models import WorkspaceProductDetail
from ..report_models import FactSKUDay as Fact, BITS
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceSnapshot as Snapshot, MarketplaceFact as MPFact
from . import calc_settings, reports_v3 as reports, platform_core as core
from .today_metrics import days

ZERO = Decimal(0)
CENT = Decimal('.01')
METRICS = ('revenue', 'revenue_operational', 'units', 'returns', 'ads', 'profit_known', 'commission', 'logistics', 'storage', 'acquiring', 'other_mp_costs')
COSTS = ('commission', 'logistics', 'storage', 'acquiring', 'other_mp_costs', 'ads')
MOSCOW = ZoneInfo('Europe/Moscow')
METRIC_LABELS = dict(revenue='выручка начислений', revenue_operational='выручка', units='продажи в штуках', returns='возвраты', ads='реклама', profit_known='валовая прибыль', commission='комиссия', logistics='логистика', storage='хранение', acquiring='эквайринг', other_mp_costs='прочие расходы площадок')
LABELS = {'price': 'Цена', 'availability': 'Наличие', 'demand': 'Спрос'}
FORMULAS = {'price': '(P1 − P0) × Q1', 'availability': '(S1/D1 − S0/D0) × D1 × v0 × P0', 'demand': '(Q1 − Q0) × P0 − наличие'}


def decimal(value):
    return Decimal(str(value)) if value is not None else ZERO


def wire(value):
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP)) if value is not None else None


def ratio(a, b, scale=100):
    return a * scale / b if a is not None and b else None


def change(current, previous, unit, reason=None):
    delta = current - previous if current is not None and previous is not None else None
    return dict(current=wire(current), previous=wire(previous), delta=wire(delta),
                delta_pct=wire(ratio(delta, abs(previous) if previous else None)), unit=unit, reason=reason)


def periods(db, user, since=None, until=None, relative='30d', compare='previous_period'):
    reports.authorize(user)
    if (since is None) != (until is None):
        raise HTTPException(422, 'Укажите обе границы периода')
    current = core.period(f'{since}:{until}' if since else relative, db=db, user=user)
    if compare not in ('previous_period', 'previous_year'):
        raise HTTPException(422, 'Неизвестный период сравнения')
    if compare == 'previous_year':
        import calendar
        def prior(day):
            return day.replace(year=day.year-1, day=min(day.day, calendar.monthrange(day.year-1, day.month)[1]))
        previous = type(current)(since=prior(current.since), until=prior(current.until))
    else:
        previous = type(current)(since=current.since-(current.until-current.since)-timedelta(days=1), until=current.since-timedelta(days=1))
    return current, previous


def parameters(db, user, since=None, until=None, relative='30d', compare='previous_period', provider='all', category=None, sku_id=None):
    current, _ = periods(db, user, since, until, relative, compare)
    if provider not in ('all', 'wb', 'ozon', 'ym'):
        raise HTTPException(422, 'Неизвестная площадка')
    if sku_id and db.scalar(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.id == sku_id)) is None:
        raise HTTPException(404, 'Товар не найден')
    return dict(since=str(current.since), until=str(current.until), compare=compare, provider=provider, category=category, sku_id=sku_id)


def read(db, user, **kwargs):
    from . import platform_snapshots as snapshots
    params = parameters(db, user, **kwargs)
    return snapshots.read(db, user, 'insights', params, compute)


def decomposition(r0, q0, r1, q1, d0, d1, s0=None, s1=None, *, monetary=True, stock_reason=None):
    """Round price and availability once; demand absorbs only penny rounding."""
    p0, p1 = (r0/q0 if q0 else None), (r1/q1 if q1 else None)
    delta = r1-r0 if monetary else q1-q0
    price = (p1-p0)*q1 if monetary and p0 is not None and p1 is not None else ZERO
    volume = delta-price
    reason = stock_reason
    availability = None
    if s0 is not None and s1 is not None and s0 > 0 and (not monetary or p0 is not None):
        availability = (Decimal(s1)/d1-Decimal(s0)/d0)*d1*(q0/s0)*(p0 if monetary else 1)
    elif not reason:
        reason = 'Нет базовой скорости в наличии' if s0 == 0 else 'Нет базовой цены: новые продажи' if not q0 else 'Нет истории остатков'
    price = decimal(wire(price))
    availability = decimal(wire(availability)) if availability is not None else None
    demand = decimal(wire(delta))-price-(availability or ZERO)
    factors = []
    for key, value in (('price', price), ('availability', availability), ('demand', demand)):
        if key == 'price' and not monetary:
            continue
        formula = FORMULAS[key] if monetary else {'availability': '(S1/D1 − S0/D0) × D1 × v0', 'demand': 'Q1 − Q0 − наличие'}[key]
        factors.append(dict(key=key, label=LABELS[key], value=wire(value), formula=formula, reason=reason if key == 'availability' else None))
    note = 'Новые продажи' if not q0 else 'Продаж нет' if not q1 else None
    return wire(delta), factors, note


def daily_captures(db, tenant, accounts, kind, start, end, *, first_before_hour=None):
    """Yield the latest complete daily capture, or the first before a Moscow hour."""
    query = select(Snapshot).where(Snapshot.tenant_id == tenant, Snapshot.kind == kind,
        Snapshot.account_id.in_(accounts),
        Snapshot.captured_at < datetime.combine(end + timedelta(days=1), time.min, MOSCOW))
    if start is not None:
        query = query.where(Snapshot.captured_at >= datetime.combine(start, time.min, MOSCOW))
    order = (Snapshot.captured_at, Snapshot.id) if first_before_hour is not None else (
        Snapshot.captured_at.desc(), Snapshot.id.desc())
    query = query.order_by(*order).execution_options(yield_per=20)
    seen = set()
    for snap in db.scalars(query):
        if (snap.payload.get('result') or {}).get('coverage_scope') == 'partial':
            continue
        at = snap.captured_at
        if at.tzinfo is None:
            at = at.replace(tzinfo=ZoneInfo('UTC'))
        local = at.astimezone(MOSCOW)
        if first_before_hour is not None and local.hour >= first_before_hour:
            continue
        day = local.date()
        key = snap.account_id, day
        if key not in seen:
            seen.add(key)
            yield snap.account_id, day, snap.payload


def stock_quantities(payload):
    """Available units per marketplace offer. Transit and reserve are separate."""
    observed = {str(v): ZERO for v in payload.get('offers', [])}
    for row in payload.get('rows', []):
        if row.get('kind') != 'stocks' or row.get('category') not in (None, 'quantity', 'available_stock_count', 'ym_fit'):
            continue
        key = str(row.get('sku'))
        quantity = row.get('quantity')
        if quantity is None:
            observed[key] = None
        elif key not in observed or observed[key] is not None:
            observed[key] = observed.get(key, ZERO) + decimal(quantity)
    return observed


def stock_series(db, tenant, accounts, offers, start, end):
    """Latest complete capture per account/day. Missing captures stay unknown."""
    required, linked = defaultdict(set), defaultdict(lambda: defaultdict(set))
    for (account, external), offer in offers.items():
        required[offer.sku_id].add(account)
        linked[account][offer.sku_id].add(external)
    values = {}
    for account, day, payload in daily_captures(db, tenant, accounts, 'stocks', start, end):
        observed = stock_quantities(payload)
        for sku, external_ids in linked[account].items():
            amounts = [observed.get(external) for external in external_ids]
            if all(value is not None for value in amounts):
                values[sku, account, day] = sum(amounts, ZERO)
    return required, values


def compute(db, user, since, until, compare='previous_period', provider='all', category=None, sku_id=None):
    from . import sales_settlement
    current, previous = periods(db, user, date.fromisoformat(since), date.fromisoformat(until), compare=compare)
    tenant, monetary = user['tenant_id'], reports.money_allowed(user)
    settled = sales_settlement.mature(current, sales_settlement.cutoffs(db, tenant), provider)
    excluding = settled != current
    if settled and excluding:
        current, previous = periods(db, user, settled.since, settled.until, compare=compare)
    start, end = min(previous.since, current.since), max(previous.until, current.until)
    accounts = {a.id: a.provider for a in db.scalars(select(Account).where(Account.tenant_id == tenant,
        *([] if provider == 'all' else [Account.provider == provider])))}
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant,
        *([] if category is None else [SKU.category == category]), *([] if sku_id is None else [SKU.id == sku_id])))}
    if sku_id and sku_id not in skus: raise HTTPException(404, 'Товар не найден')
    photos = dict(db.execute(select(WorkspaceProductDetail.sku_id, WorkspaceProductDetail.photo_url).where(
        WorkspaceProductDetail.tenant_id == tenant, WorkspaceProductDetail.sku_id.in_(skus))).all())
    offers = {(o.account_id, o.external_sku): o for o in db.scalars(select(Offer).where(
        Offer.tenant_id == tenant, Offer.account_id.in_(accounts), Offer.sku_id.in_(skus)))}
    # Synthetic/offline facts can exist without Account records; coverage still
    # comes from their provider rows. Never infer a missing day from a sale.
    filters = [Fact.tenant_id == tenant, Fact.day >= start, Fact.day <= end]
    if provider != 'all': filters.append(Fact.provider == provider)
    fields = [func.sum(getattr(Fact, m)).label(m) for m in METRICS]
    flags = [func.min(case(((Fact.complete_mask.op('&')(BITS[m]) == BITS[m]) & getattr(Fact, m).is_not(None) & Fact.completeness[m].as_boolean().is_not(False), 1), else_=0)).label('ok_'+m) for m in METRICS]
    rows = list(db.execute(select(Fact.sku_id, Fact.provider, Fact.account_id, Fact.day, *fields, *flags).where(
        *filters, Fact.grain == 'offer', *([] if category is None and sku_id is None else [Fact.sku_id.in_(skus)])
    ).group_by(Fact.sku_id, Fact.provider, Fact.account_id, Fact.day)).mappings())
    coverage = {(r.account_id, r.day): r for r in db.execute(select(Fact.account_id, Fact.day, *flags).where(
        *filters, Fact.grain == 'provider').group_by(Fact.account_id, Fact.day)).mappings()}
    required, stocks = stock_series(db, tenant, accounts, offers, start, end)
    extra = load_signals(db, tenant, accounts, offers, current, previous)
    # One price report / cause pass for the whole selection, never per SKU.
    from . import price_effect_v2, causes_v2
    price_steps = price_effect_v2.report(db, user, until=current.until).get('items', []) if monetary and accounts else []
    groups = defaultdict(list)
    for r in rows:
        groups['all', 'all'].append(r)
        groups['provider', r['provider']].append(r)
        cat = skus[r['sku_id']].category if r['sku_id'] in skus else 'Без категории'
        groups['category', cat].append(r)
        if r['sku_id'] in skus: groups['sku', r['sku_id']].append(r)
    @lru_cache(maxsize=None)
    def item(kind, key):
        selected = groups[kind, key]
        ids = {r['sku_id'] for r in selected if r['sku_id'] in skus}
        if kind == 'sku': ids.add(key)
        selected_accounts = {r['account_id'] for r in selected} | {a for s in ids for a in required[s] if kind != 'provider' or accounts.get(a) == key}
        if kind == 'all': selected_accounts |= set(accounts)
        elif kind == 'provider': selected_accounts |= {a for a, p in accounts.items() if p == key}
        sums, missing, stock_days, daily = [], [], [], []
        period_signals = []
        for period in (previous, current):
            part = [r for r in selected if period.since <= r['day'] <= period.until]
            unknown = {m for m in METRICS if any(not r['ok_'+m] for r in part)}
            for a in selected_accounts:
                for day in days(period.since, period.until):
                    cover = coverage.get((a, day))
                    unknown.update(m for m in METRICS if cover is None or not cover['ok_'+m])
            if not selected_accounts: unknown.update(METRICS)
            sums.append({m: sum((decimal(r[m]) for r in part), ZERO) if selected_accounts else None for m in METRICS})
            missing.append(unknown)
            series = []
            for day in days(period.since, period.until):
                needed = {(s, a, day) for s in ids for a in required[s] if kind != 'provider' or accounts.get(a) == key}
                available = sum((stocks[k] for k in needed), ZERO) if needed and all(k in stocks for k in needed) else None
                dayrows = [r for r in part if r['day'] == day]
                day_ok = bool(selected_accounts) and all((a, day) in coverage and coverage[a, day]['ok_units'] for a in selected_accounts)
                q = sum((decimal(r['units']) for r in dayrows), ZERO) if day_ok and all(r['ok_units'] for r in dayrows) else None
                rev_ok = day_ok and all(coverage[a, day]['ok_revenue_operational'] for a in selected_accounts) and all(r['ok_revenue_operational'] for r in dayrows)
                r = sum((decimal(r['revenue_operational']) for r in dayrows), ZERO) if rev_ok else None
                series.append(dict(day=str(day), units=wire(q), revenue=wire(r) if monetary else None,
                    price=wire(r/q) if monetary and r is not None and q else None, stock=wire(available)))
            daily.append(series)
            stock_days.append(sum(decimal(p['stock']) > 0 for p in series) if all(p['stock'] is not None for p in series) else None)
            period_signals.append(combine_signals(extra, ids, period, accounts, key if kind == 'provider' else None))
        old, new = sums
        required_metrics = list(METRICS) if monetary else ['units', 'returns']
        incomplete = sorted(set().union(*missing) & set(required_metrics))
        reason = 'Неполные данные: '+', '.join(METRIC_LABELS[m] for m in incomplete) if incomplete else None
        metrics = {}
        visible = ['units', 'returns'] + (['revenue_operational', 'profit_known', 'ads', *COSTS[:-1]] if monetary else [])
        for m in visible:
            metrics[m] = change(new[m], old[m] if settled else None, 'шт' if m in ('units', 'returns') else '₽',
                sales_settlement.NOTE if not settled else 'Неполные данные: '+METRIC_LABELS[m] if m in set().union(*missing) else None)
        for key_metric, values, unit in (
            ('returns_rate', [ratio(s['returns'], s['units']) for s in sums], '%'),
            ('stock', [decimal(d[-1]['stock']) if d[-1]['stock'] is not None else None for d in daily], 'шт'),
            ('rating', [p['rating'] for p in period_signals], '★')):
            metrics[key_metric] = change(values[1], values[0], unit, 'Нет данных' if any(v is None for v in values) else None)
        if monetary:
            expenses = [sum((s[m] for m in COSTS), ZERO) if all(s[m] is not None for m in COSTS) else None for s in sums]
            metrics['mp_costs'] = change(expenses[1], expenses[0], '₽', 'Неполные данные: расходы площадок' if set(COSTS) & set().union(*missing) else None)
            metrics['margin'] = change(*reversed([ratio(s['profit_known'], s['revenue']) for s in sums]), '%',
                'Неполные данные: маржа' if {'profit_known', 'revenue'} & set().union(*missing) else None)
        first_stock = min((d for s, a, d in stocks if s in ids), default=None)
        stock_reason = ('Нет истории остатков до '+first_stock.strftime('%d.%m') if first_stock else 'Нет истории остатков за выбранные периоды') if None in stock_days else None
        if not settled or new['units'] is None or old['units'] is None:
            delta, factors, note = None, [], None
        else:
            delta, factors, note = decomposition(old['revenue_operational'] or ZERO, old['units'], new['revenue_operational'] or ZERO, new['units'],
                Decimal((previous.until-previous.since).days+1), Decimal((current.until-current.since).days+1), *stock_days,
                monetary=monetary, stock_reason=stock_reason)
        signals = signal_items(old, new, period_signals, monetary) if settled else []
        for signal in signals:
            dependencies = {'ads': {'ads', 'revenue_operational'}, 'returns': {'returns', 'units'}}.get(signal['key'], set())
            if dependencies & set().union(*missing):
                signal['reason'] = 'Неполные данные: '+', '.join(METRIC_LABELS[m] for m in sorted(dependencies & set().union(*missing)))
        if monetary and settled:
            steps = [step for step in price_steps if step.get('id') in ids and (kind != 'provider' or step.get('provider') == key)
                and current.since <= date.fromisoformat(step['week']) <= current.until]
            if steps:
                signals.append(dict(key='market_price', label='Цена против рынка', values={'relative_pct': str(steps[0].get('versus_market')) if steps[0].get('versus_market') is not None else None, 'price_before': steps[0].get('price_before'), 'price_now': steps[0].get('price_after')},
                    reason='Сравнение по ступени цены; связь не доказывает причину', strength='0'))
        main = max((f for f in factors if f['value'] is not None), key=lambda f: abs(decimal(f['value'])), default=None)
        strongest = max((s for s in signals if decimal(s.get('strength')) > 0), key=lambda s: decimal(s['strength']), default=None)
        notes = [v for v in (reason, note, stock_reason) if v]
        base = metrics['revenue_operational' if monetary else 'units']
        obj = dict(id=key, name=skus[key].name if kind == 'sku' else 'Все товары' if kind == 'all' else key,
            code=skus[key].code if kind == 'sku' else '', photo_url=photos.get(key) if kind == 'sku' else None,
            metrics=metrics, delta=delta, delta_pct=base['delta_pct'], factors=factors, main_factor=main['key'] if main else None,
            strongest_signal=strongest['key'] if strongest else None, signals=signals, complete=not incomplete and new['units'] is not None,
            notes=notes, status=skus[key].status if kind == 'sku' else None,
            actions=actions(key, main['key'] if main else None, signals) if kind == 'sku' and skus[key].status not in ('paused', 'archived') else [])
        return obj, daily
    products = [item('sku', s)[0] for s in sorted(skus) if ('sku', s) in groups or s == sku_id]
    change_pct = calc_settings.get(db, user['tenant_id'], 'insights.change_pct')
    change_money = calc_settings.get(db, user['tenant_id'], 'insights.change_money')
    change_units = calc_settings.get(db, user['tenant_id'], 'insights.change_units')

    def eligible(p):
        metric = p['metrics']['revenue_operational' if monetary else 'units']
        # No finance permission: rank and threshold on units only, so money
        # cannot be inferred from membership or order.
        threshold = max(change_money if monetary else Decimal(change_units), abs(decimal(metric['previous'])) * change_pct / 100)
        return p['delta'] is not None and abs(decimal(p['delta'])) >= threshold and sum(decimal(p['metrics']['units'][k]) for k in ('current', 'previous')) >= change_units
    ranked = sorted((p for p in products if eligible(p)), key=lambda p: (-abs(decimal(p['delta'])), p['id']))
    growth = [p for p in ranked if decimal(p['delta']) > 0][:10]
    decline = [p for p in ranked if decimal(p['delta']) < 0][:10]
    if monetary and decline and accounts:
        drops = [{'id': p['id'], 'channels': [dict(provider=pr, before=wire(sum((decimal(r['units']) for r in groups['sku', p['id']] if r['provider'] == pr and previous.since <= r['day'] <= previous.until), ZERO)),
            after=wire(sum((decimal(r['units']) for r in groups['sku', p['id']] if r['provider'] == pr and current.since <= r['day'] <= current.until), ZERO))) for pr in set(accounts.values())]} for p in decline]
        causes = causes_v2.drop_causes(db, user, drops)
        for p in decline:
            # Legacy causes describe the latest two weeks, explicitly labelled.
            p['notes'].extend('Текущий сигнал (последние 14 дней): '+v for v in causes.get(p['id'], []))
    total = item('all', 'all')[0]
    return dict(period=current.model_dump(mode='json'), previous_period=previous.model_dump(mode='json'), monetary=monetary,
        unit='₽' if monetary else 'шт', totals=total,
        by_provider=[item('provider', key)[0] for key in sorted({r['provider'] for r in rows} | set(accounts.values()))],
        by_category=[item('category', key)[0] for kind, key in sorted(list(groups)) if kind == 'category'], top_growth=growth, top_decline=decline,
        notes=['Акции: нет данных по товарам', 'Сигналы показывают сопутствующие изменения и не доказывают причинность']
        + (['Данные последних дней дополняются. Сравнение использует только закрытые дни после загрузки.'] if excluding else [])
        + (['Нет данных: факты за выбранные периоды не загружены'] if not rows else []),
        sku=item('sku', sku_id)[0] if sku_id else None, daily=item('sku', sku_id)[1][1] if sku_id else [], previous_daily=item('sku', sku_id)[1][0] if sku_id else [])


def actions(sku, main, signals):
    encoded = quote(sku, safe='')
    out = []
    if main == 'availability': out.append(dict(kind='restock', text='Пополнить', href=f'/supply?tab=replenishment&selected={encoded}'))
    if main == 'price': out.append(dict(kind='price', text='Проверить цену', href=f'/products/{encoded}?tab=economics'))
    for s in signals:
        if s['key'] == 'ads' and decimal(s['values'].get('drr_delta')) > 0:
            out.append(dict(kind='ads', text='Проверить рекламу', href=f'/sales?tab=ads&sku={encoded}'))
        if s['key'] == 'reviews' and decimal(s['values'].get('low_delta')) > 0:
            out.append(dict(kind='reviews', text='Разобрать отзывы', href=f'/feedback?sku={encoded}'))
    out.append(dict(kind='task', text='Создать задачу', href=f'/tasks?create=1&sku={encoded}'))
    return out


def load_signals(db, tenant, accounts, offers, current, previous):
    start, end = min(current.since, previous.since), max(current.until, previous.until)
    result = []
    for f in db.scalars(select(MPFact).where(MPFact.tenant_id == tenant, MPFact.account_id.in_(accounts),
        MPFact.kind.in_(('reviews', 'ads', 'funnel')), MPFact.day >= start, MPFact.day <= end)):
        offer = offers.get((f.account_id, f.external_sku))
        if offer: result.append((offer.sku_id, accounts[f.account_id], f))
    return result


def combine_signals(extra, ids, period, accounts, provider=None):
    rows = [(p, f) for s, p, f in extra if s in ids and (provider is None or p == provider) and period.since <= f.day <= period.until]
    reviews = [decimal(f.quantity) for _, f in rows if f.kind == 'reviews' and f.quantity is not None]
    ad_rows = [(f.raw or {}) for p, f in rows if p == 'wb' and f.kind == 'ads']
    funnel = []
    for p, f in rows:
        if f.kind != 'funnel': continue
        raw = f.raw or {}
        a = raw.get('selected') or {}
        b = raw.get('past') or {}
        interval = a.get('period') or {}
        try:
            begin = date.fromisoformat(str(interval.get('begin', interval.get('start', '')))[:10])
            finish = date.fromisoformat(str(interval.get('end', ''))[:10])
        except ValueError:
            continue
        if period.since <= begin and finish <= period.until:
            funnel.append((getattr(f, "account_id", None), finish, a, b))
    latest = {}
    for account, finish, _, _ in funnel:
        latest[account] = max(latest.get(account, finish), finish)
    funnel = [(a, b) for account, finish, a, b in funnel if latest[account] == finish]
    return dict(rating=sum(reviews, ZERO)/len(reviews) if reviews else None, low=Decimal(sum(r <= 3 for r in reviews)) if reviews else None,
        reviews=Decimal(len(reviews)) if reviews else None,
        clicks=sum((decimal(r.get('clicks')) for r in ad_rows), ZERO) if ad_rows else None,
        views=sum((decimal(r.get('views')) for r in ad_rows), ZERO) if ad_rows else None, funnel=funnel)


def signal_strength(before, after):
    if before is None or after is None: return '0'
    return wire(abs((after-before)*100/before)) if before else '100.00' if after else '0'


def signal_items(old, new, periods, monetary):
    before, after = periods
    low0, low1 = before['low'], after['low']
    low_delta = low1-low0 if low1 is not None and low0 is not None else None
    items = [dict(key='reviews', label='Новые отзывы', values={'low_before': wire(low0), 'low_now': wire(low1), 'low_delta': wire(low_delta),
        'rating_before': wire(before['rating']), 'rating_now': wire(after['rating'])}, reason='Нет загруженных отзывов' if low_delta is None else None, strength=signal_strength(low0, low1)),
        dict(key='returns', label='Доля возвратов', values={'before': wire(ratio(old['returns'], old['units'])), 'now': wire(ratio(new['returns'], new['units']))}, strength=signal_strength(ratio(old['returns'], old['units']), ratio(new['returns'], new['units']))),
        dict(key='traffic', label='Реклама WB: клики и показы', values={k+'_'+p: wire(v[k]) for p, v in (('before', before), ('now', after)) for k in ('views', 'clicks')},
             reason='Нет потока рекламы WB' if after['clicks'] is None else None, strength=signal_strength(before['clicks'], after['clicks']))]
    if monetary:
        d0, d1 = ratio(old['ads'], old['revenue_operational']), ratio(new['ads'], new['revenue_operational'])
        dd = d1-d0 if d0 is not None and d1 is not None else None
        items.append(dict(key='ads', label='Реклама и ДРР', values={'before': wire(old['ads']), 'now': wire(new['ads']),
            'delta': wire(new['ads']-old['ads']) if old['ads'] is not None and new['ads'] is not None else None,
            'drr_before': wire(d0), 'drr_now': wire(d1), 'drr_delta': wire(dd)}, strength=signal_strength(d0, d1)))
    funnels = after['funnel']
    values = {}
    if funnels:
        for p, index in (('now', 0), ('before', 1)):
            totals = {k: sum((decimal(f[index].get(k)) for f in funnels), ZERO) for k in ('openCount', 'cartCount', 'orderCount')}
            values['to_cart_'+p] = wire(ratio(totals['cartCount'], totals['openCount']))
            values['to_order_'+p] = wire(ratio(totals['orderCount'], totals['cartCount']))
        from .funnel_v2 import causes
        now = {k: sum((decimal(f[0].get(k)) for f in funnels), ZERO) for k in ('openCount', 'cartCount', 'orderCount')}
        past = {k: sum((decimal(f[1].get(k)) for f in funnels), ZERO) for k in ('openCount', 'cartCount', 'orderCount')}
        for p in (now, past):
            p.update({k: int(p[k]) for k in ('openCount', 'cartCount', 'orderCount')})
            p['to_cart'] = float(ratio(p['cartCount'], p['openCount'])) if p['openCount'] else None
            p['to_order'] = float(ratio(p['orderCount'], p['cartCount'])) if p['cartCount'] else None
        explanation = '; '.join(causes(dict(now=now, before=past))) or None
    else: explanation = 'Последняя полная неделя воронки не входит в выбранный период'
    items.append(dict(key='funnel', label='Воронка: последняя неделя к предыдущей', values=values, reason=explanation, strength=wire(max((decimal(signal_strength(decimal(values[k+'_before']) if values[k+'_before'] is not None else None, decimal(values[k+'_now']) if values[k+'_now'] is not None else None)) for k in ('to_cart', 'to_order')), default=ZERO)) if values else '0'))
    return items
