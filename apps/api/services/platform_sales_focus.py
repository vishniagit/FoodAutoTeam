"""The legacy weekly digest, projected without copying its source calculations."""
from decimal import Decimal
from datetime import date
from ..security import permissions
from .platform_core import authorize
from ..domains import workspace_v2 as old, workspace_finance as finance

EMPTY = 'нет данных: исходный отчёт не загружен или неполон'


def overview(db, user):
    authorize(user, 'sales.read')
    rights, cards = permissions(user), []

    def read(permission, method, **kwargs):
        return method(user=user, db=db, **kwargs) if permission in rights else None

    def add(key, title, href, report, fields, products=(), ready=True):
        if report is None: return
        metrics = [dict(label=label, value=str(value) if value is not None and ready else None, unit=unit,
                        reason=None if value is not None and ready else EMPTY) for label, value, unit in fields]
        period = ' — '.join(date.fromisoformat(str(report[k])[:10]).strftime('%d.%m.%Y') for k in ['since', 'until'] if report.get(k)) or 'Период загруженного снимка'
        cards.append(dict(key=key, title=title, href=href, period=period, metrics=metrics,
            products=[dict(id=r.get('id'), name=r.get('name') or r.get('code') or 'Товар') for r in products][:3]))

    month = read('marketplace_reports.read', old.sales_month)
    if month:
        total = month['total']
        add('month', 'Прогноз месяца', '/sales?tab=overview', month,
            [('Прогноз', total.get('forecast'), '₽'), ('С начала месяца', total.get('so_far'), '₽'),
             ('К прошлому месяцу', total.get('vs_previous_month'), '%')], month['down'], month.get('complete', False))
    abc = read('marketplace_reports.read', old.sales_abc, days=90)
    if abc:
        short = [r for r in abc['items'] if r['grade'] == 'A' and r['stock']]
        add('leaders', 'Лидеры с малым запасом', '/sales?tab=abc', abc,
            [('Товаров с малым запасом', len(short), '')], short, bool(abc['items']))
    effects = read('sales.read', old.sales_price_effect, sku=None)
    if effects:
        worse = [r for r in effects['items'] if r['verdict'] == 'worse' and r['price_change'] > 0 and
            (r.get('buyer_change') is None or abs(r['buyer_change']) >= 2)]
        add('price', 'Подорожания хуже площадки', '/sales?tab=prices', effects,
            [('Подорожаний с отставанием выручки', len(worse), '')], worse, bool(effects['items']))
    funnel = read('sales.read', old.sales_funnel, provider='wb')
    if funnel:
        lost = [r for r in funnel['items'] if r['flags']]
        add('funnel', 'Карточки WB теряют покупателей', '/sales?tab=funnel', funnel,
            [('Карточек с сигналами', len(lost), '')], lost, bool(funnel['items']))
    wb = read('catalog.read', old.supply_wb, days=28)
    if wb:
        stuck = [r for r in wb['items'] if r['status'] == 'stuck']
        add('wb', 'Запас на складах WB не продаётся', '/supply', wb,
            [('Непродающийся запас', wb['totals'].get('stuck_units'), 'шт.')], stuck, wb.get('loaded', False))
    stuck = read('catalog.read', old.supply_stuck)
    if stuck:
        add('stuck', 'Проблемный запас Ozon', '/supply', stuck,
            [('Проблемный запас', stuck.get('units'), 'шт.')], stuck['items'], stuck.get('loaded', False))
    turnover = read('catalog.read', old.supply_turnover)
    if turnover:
        bands = [r for r in turnover['bands'] if r['band'] in ['slow', 'stuck']]
        value = sum((Decimal(r['value']) for r in bands), Decimal(0)) if turnover['value'] is not None else None
        add('turnover', 'Деньги в медленном запасе', '/supply', turnover,
            [('Стоимость медленного запаса', value, '₽')], [r for r in turnover['items'] if r['band'] in ['slow', 'stuck']])
    fees = read('finance.read', finance.finance_ozon_fees)
    if fees:
        total = fees['total']
        add('ozon-fees', 'Удержания Ozon', '/finance', fees,
            [('Комиссия', total.get('commission_pct'), '%'), ('Логистика', total.get('logistics_pct'), '%'),
             ('Доля выплаты', total.get('payout_pct'), '%')], fees['items'], fees.get('connected', False))
    trends = read('sales.read', old.sales_trends, since=None, until=None, provider='all')
    if trends:
        add('trends', 'Динамика продаж', '/sales?tab=trends', trends,
            [(r['name'], r['count'], '') for r in trends['statuses']],
            [r for r in trends['items'] if r['status'] in ['stopped', 'down']], bool(trends['items']))
    channels = read('sales.read', old.sales_channels)
    if channels:
        lag = [r for r in channels['items'] if r['status'] in ['no_card', 'no_stock', 'weaker']]
        add('channels', 'WB и Ozon', '/sales?tab=marketplaces', channels,
            [('Товаров с отставанием', len(lag), ''), ('Разрыв выручки', channels.get('gap_revenue'), '₽')], lag, channels.get('connected', False))
    return {'items': cards}
