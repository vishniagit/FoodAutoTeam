"""Read attention from the same stored sales signals displayed in Insights."""
from copy import deepcopy

from pydantic import Field

from .. import attention_rules as rules, dd2_attention, platform_core as core
from .common import bad, decimal, gap, link, response, term
from .contracts import LinkNote
from .operational import Filters, parse

VALUE_NAMES = {
    'before': 'Прошлый период', 'now': 'Выбранный период', 'delta': 'Изменение',
    'low_delta': 'Изменение количества низких оценок', 'low_before': 'Прежние низкие оценки',
    'low_now': 'Текущие низкие оценки', 'rating_before': 'Прежний рейтинг', 'rating_now': 'Текущий рейтинг',
    'clicks_before': 'Прежние клики', 'clicks_now': 'Текущие клики',
    'views_before': 'Прежние показы', 'views_now': 'Текущие показы',
    'drr_before': 'Прежний ДРР', 'drr_now': 'Текущий ДРР', 'drr_delta': 'Изменение ДРР',
    'to_cart_before': 'Прежняя конверсия в корзину', 'to_cart_now': 'Текущая конверсия в корзину',
    'to_order_before': 'Прежняя конверсия в заказ', 'to_order_now': 'Текущая конверсия в заказ',
    'relative_pct': 'Отклонение цены', 'our_price': 'Цена товара', 'market_price': 'Цена сравнения',
}


def signal_attention(settings, signal, provider=None, category=None):
    key, data = signal['key'], signal.get('values', {})
    if key == 'ads':
        return rules.metric_attention(settings, 'drr', decimal(data.get('drr_now')),
                                      provider=provider, category=category)
    if key == 'returns':
        return rules.evaluate(settings, 'returns', decimal(data.get('now')), target=decimal(data.get('before')))
    pairs = {'traffic': (('clicks_now', 'clicks_before'),),
             'funnel': (('to_cart_now', 'to_cart_before'), ('to_order_now', 'to_order_before'))}
    return dd2_attention.strongest(rules.metric_attention(settings, 'units', decimal(data.get(current)),
                                                         decimal(data.get(previous)))
                                   for current, previous in pairs.get(key, ()))


def annotate(data, settings, provider='all', category=None):
    result = deepcopy(data)
    named = [(result['totals'], provider, category)]
    named.extend((r, r['id'], category) for r in result['by_provider'])
    named.extend((r, provider, r['id']) for r in result['by_category'])
    named.extend((r, provider, category) for r in [*result['top_growth'], *result['top_decline']])
    if result.get('sku'):
        named.append((result['sku'], provider, category))
    for row, market, group in named:
        for signal in row['signals']:
            if (warning := signal_attention(settings, signal, market, group)):
                signal['attention'] = warning
        metric = row['metrics'].get('revenue' if result['monetary'] else 'units', {})
        attention = [s.get('attention') for s in row['signals']]
        attention.append(rules.metric_attention(settings, 'units', decimal(metric.get('current')), decimal(metric.get('previous'))))
        row['attention'] = dd2_attention.strongest(attention)
    return result


class SignalFilters(Filters):
    view: str
    sku: str | None = Field(None, max_length=100)
    provider: str = 'all'
    category: str | None = Field(None, max_length=200)
    signal: str = Field(max_length=40)


def explain(db, user, body, settings):
    from .. import insights_v3
    options = parse(body, SignalFilters)
    core.authorize(user, 'reports.read')
    if body.path or options.provider not in ('all', 'wb', 'ozon', 'ym'):
        bad()
    result = insights_v3.read(db, user, since=body.period.since, until=body.period.until,
                              compare=body.compare or 'previous_period', provider=options.provider,
                              category=options.category, sku_id=options.sku)
    item = result['sku'] if options.sku else result['totals']
    signal = next((s for s in item['signals'] if s['key'] == options.signal), None)
    if signal is None or body.metric not in VALUE_NAMES:
        bad()
    data = signal.get('values', {})
    value = data.get(body.metric)
    href = link('/insights', sku=options.sku, provider=options.provider,
                period=f'{body.period.since}:{body.period.until}')
    warning = signal_attention(settings, signal, options.provider, options.category)

    def unit_of(key):
        if key == 'drr_delta':
            return 'п.п.'
        if key.startswith(('drr_', 'to_cart_', 'to_order_')) or options.signal == 'returns' or key == 'relative_pct':
            return '%'
        return '₽' if options.signal in ('ads', 'market_price') else ''

    unit = unit_of(body.metric)
    return response(body, signal['label'], unit, value,
        formula=[term(VALUE_NAMES[body.metric], value, unit=unit)],
        facts=[term(VALUE_NAMES[key], val, unit=unit_of(key))
               for key, val in data.items() if key in VALUE_NAMES and key != body.metric],
        freshness=[LinkNote(text='Сохранённый снимок аналитики', href=href, updated_at=result.get('computed_at'))],
        gaps=[gap(signal.get('reason') or 'В источнике пока нет значения', href)] if value is None else [],
        attention=[warning] if warning else [])
