"""Pure, replayable calculations. No posting, purchasing or remote price writes."""
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from ..calculation_schemas import EconomicsInput, ProcurementInput, LaunchInput

ALGORITHM = 'team-calculations-v1'
ZERO = Decimal(0)


def amount(value, places=2):
    return format(Decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP), f'.{places}f')


def cost(lines):
    entries = [{**line.model_dump(mode='json'), 'amount': amount(line.quantity * line.unit_price, 6)} for line in lines]
    total = sum((line.quantity * line.unit_price for line in lines), ZERO)
    if total <= 0 or total > Decimal('999999999999'):
        raise ValueError('Стоимость должна быть положительной и находиться в пределах расчёта')
    return {'lines': entries, 'unit_cost': amount(total, 6), 'display_cost': amount(total), 'currency': 'RUB', 'algorithm': ALGORITHM}


def economics(body: EconomicsInput, unit_cost):
    if unit_cost is None:
        return {'state': 'blocked', 'reasons': ['Нет стоимости на выбранную дату'], 'profit': None}
    c = Decimal(unit_cost)
    fees = body.price * body.fees_pct / 100
    ads = body.price * body.ads_pct / 100
    fixed = c + body.logistics + body.fulfillment + body.other_per_unit
    profit = body.price - fixed - fees - ads
    denominator = 1 - (body.fees_pct + body.ads_pct + body.target_margin_pct) / 100
    minimum = (fixed / denominator).quantize(Decimal('.01'), rounding=ROUND_CEILING) if denominator > 0 else None
    be_denominator = 1 - (body.fees_pct + body.ads_pct) / 100
    break_even = (fixed / be_denominator).quantize(Decimal('.01'), rounding=ROUND_CEILING) if be_denominator > 0 else None
    return {'state': 'ready', 'basis': 'scenario_before_unconfigured_taxes', 'currency': 'RUB',
            'breakdown': [{'label': label, 'amount': amount(value)} for label, value in
                          [('Цена продавца', body.price), ('Себестоимость', c), ('Удержания', fees), ('Реклама', ads),
                           ('Логистика площадки', body.logistics), ('Фулфилмент', body.fulfillment), ('Прочие прямые', body.other_per_unit)]],
            'profit': amount(profit), 'margin_pct': amount(profit / body.price * 100),
            'minimum_price': amount(minimum) if minimum is not None else None,
            'break_even_price': amount(break_even) if break_even is not None else None,
            'target_reachable': minimum is not None, 'period_contribution': amount(profit * body.units),
            'period_after_overhead': amount(profit * body.units - body.overhead), 'units': body.units,
            'maximum_discount_pct': amount(max(ZERO, (body.price - break_even) / body.price * 100)) if break_even is not None else None}


def procurement(body: ProcurementInput, unit_cost):
    daily, stock = body.daily_demand, body.available - body.reserved
    horizon = body.lead_days + body.safety_days
    end = body.as_of + timedelta(days=horizon)
    eligible = sum(row.quantity for row in body.inbound if row.day <= end)
    need = max(ZERO, daily * horizon - stock - eligible)
    quantity = int((max(need, Decimal(body.moq)) / body.pack_units).to_integral_value(rounding=ROUND_CEILING)) * body.pack_units if need else 0
    # Track arrival-day inventory before accepting an ETA; an arrival cannot
    # retroactively cover demand that already occurred.
    balance, before, gaps = Decimal(stock), body.as_of, []
    for row in sorted((r for r in body.inbound if r.day <= end), key=lambda r: r.day):
        balance -= daily * (row.day - before).days
        if balance < 0:
            gaps.append({'day': row.day.isoformat(), 'missing_units': amount(-balance, 3)})
            balance = ZERO
        balance += row.quantity
        before = row.day
    balance -= daily * (end - before).days
    if balance < 0:
        gaps.append({'day': end.isoformat(), 'missing_units': amount(-balance, 3)})
    shelf_capacity = max(ZERO, daily * body.shelf_life_days / 2 - stock - eligible)
    budget = Decimal(unit_cost) * quantity if unit_cost is not None else None
    blockers = []
    if quantity > 10000000: blockers.append('Количество превышает предел')
    if quantity > shelf_capacity: blockers.append('MOQ или кратность превышает спрос до истечения срока годности')
    if quantity and unit_cost is None: blockers.append('Неизвестна стоимость закупки')
    if budget is not None and budget > body.budget: blockers.append('Недостаточно бюджета')
    return {'state': 'blocked' if blockers else 'ready', 'reasons': blockers, 'quantity': quantity,
            'budget_required': amount(budget) if budget is not None else None, 'eligible_inbound': eligible,
            'demand': amount(daily * horizon, 3), 'days_of_stock': amount(Decimal(stock) / daily, 2) if daily else None,
            'days_without_stock_risk': gaps, 'horizon_days': horizon, 'shelf_capacity': amount(shelf_capacity, 3),
            'stock_basis': body.stock_basis, 'basis': 'manual_scenario_not_order', 'currency': 'RUB'}


def launch(body: LaunchInput, unit_cost):
    groups = {}
    seen = set()
    for row in body.scores:
        key = (row.criterion.casefold(), row.evaluator.casefold(), row.category)
        if key in seen: raise ValueError('Повтор оценки одного дегустатора по критерию')
        seen.add(key)
        groups.setdefault(row.category, []).append(row.score / row.scale * 100)
    tasting = {key: {'score_pct': amount(sum(values) / len(values)), 'count': len(values)} for key, values in groups.items()}
    if unit_cost is None: return {'state': 'blocked', 'reasons': ['Нет стоимости товара на дату'], 'tasting': tasting}
    investment = Decimal(unit_cost) * body.batch_units + body.setup_cost + body.freight + body.working_capital
    monthly = body.contribution_per_unit * body.monthly_units
    reasons = ['Партия меньше MOQ'] if body.batch_units < body.moq else []
    return {'state': 'blocked' if reasons else 'ready', 'reasons': reasons, 'investment': amount(investment),
            'purchase': amount(Decimal(unit_cost) * body.batch_units), 'monthly_contribution': amount(monthly),
            'payback_months': amount(investment / monthly) if monthly > 0 else None,
            'sell_through_months': amount(Decimal(body.batch_units) / body.monthly_units) if body.monthly_units else None,
            'tasting': tasting, 'currency': 'RUB', 'basis': 'scenario_not_guaranteed_return'}


def budget(body):
    running = body.opening_cash
    incoming = outgoing = ZERO
    daily, groups = [], {}
    for row in sorted(body.lines, key=lambda line: (line.day, line.direction != 'in', line.external_ref)):
        signed = row.amount if row.direction == 'in' else -row.amount
        running += signed
        if row.direction == 'in': incoming += row.amount
        else: outgoing += row.amount
        groups[row.category] = groups.get(row.category, ZERO) + signed
        daily.append({'day': row.day.isoformat(), 'external_ref': row.external_ref, 'source_ref': row.source_ref,
                      'direction': row.direction, 'category': row.category, 'amount': amount(row.amount), 'balance': amount(running)})
    minimum = min([body.opening_cash] + [Decimal(row['balance']) for row in daily])
    return {'currency': 'RUB', 'basis': 'cashflow_scenario_not_profit_or_posting', 'state': 'gap' if minimum < 0 else 'ready',
            'opening_cash': amount(body.opening_cash), 'inflow': amount(incoming), 'outflow': amount(outgoing),
            'closing_cash': amount(running), 'minimum_cash': amount(minimum), 'funding_gap': amount(max(ZERO, -minimum)),
            'groups': [{'category': key, 'net_cashflow': amount(value)} for key, value in groups.items()], 'daily': daily}


def demand_forecast(body):
    from . import seasonal_forecast as seasonal
    from .operations import forecast as weighted
    rows = sorted(body.observations, key=lambda r: r.day)
    if body.mode == 'seasonal':
        report = seasonal.forecast([seasonal.Observation(r.day, r.units, r.stock) for r in rows], body.as_of)
        daily = report.get('daily_forecast', [])[:30]
        mean = sum((Decimal(r['units']) for r in daily), ZERO)/len(daily) if daily else ZERO
        reliable = report.get('reliable', False)
        algorithm = seasonal.ALGORITHM
    else:
        report = weighted(rows)
        mean = Decimal(report['daily'])
        reliable = report['reliable']
        daily = [{'day': (body.as_of+timedelta(days=i)).isoformat(), 'units': amount(mean, 6)} for i in range(30)]
        algorithm = 'weighted56-v1'
    if (body.as_of-rows[-1].day).days > 7: reliable = False
    active = [r for r in rows if r.stock > 0 and (body.as_of-r.day).days <= 56]
    reliable = reliable and len(active) >= 14
    errors = []
    for target in rows[-14:]:
        history = [r for r in rows if r.day < target.day]
        if target.stock <= 0 or len([r for r in history[-56:] if r.stock > 0]) < 14: continue
        if body.mode == 'seasonal':
            prior = seasonal.forecast([seasonal.Observation(r.day, r.units, r.stock) for r in history], target.day)
            prediction = Decimal(prior['daily_forecast'][0]['units']) if prior.get('daily_forecast') else None
        else: prediction = Decimal(weighted(history)['daily'])
        if prediction is not None: errors.append(abs(prediction-target.units))
    variation = None
    if active and sum(r.units for r in active):
        average = Decimal(sum(r.units for r in active))/len(active)
        variation = (sum((Decimal(r.units)-average)**2 for r in active)/len(active)).sqrt()/average
    xyz = ('X' if variation <= Decimal('.25') else 'Y' if variation <= Decimal('.5') else 'Z') if variation is not None else None
    return {'state': 'ready' if reliable else 'insufficient', 'reliable': reliable, 'algorithm': algorithm,
            'daily': amount(mean, 6) if reliable else None, 'forecast_30d': amount(mean*30, 3) if reliable else None,
            'daily_forecast': daily if reliable else [], 'observed_days': len(active), 'recorded_oos_days': sum(r.stock==0 for r in rows),
            'xyz': xyz, 'xyz_basis': 'active_recorded_days_56_cv_25_50', 'variation': amount(variation*100) if variation is not None else None,
            'backtest': {'samples': len(errors), 'mae': amount(sum(errors)/len(errors), 3) if errors else None},
            'source_basis': 'explicit_registered_history_not_verified_external_account', 'missing_days_are_zero': False}
