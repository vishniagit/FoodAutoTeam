"""Sales UI projections. Only local read services; no marketplace I/O."""
from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import select, tuple_
from ..marketplace_work_models import MarketplaceFact as Fact
from ..security import permissions
from ..report_schemas import ReportPeriod
from . import platform_core as core, platform_sales as base, platform_products as products, reports_v3

METRICS = ['revenue', 'units', 'orders', 'returns', 'buyout_rate', 'average_price', 'drr']
SMALL = Decimal('1000')


def overview(db, user, window, provider='all', compare='previous_period'):
    data = base.overview(db, user, window, provider, compare, metrics=METRICS)
    for point in data['daily']:
        point['metrics'] = {k: v for k, v in point['metrics'].items() if k in {'revenue', 'units', 'orders', 'returns'}}
    revenue = data['current']['revenue']['value']
    total = Decimal(revenue) if revenue is not None else None
    for channel in data['providers']:
        value = channel['current']['revenue']['value']
        channel['share'] = core.measure((Decimal(value)*100/total).quantize(Decimal('.01'))
            if value is not None and total is not None and total >= SMALL else None,
            reason='нет данных: доля скрыта при неполной выручке или базе меньше 1 000 ₽')
    previous = (data['previous'] or {}).get('revenue', {}).get('value')
    data['small_base'] = previous is not None and abs(Decimal(previous)) < SMALL
    for key, cell in data['delta_pct'].items():
        old = (data['previous'] or {}).get(key, {}).get('value')
        threshold = SMALL if key in {'revenue', 'average_price'} else Decimal(100)
        if old is None or abs(Decimal(old)) < threshold:
            data['delta_pct'][key] = core.measure(reason='нет данных: малая или отсутствующая база сравнения; доступно абсолютное изменение')
    return data


def trends(db, user, window, provider='all', compare='previous_period'):
    old_window = reports_v3.previous_period(window, compare)
    rows = products.movers(db,user,window,provider,revenue_metric='revenue',compare=compare) if old_window else []
    growing = sorted((r for r in rows if r['delta']['value'] is not None and Decimal(r['delta']['value'])>0),key=lambda r:-Decimal(r['delta']['value']))[:10]
    falling = sorted((r for r in rows if r['delta']['value'] is not None and Decimal(r['delta']['value'])<0),key=lambda r:Decimal(r['delta']['value']))[:10]
    def breakdown(dimensions):
        rows=core.aggregate(db,user,window,dimensions,provider,metrics=['revenue','units'])[0]
        if old_window:
            before=core.aggregate(db,user,old_window,dimensions,provider,metrics=['revenue','units'])[0]
            import json
            def key(row,old=False):
                values=dict(row['dimensions'])
                if old:
                    for k in ('week','month'):
                        if values.get(k):
                            day=date.fromisoformat(values[k])
                            if compare=='previous_year' or reports_v3.whole_months(window):
                                months=(window.since.year-old_window.since.year)*12+window.since.month-old_window.since.month
                                day=reports_v3.shift_month(day,months)
                            else: day+=window.since-old_window.since
                            if k=='week':day-=timedelta(days=day.weekday())
                            values[k]=str(day.replace(day=1) if k=='month' else day)
                return json.dumps(values,sort_keys=True)
            previous={key(r,True):r['metrics'] for r in before}
            for row in rows:row['previous_metrics']=previous.get(key(row),{m:core.measure() for m in ('revenue','units')})
        return rows
    return dict(period=window, previous_period=old_window, growing=growing, falling=falling,
        reason=None if growing or falling else 'нет данных: сравнение выключено, нет изменений или период неполон',
        weekly=breakdown(['week', 'provider']), monthly=breakdown(['month', 'provider']),
        categories=breakdown(['category', 'provider']),
        seasonality_reason='Сезонность оценивается по месячной динамике выбранного периода; для годового цикла нужен полный год наблюдений.')


def abc(db, user, window, provider='all'):
    from .insight_analyses import add_xyz
    data = base.abc(db, user, window, provider)
    profits, profit_totals = core.aggregate(db, user, window, ['sku'], provider, metrics=['profit_known'])
    mapping = {r['dimensions']['sku']: r['metrics']['profit_known'] for r in profits}
    for row in data['items']:
        row['profit'] = mapping.get(row['id'], core.measure(0) if profit_totals['profit_known']['complete'] else core.measure(reason='нет данных: прибыль SKU не загружена'))
        row['profit_abc'] = None
    # Negative profit is not a positive contribution; incomplete ranks must not
    # silently redistribute shares among only the known subset.
    usable = bool(data['items']) and all(r['profit']['value'] is not None for r in data['items'])
    if usable:
        ranked = [{**r, 'revenue': r['profit']} for r in data['items']]
        products.classify(ranked)
        classes = {r['id']: r['abc'] for r in ranked}
        for row in data['items']: row['profit_abc'] = classes[row['id']]
    matrix = []
    for p in [provider] if provider != 'all' else ['wb', 'ozon', 'ym']:
        rows = products.rankings(db, user, window, p)
        for cls in ('A', 'B', 'C'):
            matrix.append(dict(provider=p, abc=cls, count=core.measure(sum(r['abc'] == cls for r in rows), bool(rows) and all(r['revenue']['complete'] for r in rows))))
    xyz_matrix = add_xyz(db, user, window, provider, data['items'])
    return {**data, 'matrix': matrix, 'xyz_matrix': xyz_matrix, 'profit_reason': None if usable else 'нет данных: прибыль неполна или недоступна; нулевая и отрицательная прибыль не образуют класс'}


def geo(db, user, window, provider='all', sku_id=None):
    from . import geo_v2
    if provider not in ('all', 'wb'):
        return dict(period=window, provider=provider, complete=False, countries=[], regions=[],
            reason='нет данных: Ozon и ЯМ не передают регион в загруженном источнике', warehouse_reason='нет данных: продажи по складам не атрибутированы')
    data = geo_v2.report(db, user, (window.until-window.since).days+1, sku_id, since=window.since, until=window.until)
    complete = data.get('complete', False)
    def rows(key):
        return [dict(name=r['name'], units=core.measure(r['units'], complete), returns=core.measure(r['returns'], complete),
            revenue=core.measure(reason='нет данных: финансовая выручка не распределяется по регионам'),
            share=core.measure(r['share'] if data.get('units', 0) >= 100 else None, complete,
                reason='нет данных: малая база или источник неполон')) for r in data.get(key, [])]
    return dict(period=window, provider='wb', complete=complete, countries=rows('countries'), regions=rows('regions'), warehouses=rows('warehouses'),
        reason='География — только WB. Ozon и ЯМ не передают регион в загруженном источнике.',
        warehouse_reason='Доступны склады WB из warehouseName; Ozon и ЯМ не передают склад в этом источнике.' if data.get('warehouses') else 'нет данных: продажи по отдельным складам не атрибутированы')


def funnel(db, user, window, provider, compare='previous_period'):
    from . import funnel_v2
    data = base.funnel(db, user, provider)
    data.update(period=None, previous_period=None, period_reason=None)
    if provider == 'ym': return data
    snapshot = funnel_v2.overview(db, user, provider).get('period') or {}
    def parse(value):
        try:
            return dict(since=date.fromisoformat(str(value['start'])[:10]), until=date.fromisoformat(str(value['end'])[:10]))
        except (ValueError, TypeError, KeyError): return None
    selected, past = parse(snapshot.get('now')), parse(snapshot.get('before'))
    data['period'], data['previous_period'] = selected, past
    if window is not None and (selected is None or selected != dict(since=window.since, until=window.until)):
        data.update(current={}, previous={}, items=[], reason='нет данных: загружен снимок воронки за другой период; произвольный диапазон не поддерживается источником',
                    period_reason='Доступный период показан отдельно; общий фильтр не подменяется.')
        return data
    # A missing counter in the stored snapshot is unknown, not zero. The legacy
    # helper coalesces absent buyouts to zero; restore the source distinction.
    from ..marketplace_work_models import MarketplaceAccount as Account
    facts = list(db.scalars(select(Fact).join(Account, Account.id == Fact.account_id).where(
        Fact.tenant_id == user['tenant_id'], Account.tenant_id == user['tenant_id'], Account.provider == provider, Fact.kind == 'funnel')))
    if window and any(parse((f.raw or {}).get('selected', {}).get('period')) != selected for f in facts):
        data.update(current={}, previous={}, items=[], reason='нет данных: снимки карточек содержат разные периоды воронки')
        return data
    for section, rawkey in [('current', 'selected'), ('previous', 'past')]:
        for key in ['viewCount', 'openCount', 'cartCount', 'orderCount', 'buyoutCount']:
            if not facts or any((f.raw or {}).get(rawkey, {}).get(key) is None for f in facts):
                data[section][key] = core.measure(reason='нет данных: этап отсутствует в снимке площадки')
                for item in data['items']:
                    item[section][key] = core.measure(reason='нет данных: этап отсутствует в снимке площадки')
    expected = reports_v3.previous_period(window, compare) if window else None
    if compare is None or window and (not expected or past != dict(since=expected.since, until=expected.until)):
        data['previous'] = {}
        data['period_reason'] = 'Сравнение недоступно: снимок не содержит выбранную базу сравнения.'
    return data


def prices(db, user, window, provider='all'):
    from . import prices_v2, price_effect_v2
    source = prices_v2.overview(db, user, provider)
    data = base.prices(db, user, provider, source=source)
    finance = 'finance.read' in permissions(user)
    pricing = finance or 'mp_actions.write' in permissions(user)
    by_offer = {r['offer_id']: r for r in source['items']}
    ozon = {(r['account_id'], r['external_sku']) for r in source['items'] if r['provider'] == 'ozon'} if finance else set()
    snapshots = {(f.account_id, f.external_sku): f.raw or {} for f in db.scalars(select(Fact).where(
        Fact.tenant_id == user['tenant_id'], Fact.kind == 'prices', tuple_(Fact.account_id, Fact.external_sku).in_(ozon)))} if ozon else {}
    for row in data['items']:
        raw = by_offer[row['offer_id']]
        row['action_context'] = None
        if pricing:
            # WB price actions use the undiscounted list price and the current
            # seller discount, not the discounted price displayed in the grid.
            current = raw.get('list_price') if row['provider'] == 'wb' else raw.get('current_price')
            before = dict(price=current)
            if row['provider'] == 'wb': before['discount'] = raw.get('seller_discount')
            row['action_context'] = dict(external_sku=raw['external_sku'], offer_id=raw['external_sku'], before=before)
            if row['provider'] == 'ozon':
                snapshot = snapshots.get((raw['account_id'], raw['external_sku']), {})
                row['action_context'].update(offer_id=snapshot.get('offer_id'), product_id=snapshot.get('product_id') or snapshot.get('id'))
    effects = []
    if finance:
        report = price_effect_v2.report(db, user, until=window.until)
        for r in report['items']:
            if not str(window.since) <= r['week'] <= str(window.until) or provider != 'all' and r['provider'] != provider: continue
            effects.append(dict(id=r['id'], code=r['code'], name=r['name'], provider=r['provider'], day=r['week'],
                before=core.measure(r['price_before']), after=core.measure(r['price_after']),
                units_change=core.measure(r['units_change'] if Decimal(r.get('units_before') or 0) >= 100 else None,
                    reason='нет данных: мало наблюдений или база продаж меньше 100 шт.'),
                revenue_change=core.measure(r['revenue_change'] if Decimal(r.get('revenue_before') or 0) >= SMALL else None,
                    reason='нет данных: мало наблюдений или база выручки меньше 1 000 ₽'),
                conclusion=' '.join(str((r.get('conclusion') or {}).get(k) or '') for k in ('title', 'text'))))
    return {**data, 'effects': effects, 'effect_reason': None if effects else 'нет данных: нет подтверждённых изменений цены с достаточной базой в выбранном периоде',
        'snapshot_reason': 'Цены и участие в акциях — текущий загруженный снимок; период применяется только к эффекту изменения цены.'}


def ads(db, user, window, provider='all'):
    from . import ads_v2
    data = base.ads(db, user, window, provider)
    raw = ads_v2.overview(db, user, provider, window.since, window.until)
    if 'finance.read' in permissions(user):
        from .insight_analyses import advertising
        projection = {r['id']: r for r in advertising(db, user, window, provider)['items']}
        for row in data['items']:
            source = projection.get(row['id'], {})
            row['revenue'] = core.measure(source.get('ads_revenue'))
            row['drr'] = core.measure(Decimal(source['spend'])*100/Decimal(source['ads_revenue']) if source.get('ads_revenue') and Decimal(source['ads_revenue']) > 0 else None)
            row['romi'] = core.measure(source.get('romi'), reason='нет маржи: юнит-экономика товара неполна либо расход отсутствует')
        spend = sum((Decimal(r['spend']) for r in projection.values()), Decimal(0))
        revenue = sum((Decimal(r['ads_revenue']) for r in projection.values()), Decimal(0))
        data['summary']['drr'] = core.measure(spend*100/revenue if projection and revenue else None)
    for row, source in zip(data['campaigns'], raw['campaigns']):
        row['revenue'] = core.redact(user, core.measure(source.get('ads_revenue')))
        row['drr'] = core.redact(user, core.measure(source.get('drr_ads')))
    for row in [data['summary'], *data['items'], *data['campaigns']]:
        revenue = row.get('revenue', {}).get('value')
        if revenue is None or Decimal(revenue) < SMALL:
            row['drr'] = core.redact(user, core.measure(reason='нет данных: неполная или малая база выручки меньше 1 000 ₽'))
    data['reason'] = (data['reason'] or '')+' Реклама доступна только для WB; Ozon и ЯМ в этом источнике не загружены. ДРР кампаний использует атрибутированную выручку.'
    return data
