"""Supply drill-down over the replenishment, stock and delivery projections."""

from decimal import InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select

from ...domains.workspace_v2 import recommendations
from ...models import SKU
from ...report_schemas import ReportPeriod
from .. import attention_rules as rules, calc_settings, insight_analyses, onec_stock, platform_core as core, shipments_v2, stock_v2, wb_stock_v2
from .common import PROVIDERS, bad, decimal, gap, keys, link, term
from .drill import choose, dated_key, entry, financial, freshness, hidden, identity, mark, note, path_response, strongest

LABELS = {
    'quantity': ('К заказу', 'шт'), 'days_stock': ('Покрытие запасом', 'дн.'),
    'early_gap': ('Дефицит до поставки', 'шт'), 'stock': ('Остаток', 'шт'),
    'ship': ('К поставке', 'шт'), 'known_value': ('Стоимость известных остатков', '₽'),
    'frozen_value': ('Стоимость залежавшихся запасов', '₽'),
    'revenue': ('Прогноз выручки на месяц', '₽'), 'ending': ('Заканчивающиеся товары', 'шт'),
}
ROUTE = '/supply'


def stock_warning(settings, stock, cover=None, lead=None, *, stale=None):
    if stale:
        return stale
    if stock is not None and decimal(stock) <= 0:
        return rules.evaluate(settings, 'stock', stock)
    if stock is not None and cover is not None and lead is not None:
        # A positive stock can have a displayed coverage of 0.0 days.
        config = settings.rules['stock']
        if config.enabled and config.serious is not None and decimal(cover) < decimal(lead) + config.serious:
            return rules.AttentionSignal(level='serious', rule='stock', actual=cover,
                threshold=decimal(lead) + config.serious, text='Покрытие меньше срока поставки')
    return None


def source_warning(settings, data, kind='stock'):
    return strongest(freshness(settings, kind, item.get('updated_at'), failed=item.get('error', False))
                     for item in data.get('sources', []))


def stock_quality_warning(rows):
    stale = unknown = affected = 0
    for row in rows:
        row_stale = bool(row.get('stale'))
        row_unknown = row.get('unit_factor_confirmed') is False
        stale += row_stale
        unknown += row_unknown
        affected += row_stale or row_unknown
    if not affected:
        return None
    reasons = []
    if stale:
        reasons.append(f'Устаревшие строки остатков: {stale}')
    if unknown:
        reasons.append(f'Строки без подтверждённого коэффициента единиц: {unknown}')
    return rules.AttentionSignal(level='serious', rule='stale' if stale else 'stock',
                                 actual=affected, threshold=0, text='. '.join(reasons))


def stock_total_warning(settings, data, source):
    quality = stock_quality_warning(data['products'])
    warning = strongest((source, quality))
    if source and quality:
        warning = warning.model_copy(update={'text': f'{source.text}. {quality.text}'})
    return stock_warning(settings, data['units'], stale=warning)


def annotate(db, user, data, view):
    settings = rules.read(db, user)
    warehouse = data.get('warehouse_freshness') or data.get('freshness') or {}
    old = freshness(settings, 'fulfillment', warehouse.get('as_of'))
    source = source_warning(settings, data)
    updated = freshness(settings, 'stock', data.get('updated_at'))
    combined = strongest((old, source, updated))
    for row in data.get('items', data.get('products', [])):
        stock = row.get('stock', row.get('available', row.get('total')))
        if row.get('quantity_complete') is False or row.get('unit_factor_confirmed') is False:
            stock = None
        quality = stock_quality_warning([row]) if view == 'stock' else None
        stale = strongest((old, updated, source if row.get('stale') or view == 'replenishment' else None, quality))
        mark(row, stock_warning(settings, stock, row.get('days_stock', row.get('days')), row.get('lead_days'), stale=stale))
    if view == 'stock':
        combined = stock_total_warning(settings, data, combined)
    return mark(data, combined)


def replenish_formula(records, value, depth):
    if len(records) != 1:
        return [term('Сумма рекомендаций по товарам', value)]
    row = records[0].basis
    pipe = row.get('pipeline') or {}
    calculation = pipe.get('calculation')
    if value is None:
        # Nothing to order was calculated (no sales history, stale stock): the gaps say why, a formula of zeros would not.
        return []
    if not calculation:
        return [term('Рекомендация по закупке', value)]
    daily = decimal(calculation['daily'])
    horizon = calculation['horizon']
    demand = daily * horizon
    channel_need = decimal(calculation['channel_need'])
    net = decimal(pipe['net_need'])
    result = [
        term('Скорость продаж, шт. в день', daily, unit='шт/дн.'),
        term('Срок поставки + страховой запас, дней', horizon, '×', 'дн.'),
        term('Остатки и поставки площадок с учётом распределения спроса по кабинетам', demand-channel_need, '−', 'шт'),
        term('Свободный остаток склада', pipe['available_for_horizon'], '−', 'шт'),
        term('Заказы в пути в пределах горизонта', pipe['incoming'], '−', 'шт'),
    ]
    raw = channel_need - pipe['available_for_horizon'] - pipe['incoming']
    if raw < 0:
        result.append(term('Отрицательный дефицит принят за ноль', -raw, unit='шт'))
    if value is not None:
        result.append(term(f'Округление до кратности {row["pack_size"]} и МОК {row["moq"]}', value-net, unit='шт'))
    return result


def explain(db, user, body, settings):
    keys(body, {'view', 'sku', 'provider', 'days', 'threshold', 'warehouse', 'offer', 'row_provider', 'offers', 'snapshot_on', 'displayed'})
    view = choose(body, 'view', {'replenishment', 'stock', 'warehouse', 'wb', 'ozon', 'turnover', 'forecast'}, 'replenishment')
    provider = choose(body, 'provider', PROVIDERS, 'all')
    core.authorize(user, 'procurement.read' if view in ('replenishment', 'forecast') else 'catalog.read')
    if view == 'forecast':
        core.authorize(user, 'catalog.read')
        core.authorize(user, 'sales.read')
    allowed = {
        'replenishment': {'quantity', 'days_stock', 'early_gap', 'stock'}, 'stock': {'stock'},
        'warehouse': {'stock'}, 'wb': {'ship', 'stock'}, 'ozon': {'ship', 'stock'},
        'turnover': {'known_value', 'frozen_value'}, 'forecast': {'revenue', 'ending'},
    }
    metric = body.metric
    if metric not in allowed[view]:
        bad()
    label, unit = LABELS[metric]
    if unit == '₽' and not financial(user):
        return hidden(body, label, unit)
    sku = identity(body, 'sku')
    warehouse = identity(body, 'warehouse')
    offer = identity(body, 'offer')
    row_provider = choose(body, 'row_provider', set(PROVIDERS) | {'own'}, 'all')
    snapshot_on = identity(body, 'snapshot_on')
    displayed = identity(body, 'displayed')
    try:
        displayed = decimal(displayed)
    except InvalidOperation:
        bad()
    if displayed is not None and not displayed.is_finite():
        bad()
    offers = body.filters.get('offers')
    if offers is not None and (not isinstance(offers, list) or len(offers) > 500 or
                               any(not isinstance(code, str) or not code or len(code) > 256 for code in offers)):
        bad()
    stock_total = (view == 'stock' and row_provider == 'all' and offers is None
                   and not any((sku, warehouse, offer, snapshot_on)))
    if displayed is not None and not (sku or stock_total):
        bad()
    if sku and not db.scalar(select(SKU.id).where(SKU.tenant_id == user['tenant_id'], SKU.id == sku)):
        raise HTTPException(404, 'Товар не найден')
    tenant = user['tenant_id']
    products = {row.id: row for row in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    receipts = []
    source_at = None
    source_label = 'Снимки остатков площадок'
    source_signal = None
    href = link(ROUTE, tab={'wb': 'marketplace', 'ozon': 'marketplace'}.get(view, view))
    options = {}
    if view == 'replenishment':
        data = recommendations(user, db)
        state = onec_stock.warehouse_freshness(db, tenant)
        source_at = state.get('as_of')
        source_signal = freshness(settings, 'fulfillment', source_at)
        source_label = 'Остатки склада, продажи, планы поставок и входящие заказы'
        for row in data['items']:
            if sku and row['id'] != sku:
                continue
            product = products.get(row['id'])
            if not product:
                continue
            pipe = row.get('pipeline') or {}
            day = state.get('as_of') or data['as_of']
            if snapshot_on and str(day)[:10] != snapshot_on:
                continue
            value = row.get(metric, pipe.get(metric))
            coordinates = [(None, 'Склад фулфилмента'), (row['supplier_id'], row['supplier_name'] or 'Без поставщика'),
                           (product.category, product.category or 'Без категории'), (product.id, row['name']), dated_key(day)]
            warning = stock_warning(settings, row.get('stock'), row.get('days_stock'), row.get('lead_days'), stale=source_signal)
            receipts.append(entry(coordinates, product.id, row['name'], value, 'Строка плана закупки',
                                  day=day, href=link(ROUTE, tab='replenishment', selected=product.id), attention=warning, basis=row))
        def leaf(group, value):
            result = [record.row for record in group]
            for record in group:
                pipeline = record.basis.get('pipeline') or {}
                for order in pipeline.get('orders', []):
                    result.append(entry([], order['id'], 'Входящий заказ', order['outstanding'],
                        'Заказы поставщикам', day=order['expected_on'], href=order['href']).row)
                for channel in pipeline.get('channels', []):
                    result.append(entry([], channel['key'], channel['account'] or channel['provider'], channel['stock'],
                        'Остатки в кабинете', day=record.row.day, href='/supply?tab=marketplace').row)
                if pipeline.get('warehouse_as_of'):
                    result.append(entry([], 'warehouse:' + pipeline['warehouse_as_of'], 'Свободный остаток склада',
                        pipeline['available_for_horizon'], 'Снимок фулфилмента',
                        day=pipeline['warehouse_as_of'], href='/supply?tab=warehouse').row)
            return result
        options['leaf'] = leaf
        if metric == 'quantity':
            options['formula'] = replenish_formula
        if metric == 'days_stock':
            def minimum(records):
                return min((r.row.value for r in records if r.row.value is not None), default=None)
            options.update(aggregate=minimum, additive=False)
        if len(receipts) == 1:
            row = receipts[0].basis
            pipe = row.get('pipeline') or {}
            options['gaps'] = [gap(message, href) for message in dict.fromkeys(
                [message for message in [row.get('reason'), row.get('note')] if message]
                + pipe.get('blockers', []) + pipe.get('warnings', []))]
    elif view == 'warehouse':
        data = onec_stock.overview(db, tenant)
        snapshot = data['snapshot']
        source_label = 'Снимок остатков фулфилмента'
        if snapshot:
            source_at = snapshot['as_of']
            source_signal = freshness(settings, 'fulfillment', source_at)
            for row in data['products']:
                product = products.get((row.get('sku') or {}).get('id'))
                if sku and (not product or sku != product.id):
                    continue
                category = product.category if product else None
                for store, quantity in row['warehouses'].items():
                    if warehouse and store != warehouse:
                        continue
                    receipts.append(entry([(store, store), (None, 'Без поставщика'),
                        (category, category or 'Без категории'), (product.id if product else row['code'], row['name_1c'] or row['code']), dated_key(source_at)],
                        f'{snapshot["id"]}:{row["code"]}:{store}', row['name_1c'] or row['code'], quantity,
                        source_label, day=source_at, href=href, attention=stock_warning(settings, quantity, stale=source_signal)))
    elif view in ('stock', 'turnover', 'wb', 'ozon', 'forecast'):
        if view == 'forecast':
            return forecast(db, user, body, settings, provider, label, unit)
        if view == 'turnover':
            threshold = body.filters.get('threshold', 90)
            if type(threshold) is not int or not 1 <= threshold <= 730:
                bad()
            data = insight_analyses.turnover(db, user, body.period, provider, threshold)
            rows = data['items']
            if not sku and not warehouse:
                options['value'] = data[metric]
        elif view in ('wb', 'ozon'):
            days = body.filters.get('days', 28)
            if type(days) is not int or days not in (14, 28, 42):
                bad()
            data = (wb_stock_v2.report if view == 'wb' else shipments_v2.plan)(db, user, days)
            rows = data['items']
            source_label = 'План поставок и остатки площадки'
            if not sku and not warehouse and not offer and view == 'wb':
                options['value'] = data['totals']['ship_units' if metric == 'ship' else 'stock'] if rows else None
        else:
            data = stock_v2.overview(db, user, row_provider if row_provider != 'all' else provider)
            rows = data['products']
            if stock_total:
                options['value'] = data['units']
                options['formula'] = lambda records, value, depth: [term('Сумма известных остатков', value, unit=unit)]
        source_at = data.get('updated_at')
        source_signal = strongest((source_warning(settings, data), freshness(settings, 'stock', source_at)))
        if stock_total:
            source_at = data['as_of']
            total_signal = stock_total_warning(settings, data, source_signal)
        source_dates = {s['provider']: s.get('updated_at') for s in data.get('sources', [])}
        for row in rows:
            product = products.get(row['id'])
            if not product or sku and sku != product.id or offer and offer != row.get('external_sku', row.get('nm_id')):
                continue
            market = row.get('provider', view)
            if row_provider != 'all' and market != row_provider:
                continue
            if snapshot_on and str(row.get('snapshot_on') or '') != snapshot_on:
                continue
            if offers is not None and set(offers) != {item['external_sku'] for item in row.get('offers', [])}:
                continue
            if sku and row_provider != 'all' and not warehouse:
                if view == 'stock':
                    options['value'] = row['available']
                elif view == 'turnover':
                    options['value'] = row['inventory_value'] if metric == 'known_value' or row['frozen'] else 0
            location = PROVIDERS.get(market, 'Склад фулфилмента' if market == 'own' else market)
            parts = row.get('clusters') if view == 'ozon' else row.get('regions') if view == 'stock' else None
            parts = parts or [row]
            quality = stock_quality_warning([row]) if view == 'stock' else None
            stale = strongest((source_signal if row.get('stale') or view in ('wb', 'ozon') else None, quality))
            for part in parts:
                store = part.get('cluster') or (part.get('name') if part is not row else location)
                if warehouse and warehouse != store:
                    continue
                stock = part.get('available', row.get('stock'))
                warning = stale if stock_total else stock_warning(
                    settings, stock if row.get('quantity_complete', row.get('unit_factor_confirmed', True)) else None,
                    stale=stale)
                # A row with an unconfirmed region has no available quantity in the chart.
                if stock_total and row['available'] is None:
                    stock = None
                value = part.get('ship') if metric == 'ship' else stock if metric == 'stock' else (
                    row['inventory_value'] if metric == 'known_value' or row['frozen'] else 0)
                at = row.get('snapshot_on') or data.get('until') or str(source_dates.get(market) or source_at or '')[:10]
                day = dated_key(at) if at else (None, 'Дата снимка неизвестна')
                receipts.append(entry([(f'{market}:{store}', store), (None, 'Без поставщика'),
                    (product.category, product.category or 'Без категории'), (product.id, row['name']), day],
                    f'{product.id}:{market}:{store}:{row.get("external_sku", row.get("nm_id", ""))}', row['name'],
                    value, source_label, day=at or None, href=link(ROUTE, sku=product.id), attention=warning))
    if snapshot_on and not receipts:
        raise HTTPException(404, 'Снимок изменился. Обновите таблицу остатков.')
    levels = ('warehouse', 'supplier', 'category', 'sku', 'day')
    result = path_response(body, label, unit, levels, receipts, href=href,
                           warning=total_signal if stock_total else source_signal,
                           notes=[note(source_label, href, source_at)], **options)
    if displayed is not None and not body.path and displayed != result.value:
        raise HTTPException(409, 'Значение изменилось. Обновите таблицу и откройте объяснение ещё раз.')
    return result


def forecast(db, user, body, settings, provider, label, unit):
    from calendar import monthrange
    from datetime import timedelta
    from .common import response, take_path
    from .contracts import ExplainRows
    data = insight_analyses.forecast(db, user, body.period, provider)
    value = data[body.metric]
    at = body.period.until
    stock = stock_v2.overview(db, user, provider)
    warning = source_warning(settings, stock)
    href = link(ROUTE, tab='forecast')
    if body.metric == 'ending':
        entries = {}
        thresholds = {row['provider']: calc_settings.get(db, user['tenant_id'], 'supply.stockout_days', row['provider'])
                      for row in stock['products']}
        for row in stock['products']:
            if row['quantity_complete'] and row['days'] is not None and decimal(row['days']) <= thresholds[row['provider']]:
                entries.setdefault(row['id'], entry([(row['provider'], PROVIDERS[row['provider']]), (row['id'], row['name'])],
                    row['id'], row['name'], 1, 'Снимок остатков площадки', href=link(ROUTE, sku=row['id'])))
        return path_response(body, label, unit, ('provider', 'sku'), list(entries.values()), value=value,
                             warning=warning, gaps=[gap(data['reason'], href)] if value is None else [], href=href,
                             notes=[note(f'Порог «Закончатся» · {PROVIDERS.get(channel, channel)} · {days} дн.',
                                         '/settings?tab=calculations&parameter=supply.stockout_days')
                                    for channel, days in sorted(thresholds.items())])
    take_path(body.path, [])
    actual = ReportPeriod(since=at.replace(day=1), until=at)
    pace = ReportPeriod(since=at-timedelta(days=27), until=at)
    def revenue(window):
        _, totals = core.aggregate(db, user, window, provider=provider, metrics=['revenue_operational'])
        return decimal(totals['revenue_operational']['value'])
    current, last = revenue(actual), revenue(pace)
    remaining = monthrange(at.year, at.month)[1] - at.day
    projected = last / 28 * remaining if last is not None else None
    facts, _ = core.aggregate(db, user, pace, ['day'], provider=provider, metrics=['revenue_operational'])
    rows = [entry([], row['dimensions']['day'], 'Выручка за день', row['metrics']['revenue_operational']['value'],
                  'Витрина продаж', day=row['dimensions']['day'], href='/sales').row for row in facts]
    return response(body, label, unit, value, formula=[term('Выручка с начала месяца', current),
        term(f'Темп последних 28 дней × {remaining} оставшихся дней', projected)],
        rows=ExplainRows(items=rows[:50], total=len(rows), href='/sales'),
        gaps=[gap(data['reason'], href)] if value is None else [], freshness=[note('Витрина продаж', '/sales')])
