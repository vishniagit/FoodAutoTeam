"""Break an estimated loss down into offers and stored stock observations."""
from decimal import Decimal

from .. import calc_settings, lost_revenue, platform_core as core, platform_products
from ...security import permissions
from .common import bad, gap, keys, link, percent, response, take_path, term

LABEL = 'Упущенная выручка'


def explain(db, user, body, settings):
    keys(body, ('sku', 'provider', 'surface'))
    sku, provider, surface = (body.filters.get(key) for key in ('sku', 'provider', 'surface'))
    if (body.metric != 'amount' or provider not in (None, 'all', 'wb', 'ozon', 'ym') or
            surface not in (None, 'supply') or sku is not None and not isinstance(sku, str)):
        bad()
    core.authorize(user, 'procurement.read' if surface == 'supply' else 'catalog.read')
    path = take_path(body.path, ('offer', 'day'))
    if sku:
        platform_products.get(db, user, sku)
        ids = [sku]
    elif surface == 'supply':
        from ...domains.workspace_v2 import recommendations
        ids = [row['id'] for row in recommendations(user, db)['items']]
    else:
        ids = [row.id for row in platform_products.catalog(db, user)]
    if 'finance.read' not in permissions(user):
        return response(body, LABEL, '₽', None, hidden=True, gaps=[gap(core.REDACTED)])
    estimates = lost_revenue.estimates(db, user, ids, body.period, provider or 'all')
    if path:
        estimates = [row for row in estimates if row.offer.id == path[0]]
        if not estimates:
            bad()
    summary = lost_revenue.summarize(user, estimates, settings)
    value = summary['amount']['value']
    window_days = (body.period.until - body.period.since).days + 1
    configured_days = calc_settings.get(db, user['tenant_id'], 'products.lost_days', provider)
    settings_facts = [term('Окно расчёта', window_days, unit='дн.')]
    if window_days != configured_days:
        settings_facts.append(term('Окно по умолчанию', configured_days, unit='дн.'))
    gaps = [gap(summary['amount']['reason'])] if summary['amount']['reason'] else []
    if summary['excluded_offers']:
        gaps.append(gap(f"Оценка недоступна для {summary['excluded_offers']} офферов"))
    if not path:
        total = Decimal(value) if value is not None else None
        items = [dict(key=row.offer.id, label=f'{row.provider.upper()} · {row.offer.article or row.offer.external_sku}',
                      value=row.amount, share=percent(row.amount, total)) for row in estimates]
        items.sort(key=lambda item: (item['value'] is None, -(item['value'] or 0), item['label']))
        return response(body, LABEL, '₽', value, gaps=gaps, facts=settings_facts,
                        formula=[term('Сумма оценок по офферам', value)] if value is not None else [],
                        breakdown=dict(dimension='offer', label='Офферы', items=items, reconciled=True),
                        attention=[summary['attention']] if summary['attention'] else [])

    estimate = estimates[0]
    href = link(f'/products/{estimate.offer.sku_id}', tab='pulse')
    days = list(estimate.contributions()) if estimate.amount is not None else [(row, None) for row in estimate.stockouts]
    if len(path) == 2:
        days = [(row, amount) for row, amount in days if str(row.day) == path[1]]
        if not days:
            bad()
    source = 'marketplace_stock_days'
    rows = [dict(key=row.id, label=f'{estimate.provider.upper()} · {row.offer_key} · остаток {row.stock_end} шт.',
                 day=row.day, value=amount, source=source, href=href) for row, amount in days]
    if len(path) == 2:
        return response(body, LABEL, '₽', days[0][1], rows=dict(items=rows, total=1, href=href), gaps=gaps)
    minimum = calc_settings.get(db, user['tenant_id'], 'products.lost_min_stock_days', estimate.provider)
    facts, formula = [*settings_facts, term('Минимум дней с остатком', minimum, unit='дн.')], []
    if estimate.amount is not None:
        numerator = estimate.units_sold
        formula = [term('Продажи в дни с остатком', estimate.sales),
                   term('Дни с остатком', estimate.in_stock, '÷', 'дн.'),
                   term('Дни без остатка', len(estimate.stockouts), '×', 'дн.')]
        if numerator is not None:
            facts += [term('Средние продажи в день', Decimal(numerator)/estimate.in_stock, unit='шт/день'),
                     term('Дни без остатка', len(estimate.stockouts), unit='дн.'),
                     term('Упущено', estimate.units, unit='шт.')]
            if numerator:
                facts.append(term('Средняя цена за проданную единицу', estimate.sales/numerator))
    return response(body, LABEL, '₽', value, gaps=gaps, formula=formula, facts=facts,
                    attention=[summary['attention']] if summary['attention'] else [],
                    rows=dict(items=rows[:50], total=len(rows), href=href),
                    breakdown=dict(dimension='day', label='Дни без остатка', reconciled=True,
                                   items=[dict(key=str(row.day), label=row.day.strftime('%d.%m.%Y'), value=amount,
                                               share=percent(amount, estimate.amount)) for row, amount in days]))
