"""Team View calculations. Input days are indexed from the Moscow data date."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import ceil, floor
from statistics import mean, median, pstdev

PARAMS_VERSION = 3
COMMON = {
    'revenue_field': 'revenue_operational',  # §0, Q1: sales, net of returns
    'snapshot_lag_days': 1, 'window_end_inclusive': True,  # §0, Q2
    'abc_cuts': (.80, .95), 'xyz_cuts': (.5, 1),  # §1.3, §2.5
    'urgent_days': 5, 'soon_days': 14, 'overstock_days': 60,  # §1.2, §2.2
    'demand_drop': -.20, 'price_risk_gap': .10,  # §1.4, §2.4, §2.6
    'spike_multiple': 1.56, 'spike_baseline': 'median_positive',  # Q18: estimate
    'recovery_days': 7, 'recovery_sales_window': 7,  # §2.6, Q26
    'trend_days': 180, 'trend_min_percent': .1, 'trend_min_r2': .1,  # §3.6
    'trend_normalization': 'availability_adjusted',  # §3.6: candidate
}
PARAMS = {
    'wb': {
        **COMMON, 'trend_cuts': (.75, 1.25), 'acceleration_min_units': 3,
        # Prod reconciliation 18.11: the owner WB sheet dated 17.11 sums sales through 16.11 (74/74 on 7/30/prev30).
        'window_end_inclusive': False,
        'revenue_field': 'gross_sales',  # Seller price before WB discounts, excluding returns.
        'stock_categories': ('quantity', 'inWayToClient', 'inWayFromClient'),
        'stock_capture_before_hour': 5, 'stock_scope': 'offer',
        'price_source': 'closing_snapshot',
        'slowing_week_weight': .5, 'accelerating_week_weight': .7,  # §1.1
        'replenishment_days': 30, 'safety_factor': 1.30, 'hard_overstock_days': 120,  # §1.2
        'price_band': .03, 'low_stock_days': 7, 'price_effect_units': 'now',  # §1.4
        'price_fallback': 'last_known_at_window_end', 'spike_min_days': 1,
        'spike_units': 'excess',  # Q3, Q18–19
        'sales_universe': 'barcode', 'abc_universe': 'nmid', 'kpi_compare': 'period',  # §1.6, Q29
    },
    'ozon': {
        **COMMON, 'stock_window': 90, 'lost_sales_min_ratio': .5,
        'confidence_weights': (.25, .25, .25, .25), 'confidence_sales_target': 30,
        'signal_cuts': (.45, .75), 'demand_cuts': (30, 100),
        'velocity_weights': (.20, .15, .20, .15, .30), 'velocity_floor': .60,
        'rotation_confidence': .50, 'spike_min_days': 2, 'spike_units': 'all',
        'active_day': 'stock_end_positive', 'abc_active_day': 'sales_positive',
        'base_velocity_days': 'positive_sales',  # §2.1, §2.5; Q4, Q14–16, Q18–20
        'oos_confidence': (.40, .70), 'oos_date_offset': 1,  # §2.2, §0
        'supply_windows': (14, 21, 30), 'supply_deduction_days': 21,
        'priority_days_step': 3, 'priority_days_cap': 9, 'priority_confidence': (.45, .70),
        'priority_decision': {'BUY NOW': 10000, 'PLAN BUY': 20000, 'CHECK MANUALLY': 30000,
                              'STOP BUY': 90000, 'NO ACTION': 99000},
        'priority_abc_weight': 100, 'priority_xyz_weight': 10,
        'quantity_decisions': ('BUY NOW', 'PLAN BUY', 'CHECK MANUALLY'),  # §2.3, Q17, Q21–22
        'price_band': .05, 'price_effect_units': 'prev', 'driver_oos_window': 90,  # §2.4
        'kpi_compare': 'snapshot', 'price_index': 'external_index',
        'sales_universe': 'drivers', 'abc_universe': 'catalog',  # §2.6–7, Q23–24, Q29
        'scenario_elasticity': .5, 'scenario_net_price_cut': False,
        'scenario_dead_stock': False, 'scenario_oos_window': 90,  # §2.7, Q27
    },
}
WB_RISKS = ('OOS', 'URGENT', 'SOON', 'OK', 'OVERSTOCK', 'HARD_OVERSTOCK', 'DEAD_STOCK', 'NO_SALES_NO_STOCK')
WB_BUY = dict(zip(WB_RISKS, ('URGENT_BUY', 'URGENT_BUY', 'BUY_SOON', 'NO_ACTION',
                             'STOP_BUY', 'STOP_BUY', 'STOP_BUY', 'CHECK_MANUAL')))
OZ_BUY = {
    'REAL RISK': 'BUY NOW', 'SOON': 'PLAN BUY', 'LOW ROTATION': 'CHECK MANUALLY',
    'LOW CONFIDENCE RISK': 'CHECK MANUALLY', 'OVERSTOCK': 'STOP BUY',
    'SLOW / DEAD STOCK': 'STOP BUY', 'OK': 'NO ACTION', 'NO STOCK / NO SALES': 'NO ACTION',
}
OZ_COMMENTS = {
    'REAL RISK': 'Срочно пополнить', 'SOON': 'Запланировать поставку',
    'LOW ROTATION': 'Проверить низкую оборачиваемость',
    'LOW CONFIDENCE RISK': 'Проверить полноту данных перед закупкой',
    'OVERSTOCK': 'Приостановить закупку: избыток запаса',
    'SLOW / DEAD STOCK': 'Приостановить закупку: нет спроса',
    'OK': 'Запаса достаточно', 'NO STOCK / NO SALES': 'Нет остатка и продаж',
}


def rounded(value, places=2):
    return float(Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)) if value is not None else None


def ratio(numerator, denominator, default=None):
    return numerator / denominator if numerator is not None and denominator else default


def total(values):
    values = list(values)
    return sum(values) if all(v is not None for v in values) else None


def rate(current, previous):
    return ratio(current, previous) - 1 if current is not None and previous else None


def promo(units, suffix, p):
    if any(v is None for v in units):
        return {f'{key}_30d_{suffix}': None for key in ('promo_days', 'base_velocity', 'promo_velocity', 'promo_share')} | {
            f'marketing_spike_{suffix}': None, f'promo_units_{suffix}': None, f'spike_excess_{suffix}': None}
    positive = [u for u in units if u > 0]
    baseline = (median(positive) if p['spike_baseline'] == 'median_positive' else mean(positive)) if positive else 0
    spikes = [u for u in positive if u > baseline and u >= baseline * p['spike_multiple']]
    amount = sum(spikes)
    return {f'promo_days_30d_{suffix}': len(spikes),
            f'base_velocity_30d_{suffix}': ratio(sum(positive) - amount,
                len(positive) if p.get('base_velocity_days') != 'calendar' else len(units), 0),
            f'promo_velocity_30d_{suffix}': ratio(amount, len(spikes), 0),
            f'promo_share_30d_{suffix}': ratio(amount, sum(units), 0),
            f'marketing_spike_{suffix}': 'YES' if len(spikes) >= p['spike_min_days'] else 'NO',
            f'promo_units_{suffix}': amount, f'spike_excess_{suffix}': rounded(sum(u - baseline for u in spikes), 0)}


def aggregate(provider, end, daily, stock, p=None):
    """Missing days are None. A covered day with no sale is passed as (0, 0)."""
    p = PARAMS[provider] if p is None else p
    end -= timedelta(days=not p['window_end_inclusive'])
    dates = [end - timedelta(days=i) for i in range(p['trend_days'])]
    units, revenue = zip(*(daily.get(d, (None, None)) for d in dates))
    out = {}
    for suffix, start, stop in (('7d', 0, 7), ('14d', 0, 14), ('30d', 0, 30),
                                ('90d', 0, 90), ('prev_7d', 7, 14), ('prev_30d', 30, 60)):
        out['sales_' + suffix] = total(units[start:stop])
        out['revenue_' + suffix] = total(revenue[start:stop])
    history = p.get('stock_window', 90)
    observed = [(i, stock[d]) for i, d in enumerate(dates[:history]) if stock.get(d) is not None]
    active = [units[i] for i, s in observed if s > 0]
    sold_days = (active if p.get('abc_active_day') == 'stock_end_positive' else
                 [u for u in units[:90] if u is not None and u > 0])
    active_sales = total(active)
    active_mean = ratio(active_sales, len(active), 0 if not active else None)
    out.update(stock_history_days=len(observed), days_in_stock=len(active),
               days_oos=len(observed) - len(active), sales_per_active_day=active_mean,
               stddev_units_active_days=pstdev(active) if active and active_sales is not None else None,
               std_daily_sales_90d=pstdev(units[:90]) if out['sales_90d'] is not None else None,
               cv_active=ratio(pstdev(sold_days), mean(sold_days)) if sold_days and total(sold_days) is not None and out['sales_90d'] is not None else None,
               stock_before=stock.get(end - timedelta(days=p['recovery_days'])),
               revenue_series=list(reversed(revenue)), stock_observations=len(observed),
               driver_days_oos=sum(value == 0 for d in dates[:p.get('driver_oos_window', history)]
                                   if (value := stock.get(d)) is not None),
               scenario_days_oos=sum(value == 0 for d in dates[:p.get('scenario_oos_window', history)]
                                     if (value := stock.get(d)) is not None))
    return out | promo(units[:30], 'now', p) | promo(units[30:60], 'prev', p)


def wb_forecast(a, p):
    result = {k: a.get(k) for k in ('sales_7d', 'sales_14d', 'sales_30d', 'sales_prev_30d', 'stock_now', 'price_now')}
    for days in (7, 14, 30):
        result[f'avg_day_{days}d'] = ratio(a.get(f'sales_{days}d'), days)
    week, month = result['avg_day_7d'], result['avg_day_30d']
    trend = ratio(week, month, 0 if month == 0 else None)
    lo, hi = p['trend_cuts']
    status = (None if trend is None else 'NO_SALES' if not month else 'SLOWING' if trend < lo else
              'ACCELERATING' if trend > hi else 'FLAT')
    velocity = month if status is not None else None
    weight = None
    if week and status == 'SLOWING':
        weight = p['slowing_week_weight']
    elif status == 'ACCELERATING' and a['sales_7d'] >= p['acceleration_min_units']:
        weight = p['accelerating_week_weight']
    if weight is not None:
        velocity = weight * week + (1 - weight) * month
    price, units = a.get('price_now'), a.get('sales_30d')
    return dict(result, trend_ratio=trend, trend_status=status, forecast_velocity=velocity,
                days_to_oos=ratio(a.get('stock_now'), velocity),
                forecast_30d=velocity * 30 if velocity is not None else None,
                revenue_30d_est=price * units if price is not None and units is not None else None)


def wb_replenishment(f, abc, p):
    s, v, d = f['stock_now'], f['forecast_velocity'], f['days_to_oos']
    target = ceil(v * p['replenishment_days'] * p['safety_factor']) if v is not None else None
    risk = None
    if s is not None and v is not None:
        if not v:
            risk = 'DEAD_STOCK' if s else 'NO_SALES_NO_STOCK'
        elif not s:
            risk = 'OOS'
        elif d < p['urgent_days']:
            risk = 'URGENT'
        elif d < p['soon_days']:
            risk = 'SOON'
        elif d > p['hard_overstock_days']:
            risk = 'HARD_OVERSTOCK'
        elif d > p['overstock_days']:
            risk = 'OVERSTOCK'
        else:
            risk = 'OK'
    return {**f, **{k: abc.get(k) for k in ('abc_class', 'xyz_class', 'abcxyz_class')},
            'velocity_30d': v, 'target_stock_30d': target, 'risk_flag': risk, 'buy_decision': WB_BUY.get(risk),
            'recommended_qty': max(0, target - s) if target is not None and s is not None else None}


def ozon_risk(s, v, d, c, p):
    if s is None or v is None:
        return None
    if not v:
        return 'SLOW / DEAD STOCK' if s else 'NO STOCK / NO SALES'
    if not s:
        low, high = p['oos_confidence']
        return 'REAL RISK' if c >= high else 'SOON' if c >= low else 'LOW CONFIDENCE RISK'
    if c < p['rotation_confidence']:
        return 'LOW ROTATION'
    if d < p['urgent_days']:
        return 'REAL RISK'
    if d < p['soon_days']:
        return 'SOON'
    return 'OVERSTOCK' if d > p['overstock_days'] else 'OK'


def ozon_forecast(a, end, p):
    n = p['stock_window']
    out = {key: a.get(key) for key in ('stock_now', 'sales_7d', 'sales_14d', 'sales_30d', 'sales_90d',
           'stock_history_days', 'days_in_stock', 'days_oos', 'sales_per_active_day', 'stddev_units_active_days')}
    s7, s14, s30, s90 = (out[f'sales_{d}d'] for d in (7, 14, 30, 90))
    hist, active = out['stock_history_days'], out['days_in_stock']
    spad, std = out['sales_per_active_day'], out['stddev_units_active_days']
    stock_ratio = ratio(active, hist, 0)
    cv = a.get('forecast_cv', ratio(std, spad))
    lost = out['days_oos'] * spad if stock_ratio >= p['lost_sales_min_ratio'] and spad is not None else 0
    adjusted = s90 + lost if s90 is not None else None
    velocity = rounded(ratio(adjusted, n))
    avg7, avg14, avg30, avg90 = (ratio(u, d) for u, d in ((s7, 7), (s14, 14), (s30, 30), (s90, n)))
    conf_parts = (min(1, hist / n), stock_ratio, ratio(1, 1 + cv) if cv is not None else 0,
                  min(1, s90 / p['confidence_sales_target']) if s90 is not None else 0)
    conf = rounded(sum(w * x for w, x in zip(p['confidence_weights'], conf_parts))) if hist else 0
    med, high = p['signal_cuts']
    slow, fast = p['demand_cuts']
    if conf < p['rotation_confidence'] and s7 and avg90 is not None:
        raw = rounded(avg90)
    else:
        terms = (avg7, avg14, avg30, avg90, velocity)
        raw = rounded(sum(w * x for w, x in zip(p['velocity_weights'], terms))) if None not in terms else None
    clean = (rounded(a['base_velocity_30d_now']) if a.get('marketing_spike_now') == 'YES' else
             max(raw, rounded(p['velocity_floor'] * avg30)) if raw is not None and avg30 is not None else None)
    stock = out['stock_now']
    d = ratio(stock, clean)
    prev_units = a.get('promo_units_prev')
    sold_price = ratio(a.get('revenue_30d'), s30, 0 if s30 == 0 else None)
    out.update(sales_on_stock_window=s90, avg_day_7d=avg7, avg_day_14d=avg14, avg_day_30d=avg30,
               avg_day_stock_window=avg90, in_stock_ratio=stock_ratio, lost_sales=lost, adjusted_demand=adjusted,
               adjusted_velocity=velocity, cv_active_days=cv, confidence_score=conf,
               signal_quality='HIGH' if conf >= high else 'MEDIUM' if conf >= med else 'LOW',
               demand_class=None if s90 is None else 'FAST' if s90 >= fast else 'MEDIUM' if s90 >= slow else 'SLOW',
               sales_share_30_in_90=ratio(s30, s90, 0 if s90 == 0 else None),
               active_day_intensity=ratio(spad, avg90, 0 if avg90 == 0 else None),
               trend_30_vs_stock_window=rate(avg30, avg90) if avg90 else 0 if avg90 == 0 else None,
               raw_forecast_velocity=raw, clean_forecast_velocity=clean, forecast_velocity=clean,
               days_to_oos=d, oos_date=str(end + timedelta(days=p['oos_date_offset'] + floor(d))) if d is not None else None,
               risk_flag=ozon_risk(stock, clean, d, conf, p), promo_effect_prev_units=prev_units,
               promo_effect_prev_revenue_est=prev_units * sold_price if prev_units is not None and sold_price is not None else None)
    for suffix in ('now', 'prev'):
        for key in ('promo_days', 'base_velocity', 'promo_velocity', 'promo_share'):
            field = f'{key}_30d_{suffix}'
            out[field] = a.get(field)
        out[f'marketing_spike_{suffix}'] = a.get(f'marketing_spike_{suffix}')
    if stock is not None and clean is not None:
        for days in p['supply_windows']:
            out[f'qty_for_{days}d'] = max(0, ceil(Decimal(str(clean)) * days - Decimal(str(stock))))
    return {k: rounded(v) if isinstance(v, float) else v for k, v in out.items()}


def ozon_replenishment(a, f, abc, end, p):
    risk, conf, d = f['risk_flag'], f['confidence_score'], f['days_to_oos']
    decision = OZ_BUY.get(risk)
    group = abc.get('abc')
    important = group in ('A', 'B')
    priority = ('HIGH' if important else 'MEDIUM') if decision == 'BUY NOW' else (
        'MEDIUM' if decision == 'PLAN BUY' and important or risk == 'LOW CONFIDENCE RISK' else 'LOW')
    rank = None
    if decision and group and abc.get('xyz'):
        low, high = p['priority_confidence']
        bucket = min(p['priority_days_cap'], floor(d / p['priority_days_step'])) if d else p['priority_days_cap']
        pen = 0 if conf >= high else 1 if conf >= low else 2
        rank = p['priority_decision'][decision] + p['priority_abc_weight'] * ('ABC'.index(group) + 1)
        rank += p['priority_xyz_weight'] * ('XYZ'.index(abc['xyz']) + 1) + bucket + pen
    inbound = a.get('inbound', [])
    dated = [(eta, qty) for eta, qty in inbound if eta]
    eta = min((day for day, _ in dated), default=None)
    qty = sum(q for day, q in dated if day == eta) if eta else sum(q for day, q in inbound if day is None)
    days = max(0, (eta - end - timedelta(days=p['oos_date_offset'])).days) if eta else None
    demand = f['forecast_velocity'] * days if days is not None and f['forecast_velocity'] is not None else None
    gap = f['stock_now'] - demand if demand is not None and f['stock_now'] is not None else None
    counts = {f'inbound_{n}d': sum(q for day, q in dated if day <= end + timedelta(days=n + p['oos_date_offset']))
              for n in (p['supply_deduction_days'], 30)}
    raw = f.get('qty_for_14d' if f['demand_class'] == 'SLOW' else 'qty_for_21d')
    after = max(0, raw - counts[f"inbound_{p['supply_deduction_days']}d"]) if raw is not None else None
    competitor, price = a.get('competitor_price_now'), a.get('price_now')
    return {**f, **{k: abc.get(k) for k in ('abc', 'xyz', 'abc_xyz')}, **counts,
            'priority_rank': rank, 'buy_priority': priority if decision else None, 'buy_decision': decision,
            'recommended_qty_raw': raw, 'recommended_qty_after_inbound': after,
            'final_recommended_qty': after if decision in p['quantity_decisions'] else 0 if decision else None,
            'price_now': price, 'competitor_price_now': competitor, 'price_gap_pct': rounded(rate(price, competitor)),
            'manager_comment': OZ_COMMENTS.get(risk), 'next_eta_date': str(eta) if eta else None,
            'next_inbound_qty': qty, 'inbound_without_eta': sum(q for day, q in inbound if day is None),
            'days_until_eta': days, 'demand_until_eta': rounded(demand), 'gap_before_eta': rounded(gap),
            'survive_until_eta_flag': ('YES' if gap >= 0 else 'NO') if gap is not None else
                                    'NO ETA' if inbound else 'NO INBOUND'}


def abc_rows(provider, items, p):
    lo, hi = p['abc_cuts']
    x, y = p['xyz_cuts']
    overall = total(a.get('revenue_90d') for a in items)
    cumulative = 0
    for a in sorted(items, key=lambda row: -(row.get('revenue_90d') or 0)):
        share = ratio(a.get('revenue_90d'), overall)
        if share is not None:
            cumulative += share
        abc = None if share is None else 'A' if cumulative <= lo else 'B' if cumulative <= hi else 'C'
        out = {k: a.get(k) for k in ('revenue_30d', 'revenue_90d')}
        if provider == 'wb':
            avg = ratio(a.get('sales_90d'), 90)
            std = a.get('std_daily_sales_90d')
            cv = ratio(std, avg)
            xyz = ('NO_SALES' if a['sales_30d'] == 0 else 'X' if cv <= x else 'Y' if cv <= y else 'Z') if cv is not None else (
                'NO_SALES' if a.get('sales_30d') == 0 else None)
            out.update(abc_class=abc, xyz_class=xyz, abcxyz_class=abc + xyz if abc and xyz else None,
                       revenue_share_90d=share, cumulative_share_90d=cumulative if share is not None else None,
                       sales_30d=a.get('sales_30d'), avg_daily_sales_90d=avg, std_daily_sales_90d=std, cv_sales_90d=cv)
        else:
            cv = a.get('cv_active')
            xyz = 'Z' if cv is None else 'X' if cv <= x else 'Y' if cv <= y else 'Z'
            out.update({k: a.get(k) for k in ('days_in_stock', 'days_oos', 'in_stock_ratio', 'confidence_score',
                                             'signal_quality', 'demand_class')})
            out.update(abc=abc, xyz=xyz, abc_xyz=abc + xyz if abc else None,
                       cv_active=cv, revenue_share=share, cum_share=cumulative if share is not None else None,
                       sales_per_active_day=ratio(a.get('sales_90d'), a.get('days_in_stock'), 0),
                       action='GROW' if abc in ('A', 'B') else 'CLEANUP' if abc and a.get('demand_class') == 'SLOW'
                       else 'WATCH' if abc else None)
            out = {k: rounded(v) if isinstance(v, float) else v for k, v in out.items()}
        yield a, out


def wb_driver(u0, u1, pct, risk, stock, d, p):
    if not u0 and not u1:
        return 'No Sales / No Signal'
    if not u0:
        return 'New SKU'
    if stock == 0:
        return 'OOS / Availability'
    if u0 == u1:
        return 'Mixed / Review'
    if u1 < u0:
        if risk in ('URGENT', 'SOON', 'OOS'):
            return 'OOS / Availability'
        if pct is not None and pct >= p['price_band']:
            return 'Negative Price Response'
        return 'Demand Weakness / Non-price' if u1 / u0 - 1 <= p['demand_drop'] else 'Demand Drop'
    if d is not None and d < p['low_stock_days']:
        return 'Availability / Low Stock'
    return {'Price Up': 'Strong Demand / Inelastic', 'Price Down': 'Positive Price Response'}.get(price_label(pct, p), 'Growth')


def ozon_driver(u0, u1, label, days_oos, p):
    if not u0 and u1:
        return 'New SKU'
    if u0 == u1:
        return 'Mixed / Review' if label == 'Flat Price' else 'Low Price Sensitivity'
    if u1 > u0:
        return {'Price Up': 'Strong Demand / Inelastic', 'Price Down': 'Positive Price Response'}.get(label, 'Growth')
    if days_oos and u1 / u0 - 1 <= p['demand_drop']:
        return 'OOS / Availability'
    return {'Price Up': 'Negative Price Response', 'Price Down': 'Demand Weakness / Non-price'}.get(label, 'Demand Drop')


def price_label(pct, p):
    band = p['price_band']
    return 'Price Up' if pct is not None and pct >= band else 'Price Down' if pct is not None and pct <= -band else 'Flat Price'


def driver(provider, a, f, p):
    u0, u1, r0, r1 = (a.get(k) for k in ('sales_prev_30d', 'sales_30d', 'revenue_prev_30d', 'revenue_30d'))
    wb = provider == 'wb'
    price0 = (a.get('price_at_prev') if wb else 0) if u0 == 0 else ratio(r0, u0)
    price1 = (a.get('price_at_now', a.get('price_now')) if wb else 0) if u1 == 0 else ratio(r1, u1)
    pct = 0 if not wb and price0 == 0 and price1 is not None else rate(price1, price0)
    diff = u1 - u0 if None not in (u1, u0) else None
    math = business = None
    days_oos = f.get('days_to_oos') if wb else a.get('driver_days_oos', f.get('days_oos', 0)) if f else 0
    if diff is not None:
        label = 'New Price' if not wb and price0 == 0 and u1 else price_label(pct, p)
        direction = 'Volume Down' if diff < 0 else 'Volume Up' if diff > 0 else 'Flat Volume'
        math = f'{label} / {direction}'
        if wb:
            if not u0 and u1:
                math = 'New SKU / Volume Up'
            elif not u1 and u0:
                math = 'Lost Sales / Volume Down'
            business = wb_driver(u0, u1, pct, f.get('risk_flag'), a.get('stock_now'), days_oos, p)
        else:
            business = ozon_driver(u0, u1, label, days_oos, p)
    # Team View uses different price-effect bases (§1.4, §2.4). Ozon leaves an interaction term.
    base = u1 if p['price_effect_units'] == 'now' else u0
    spike = a.get('spike_excess_now' if p['spike_units'] == 'excess' else 'promo_units_now')
    out = dict(revenue_now=r1, revenue_prev=r0, delta=r1-r0 if None not in (r1, r0) else None,
               units_now=u1, units_prev=u0, units_delta=diff, price_now=price1, price_prev=price0,
               price_delta_pct=pct, price_effect=(price1-price0)*base if None not in (price1, price0, base) else None,
               volume_effect=diff*price0 if None not in (diff, price0) else None,
               math_driver=math, business_driver=business, days_oos=0 if wb and f.get('forecast_velocity') == 0 else days_oos,
               clean_velocity=f.get('forecast_velocity', 0), stock_now=a.get('stock_now'),
               risk_flag=f.get('risk_flag'), buy_decision=f.get('buy_decision'), trend_status=f.get('trend_status'))
    if wb:
        out.update(marketing_spike=a.get('marketing_spike_now'),
                   marketing_spike_effect=spike*price1 if None not in (spike, price1) else None,
                   promo_effect=None, promo_revenue_est=None)
    else:
        for key in ('marketing_spike_now', 'marketing_spike_prev', 'promo_effect_prev_units', 'promo_effect_prev_revenue_est'):
            out[key] = f.get(key, 0 if key.startswith('promo_effect') else None)
        out = {k: rounded(v) if isinstance(v, float) else v for k, v in out.items()}
    return out


def trend(values, previous, p):
    def ols(series):
        if len(series) < 2 or None in series or not mean(series):
            return None, None
        x = [(i - (len(series) - 1) / 2) for i in range(len(series))]
        average = mean(series)
        y = [value - average for value in series]
        xy = sum(a * b for a, b in zip(x, y))
        xx, yy = sum(a*a for a in x), sum(b*b for b in y)
        return 100 * xy / xx / average, xy**2 / (xx * yy) if yy else 0

    angle, r2 = ols(values)
    half = p['trend_days'] // 2
    old, _ = ols(values[:half])
    new, _ = ols(values[half:])
    acceleration = new - old if None not in (new, old) else None
    status = None if angle is None else ('Ровно / шум' if abs(angle) < p['trend_min_percent'] or r2 < p['trend_min_r2']
                                        else 'Рост' if angle > 0 else 'Снижение')
    out = dict(angle=angle, acceleration=acceleration, status=status, r2=r2)
    for key in ('angle', 'acceleration'):
        base = previous.get(key)
        out[key + '_delta_pp'] = out[key] - base if None not in (out[key], base) else None
    return out


def driver_summary(drivers):
    groups = defaultdict(list)
    for row in drivers:
        if row['business_driver']:
            groups[row['business_driver']].append(row)
    result = [dict(business_driver=key, units_delta=total(r['units_delta'] for r in rows),
                   delta=total(r['delta'] for r in rows)) for key, rows in groups.items()]
    return sorted(result, key=lambda row: row['delta'] or 0)


def recovery(provider, rows):
    current = sum(a.get('risk_flag') == 'OOS' if provider == 'wb' else a.get('stock_now') == 0 for a in rows)
    comparable = [a for a in rows if a.get('stock_before') is not None and a.get('stock_now') is not None]
    absent = [a for a in comparable if a['stock_before'] == 0]
    restocked = [a for a in absent if a['stock_now'] > 0]
    recovered = sum((a.get('recovery_sales') or 0) > 0 for a in restocked)
    complete = bool(rows) and len(comparable) == len(rows)
    before = len(absent) if complete else None
    recoverable = complete and all(a.get('recovery_sales') is not None for a in restocked)
    return dict(oos_now=current if all(a.get('stock_now') is not None for a in rows) else None,
                oos_before=before, oos_trend=rate(current, before), restocked=len(restocked) if complete else None,
                recovered=recovered if recoverable else None,
                suppressed=len(restocked) - recovered if recoverable else None,
                recovery_rate=ratio(recovered, len(restocked)) if recoverable else None,
                stock_comparable=len(comparable))


def dashboard(provider, items, universe, drivers, replenishment, top, prior, p):
    ozon = provider == 'ozon'
    sales_items = universe if ozon else items
    universe_keys = {a['row_key'] for a in universe}
    if ozon and p['sales_universe'] == 'catalog':
        drivers_for_sales = [r for r in drivers if r['row_key'] in universe_keys]
    else:
        drivers_for_sales = drivers
    kpi = {key: total(a.get(field) for a in rows) for key, field, rows in (
        ('revenue_7d', 'revenue_7d', sales_items), ('sales_7d', 'sales_7d', sales_items),
        ('revenue_30d', 'revenue_now', drivers_for_sales), ('sales_30d', 'units_now', drivers_for_sales))}
    population = replenishment
    kpi.update(active_sku=sum((r['units_now'] or 0) > 0 for r in drivers_for_sales),
               new_sku=sum(r['business_driver'] == 'New SKU' and r['row_key'] in universe_keys for r in drivers),
               urgent=sum(r['buy_decision'] in ('URGENT_BUY', 'BUY NOW') for r in population),
               soon=sum(r['risk_flag'] == 'SOON' for r in population),
               overstock=sum(r['risk_flag'] in ('OVERSTOCK', 'HARD_OVERSTOCK') for r in population),
               dormant=sum(r['risk_flag'] in ('NO_SALES_NO_STOCK', 'NO STOCK / NO SALES') for r in population),
               stop_buy=sum(r['buy_decision'] in ('STOP BUY', 'STOP_BUY') for r in population),
               manual=sum(r['buy_decision'] in ('CHECK MANUAL', 'CHECK_MANUAL', 'CHECK MANUALLY') for r in population),
               sku_count=len(population))
    if kpi['revenue_7d'] is None:
        for key in ('urgent', 'soon', 'overstock', 'dormant', 'stop_buy'):
            if kpi[key] == 0:
                kpi[key] = None
    previous = dict(revenue_7d=total(a.get('revenue_prev_7d') for a in sales_items),
                    sales_7d=total(a.get('sales_prev_7d') for a in (items if ozon else sales_items)),
                    revenue_30d=total(r['revenue_prev'] for r in drivers_for_sales), sales_30d=total(r['units_prev'] for r in drivers_for_sales),
                    active_sku=sum((r['units_prev'] or 0) > 0 for r in drivers_for_sales))
    dynamics = {k: rate(total(a.get('sales_7d') for a in items) if ozon and k == 'sales_7d' else kpi[k], v)
                for k, v in previous.items()}
    comparison = prior.get('kpi', {}) if p['kpi_compare'] == 'snapshot' else previous
    changes = {k: rate(v, comparison.get(k)) for k, v in kpi.items()}
    series = [total(a.get('revenue_series', [None] * p['trend_days'])[i] for a in items)
              for i in range(p['trend_days'])]
    adjusted = [total(a.get('adjusted_revenue_series', [None] * p['trend_days'])[i] for a in items)
                for i in range(p['trend_days'])] if ozon else []
    by_key = {row['row_key']: row for row in replenishment}
    recovery_rows = [dict(a, risk_flag=by_key[a['row_key']]['risk_flag']) for a in universe]
    weighted = [(a, a.get('revenue_30d' if ozon else 'sales_30d')) for a in universe]
    def avg(field, weighted_avg=False):
        valid = [(a[field], weight if weighted_avg else 1) for a, weight in weighted
                 if a.get(field) is not None and (not ozon or a[field] > 0) and (not weighted_avg or weight is not None)]
        return ratio(sum(v*w for v, w in valid), sum(w for _, w in valid))

    pricing = dict(price_average=avg('price_now'), price_weighted=avg('price_now', True),
                   competitor_average=avg('competitor_price_now'), competitor_weighted=avg('competitor_price_now', True),
                   weighted_price_index=avg('external_price_index', True))
    index = pricing['weighted_price_index']
    pricing['weighted_price_gap'] = index - 1 if index is not None else None
    pricing_changes = {k: rate(v, prior.get('pricing', {}).get(k)) for k, v in pricing.items()} if ozon else {}
    urgent = [r for r in replenishment if r['buy_decision'] in (('BUY NOW', 'PLAN BUY') if ozon else ('URGENT_BUY',))
              and (not ozon or (r.get('stock_now') or 0) > 0)]
    price_risk = [a for a in top if (a.get('price_gap_pct') or 0) > p['price_risk_gap']]
    return dict(kpi=kpi, changes=changes, dynamics=dynamics, pricing=pricing, pricing_changes=pricing_changes,
                trend=trend(series, prior.get('trend', {}), p), normalized_trend=trend(adjusted, prior.get('normalized_trend', {}), p),
                recovery=recovery(provider, recovery_rows), driver_summary=driver_summary(drivers),
                sections={
                    'top': top[:10], 'negative': [r for r in drivers if (r['delta'] or 0) < 0][:15],
                    'urgent': sorted(urgent, key=lambda r: r['days_to_oos'] if r['days_to_oos'] is not None else float('inf'))[:10],
                    'dormant': [dict(r, days_oos=(p['stock_window'] - r.get('days_in_stock', 0)) if ozon else r['days_to_oos'])
                                for r in replenishment if r['risk_flag'] in ('NO_SALES_NO_STOCK', 'NO STOCK / NO SALES')][:15],
                    'price_risk': sorted(price_risk, key=lambda r: -r['price_gap_pct'])[:15]})


def scenarios(top, drivers, p):
    restored, repriced, core, capital = [], [], [], []
    for row in top:
        days = row.get('scenario_days_oos', row.get('days_oos'))
        v, price = row.get('forecast_velocity'), row.get('price_now')
        if days and v:
            lost = rounded(days * v)
            restored.append(dict(row, lost_units=lost, lost_revenue=lost * price if price is not None else None))
        gap, units, rival = (row.get(k) for k in ('price_gap_pct', 'sales_30d', 'competitor_price_now'))
        if gap is not None and gap > p['price_risk_gap'] and units and rival is not None:
            extra = rounded(units * gap * p['scenario_elasticity'])
            upside = extra * rival
            if p['scenario_net_price_cut'] and price is not None:
                upside -= units * (price - rival)
            repriced.append(dict(row, extra_units=extra, extra_revenue=upside))
        if row.get('abc') in ('A', 'B') and row.get('risk_flag') != 'OVERSTOCK':
            core.append(row)
        risks = ('OVERSTOCK', 'SLOW / DEAD STOCK') if p['scenario_dead_stock'] else ('OVERSTOCK',)
        if row.get('risk_flag') in risks:
            capital.append(row['stock_now'] * price if price is not None else None)
    current = total(r.get('revenue_30d') for r in top)
    upside, recovered = total(r['extra_revenue'] for r in repriced), total(r['lost_revenue'] for r in restored)
    healthy = total(r['revenue_30d'] for r in core)
    potential = total((current, upside, recovered))
    def loss(key):
        change = total(r['delta'] for r in drivers if r['business_driver'] == key)
        return -change if change is not None else None

    return dict(kpi=dict(revenue_30d=current, observed_oos_impact=loss('OOS / Availability'), modeled_oos_recovery=recovered,
                         modeled_lost_units=total(r['lost_units'] for r in restored),
                         no_oos_revenue=total((current, recovered)), observed_price_impact=loss('Negative Price Response'),
                         modeled_price_upside=upside, modeled_extra_units=total(r['extra_units'] for r in repriced),
                         healthy_revenue=healthy, healthy_count=len(core), healthy_share=ratio(healthy, current),
                         healthy_average=ratio(healthy, len(core)), capital_at_risk=total(capital),
                         capital_share=ratio(total(capital), current), potential_revenue=potential,
                         potential_upside=rate(potential, current)),
                sections={'oos': sorted(restored, key=lambda r: -(r['lost_revenue'] or 0))[:10],
                          'price': sorted(repriced, key=lambda r: -r['extra_revenue'])[:10], 'core': core[:10]})


def build_views(provider, end, items, abc_items=None, prior=None, p=None):
    p = PARAMS[provider] if p is None else p
    wb = provider == 'wb'
    catalog = [a for a in items if a.get('catalog', True)]
    ident = ('row_key', 'sku_id', 'name', 'nmID', 'barcode', 'offer_id', 'account_label')
    def row(a, values):
        return {key: a[key] for key in ident if key in a} | values | {'snapshot_date': str(end)}

    forecasts = {a['row_key']: wb_forecast(a, p) if wb else ozon_forecast(a, end, p) for a in catalog}
    abc_input = abc_items if abc_items is not None and p['abc_universe'] == 'nmid' else catalog
    abc = [row(a, values) for a, values in abc_rows(provider, [{**a, **forecasts.get(a['row_key'], {})}
                                                              if not wb else a for a in abc_input], p)]
    join = 'nmID' if wb else 'row_key'
    classes = {a[join]: a for a in abc}
    replenish, drivers, top = [], [], []
    for a in items:
        f = forecasts.get(a['row_key'])
        rep = {}
        if f is not None:
            classification = classes.get(a[join], {})
            rep = wb_replenishment(f, classification, p) if wb else ozon_replenishment(a, f, classification, end, p)
            if wb:
                inbound = a.get('inbound', [])
                eta = min((d for d, _ in inbound if d is not None), default=None)
                rep.update(next_eta_date=str(eta) if eta is not None else None,
                           next_inbound_qty=sum(q for d, q in inbound if d == eta),
                           inbound_without_eta=sum(q for d, q in inbound if d is None))
            replenish.append(row(a, rep))
            top.append(row(a, {**rep, **({'scenario_days_oos': a['scenario_days_oos']} if 'scenario_days_oos' in a else {}), 'revenue_30d': a.get('revenue_30d'), 'price_now': a.get('price_now'),
                               'competitor_price_now': a.get('competitor_price_now'),
                               'price_gap_pct': rep.get('price_gap_pct', rate(a.get('price_now'), a.get('competitor_price_now')))}))
        if wb or any(a.get(key) for key in ('sales_30d', 'sales_prev_30d', 'revenue_30d', 'revenue_prev_30d')):
            drivers.append(row(a, driver(provider, a, rep, p)))
    drivers.sort(key=lambda r: (r['delta'] is None, r['delta'] or 0))
    top.sort(key=lambda r: -(r.get('revenue_30d_est' if wb else 'revenue_30d') or 0))
    if wb:
        replenish.sort(key=lambda r: (WB_RISKS.index(r['risk_flag']) if r['risk_flag'] else len(WB_RISKS), -(r['revenue_30d_est'] or 0)))
    else:
        replenish.sort(key=lambda r: (r['priority_rank'] is None, r['priority_rank'] or 0,
                                      r['days_to_oos'] if r['days_to_oos'] is not None else float('inf'),
                                      -r['confidence_score']))
    summary = dashboard(provider, items, catalog, drivers, replenish, top, prior or {}, p)
    forecast_rows = [row(a, forecasts[a['row_key']]) for a in catalog]
    if wb:
        forecast_rows.sort(key=lambda r: -(r['revenue_30d_est'] or 0))
    result = {'dashboard': (summary['sections']['top'], summary), 'drivers': (drivers, {'driver_summary': summary['driver_summary']}),
              'replenishment': (replenish, {}), 'forecast': (forecast_rows, {}), 'abcxyz': (abc, {})}
    if not wb:
        scenario = scenarios(top, drivers, p)
        result['scenarios'] = ([row for rows in scenario['sections'].values() for row in rows], scenario)
    return result
