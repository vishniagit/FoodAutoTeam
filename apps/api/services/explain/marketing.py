"""Explanations for stored advertising, weekly expenses and placements."""
from decimal import Decimal

from sqlalchemy import select

from ...marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from ...marketing_models import MarketingPlacement as Placement
from ...opex_models import OpexEntry
from .. import ads_v2, attention_rules as rules, marketing as service, marketing_week, platform_core as core, platform_sales_ui
from ..marketing_expenses import ad_query
from ..money_v2 import catalog
from .common import PROVIDERS, bad, decimal, gap, keys, link, term
from .drill import choose, dated_key, entry, financial, freshness, hidden, identity, mark, note, path_response, strongest, total

ROUTE = '/sales?tab=ads'
LABELS = {'spend': ('Расходы на рекламу', '₽'), 'revenue': ('Выручка', '₽'), 'drr': ('ДРР', '%'),
          'orders': ('Заказы', 'шт'), 'views': ('Показы', 'шт'), 'clicks': ('Клики', 'шт'),
          'placements': ('Размещения', 'шт'), 'planned': ('Запланировано', '₽'),
          'committed': ('Согласовано', '₽'), 'paid': ('Оплачено', '₽'),
          'plan': ('План на месяц', '₽'), 'actual': ('Оплаты за месяц', '₽'),
          'linked': ('Связанные оплаты', '₽'), 'unlinked': ('Несвязанные оплаты', '₽')}


def ad_warning(settings, drr, current, previous, provider, category=None):
    return strongest((rules.evaluate(settings, 'drr', drr, target=rules.drr_target(settings, provider, category)),
                     rules.metric_attention(settings, 'units', decimal(current), decimal(previous))))


def annotate_ads(db, user, data, window, provider):
    from ..reports_v3 import previous_period
    settings = rules.read(db, user)
    old = previous_period(window, 'previous_period')
    before = platform_sales_ui.ads(db, user, old, provider)
    category = rules.sku_categories(db, user, {r['id'] for r in data['items']} - {None})
    for key in ('items', 'campaigns', 'summary'):
        rows = [data[key]] if key == 'summary' else data[key]
        previous = {r.get('id'): r for r in ([before[key]] if key == 'summary' else before[key])}
        for row in rows:
            earlier = previous.get(row.get('id'), {})
            warning = ad_warning(settings, row['drr']['value'], row['orders']['value'],
                                 earlier.get('orders', {}).get('value'), 'wb' if provider == 'all' else provider,
                                 category.get(row.get('id')) if key == 'items' else None)
            for metric in ('drr', 'orders'):
                if warning and ((metric == 'drr') == (warning.rule == 'drr')):
                    mark(row[metric], warning)
            if key != 'summary':
                mark(row, warning)
    return data


def annotate_week(db, user, data):
    settings = rules.read(db, user)
    return mark(data, rules.metric_attention(settings, 'drr', decimal(data['drr'])))


def campaign_rows(db, user, window, metric, settings):
    tenant = user['tenant_id']
    accounts = select(Account.id).where(Account.tenant_id == tenant, Account.provider == 'wb')
    query = select(Fact).where(Fact.tenant_id == tenant, Fact.kind == 'ads', Fact.account_id.in_(accounts),
                              Fact.day >= window.since, Fact.day <= window.until).order_by(Fact.day, Fact.id)
    offers, skus, _ = catalog(db, tenant)
    for fact in db.scalars(query):
        data = fact.raw or {}
        campaign = data.get('campaign_name') or data.get('advert_name') or f'Кампания {fact.category}'
        offer = offers.get((fact.account_id, fact.external_sku))
        sku = skus.get(offer.sku_id) if offer else None
        sku_id = sku.id if sku else f'wb:{fact.external_sku}'
        name = sku.name if sku else data.get('name') or sku_id
        spend, revenue = decimal(fact.amount or 0), decimal(data.get('sum_price') or 0)
        values = {'spend': spend, 'revenue': revenue, 'views': data.get('views') or 0, 'clicks': data.get('clicks') or 0,
                  'orders': fact.quantity or 0, 'drr': spend * 100 / revenue if revenue >= 1000 else None}
        yield entry([('wb', PROVIDERS['wb']), (fact.category, campaign), (sku_id, name), dated_key(fact.day)],
                    fact.id, name, values[metric], 'Статистика кампаний WB', day=fact.day, href=ROUTE,
                    attention=ad_warning(settings, values['drr'], None, None, 'wb', sku.category if sku else None)
                    if financial(user) and metric in ('drr', 'spend', 'revenue') else None,
                    basis={'spend': spend, 'revenue': revenue})


def finance_rows(db, user, window, metric, provider, settings, *, operational=False):
    revenue_key = 'revenue_operational' if operational else 'revenue'
    rows, _ = core.aggregate(db, user, window, ('sku', 'day'), provider, metrics=['ads', revenue_key])
    names = {key: row.name for key, row in catalog(db, user['tenant_id'])[1].items()}
    for row in rows:
        sku, day = row['dimensions']['sku'], row['dimensions']['day']
        name = names.get(sku, 'Товар не сопоставлен')
        spend = decimal(row['metrics']['ads']['value'])
        revenue = decimal(row['metrics'][revenue_key]['value'])
        value = {'spend': abs(spend) if operational and spend is not None else spend, 'revenue': revenue}.get(metric)
        yield entry([(provider, PROVIDERS[provider]), (None, 'Начисления без номера кампании'), (sku, name), dated_key(day)],
                    f'{provider}:{sku}:{day}', name, value, 'Витрина начислений «Реклама»', day=day,
                    href='/finance', basis={'spend': spend, 'revenue': revenue})


def drr(records):
    spend = sum((r.basis.get('spend') or 0 for r in records), Decimal(0))
    revenue = sum((r.basis.get('revenue') or 0 for r in records), Decimal(0))
    return spend * 100 / revenue if revenue >= 1000 else None


def explain(db, user, body, settings):
    keys(body, {'view', 'provider', 'campaign', 'sku', 'placement'})
    view = choose(body, 'view', {'campaigns', 'week', 'placements', 'calendar'}, 'campaigns')
    core.authorize(user, 'sales.read' if view == 'campaigns' else 'marketing.read')
    metric = body.metric
    allowed = {'campaigns': {'spend', 'revenue', 'drr', 'orders', 'views', 'clicks'},
               'week': {'spend', 'drr', 'placements'}, 'placements': {'planned', 'committed', 'paid', 'placements'},
               'calendar': {'plan', 'actual', 'linked', 'unlinked'}}
    if metric not in allowed[view]:
        bad()
    label, unit = LABELS[metric]
    if unit != 'шт' and not financial(user):
        return hidden(body, label, unit)
    if view == 'calendar':
        return calendar_budget(db, user, body, label, unit)
    if view == 'placements' or metric == 'placements':
        return placements(db, user, body, label, unit)
    provider = choose(body, 'provider', PROVIDERS, 'all')
    sku, campaign = identity(body, 'sku'), identity(body, 'campaign')
    window = body.period
    raw = ads_v2.overview(db, user, provider, window.since, window.until)
    warning = freshness(settings, 'ads', raw['updated_at'], failed=bool(raw['error']))
    notes = [note('Статистика кампаний WB', ROUTE, raw['updated_at'])] if provider in ('all', 'wb') else []
    records = []
    reasons = []
    if view == 'week':
        from ...report_schemas import ReportPeriod
        week = marketing_week.spend(db, user)
        if window != ReportPeriod(since=week['since'], until=week['until']):
            bad('Период рекламы на этой неделе изменился. Обновите экран')
        value = week['total' if metric == 'spend' else 'drr']
        if week['reason']:
            reasons.append(gap(week['reason'], ROUTE))
        records.extend(campaign_rows(db, user, window, 'spend', settings))
        for market in ('ozon', 'ym'):
            records.extend(finance_rows(db, user, window, 'spend', market, settings, operational=True))
        query = ad_query(db, user).where(OpexEntry.day.between(window.since, window.until), OpexEntry.planned.is_(False))
        for row in db.scalars(query):
            records.append(entry([('journal', 'Журнал расходов'), (None, 'Оплаты без номера кампании'),
                (None, 'Товар не указан'), dated_key(row.day)], row.id, row.note or 'Оплата рекламы',
                row.amount, 'Журнал расходов', day=row.day, href=link('/finance/expenses', tab='journal', operation=row.id)))
        notes.extend(note(marketing_week.NOTES[key]) for key in ('ozon', 'ym', 'journal'))
        if metric == 'drr':
            from .common import response, take_path
            take_path(body.path, [])
            return response(body, label, unit, value, formula=[term('Расходы на рекламу', week['total'], unit='₽'),
                term('Операционная выручка', week['revenue'], '÷', '₽'), term('Перевод в проценты', 100, '×', '')],
                freshness=notes, gaps=reasons or ([gap('Не хватает данных о расходах или выручке')] if value is None else []),
                attention=[w] if (w := strongest((warning, rules.metric_attention(settings, 'drr', decimal(value))))) else [])
    else:
        data = platform_sales_ui.ads(db, user, window, provider)
        rows = data['campaigns'] if campaign else data['items']
        target = next((r for r in rows if r['id'] == (campaign or sku)), None) if campaign or sku else data['summary']
        if target is None:
            from fastapi import HTTPException
            raise HTTPException(404, 'Кампания или товар не найдены')
        cell = target.get(metric, {})
        value = cell.get('value')
        if cell.get('reason'):
            reasons.append(gap(cell['reason'], ROUTE))
        if provider in ('all', 'wb'):
            records = list(campaign_rows(db, user, window, metric, settings))
        else:
            records = list(finance_rows(db, user, window, metric, provider, settings))
            notes.append(note('Финансовые начисления «Реклама»', '/finance'))
        if campaign:
            records = [r for r in records if r.coordinates[1][0] == campaign]
        if sku:
            records = [r for r in records if r.coordinates[2][0] == sku]
        warning = strongest((warning, rules.metric_attention(settings, metric, decimal(value), provider=provider)))
    def formula(group, result, depth):
        if metric != 'drr':
            return [term('Сумма по дням', result)]
        value_spend = sum((r.basis.get('spend') or 0 for r in group), Decimal(0)) if group else None
        value_revenue = sum((r.basis.get('revenue') or 0 for r in group), Decimal(0)) if group else None
        return [term('Расходы на рекламу', value_spend, unit='₽'), term('Выручка', value_revenue, '÷', '₽'),
                term('Перевод в проценты', 100, '×', '')]
    return path_response(body, label, unit, ('provider', 'campaign', 'sku', 'day'), records,
                         value=value, aggregate=drr if metric == 'drr' else total, formula=formula,
                         additive=metric != 'drr', href=ROUTE, notes=notes, gaps=reasons, warning=warning)


def placements(db, user, body, label, unit):
    selected = identity(body, 'placement')
    if selected:
        service.read(db, Placement, user, selected)
    rows = [row for row in service.list_rows(db, user) if row.status != 'cancelled'
            and body.period.since <= service.placement_day(row) <= body.period.until and (not selected or row.id == selected)]
    views = service.placement_views(db, user, rows, '')
    records = []
    for source, row in zip(rows, views):
        day = service.placement_day(source)
        metric = body.metric
        value = 1 if metric == "placements" else row.get("paid" if metric == "paid" else "planned_cost") if metric != "committed" or row["status"] in ("agreed", "published") else None
        records.append(entry([(row["channel"], row["channel"]), (source.id, source.title), (None, 'Размещение целиком'),
            dated_key(day)], source.id, source.title, value, 'Календарь размещений', day=day,
            href=link('/sales', tab='ads', marketing='placements')))
    return path_response(body, label, unit, ('provider', 'campaign', 'sku', 'day'), records, href=ROUTE)


def calendar_budget(db, user, body, label, unit):
    from .. import marketing_expenses
    from .common import month
    month(body)
    window = body.period
    metric = body.metric
    data = service.calendar(db, user, window.since, window.until, window.since, '')
    records = []
    if metric == 'plan':
        for row in service.list_rows(db, user):
            if row.status == 'cancelled' or not window.since <= row.planned_on <= window.until:
                continue
            records.append(entry([(None, 'Внешняя реклама'), (row.id, row.title), (None, 'Бюджет размещения'),
                dated_key(row.planned_on)], row.id, row.title, row.planned_cost, 'Календарь размещений',
                day=row.planned_on, href=ROUTE))
    else:
        query = ad_query(db, user).where(OpexEntry.day.between(window.since, window.until), OpexEntry.planned.is_(False))
        entries = list(db.scalars(query))
        shares = marketing_expenses.shares(db, [row.id for row in entries])
        for row in entries:
            assigned = shares.get(row.id, Decimal(0))
            value = {'actual': row.amount, 'linked': assigned, 'unlinked': row.amount-assigned}[metric]
            title = row.note or 'Оплата рекламы'
            records.append(entry([('journal', 'Журнал расходов'), (None, 'Статья «Реклама»'),
                (None, 'Товар не указан'), dated_key(row.day)], row.id, title, value, 'Журнал расходов',
                day=row.day, href=link('/finance/expenses', tab='journal', operation=row.id)))
    return path_response(body, label, unit, ('provider', 'campaign', 'sku', 'day'), records,
        value=data['budget'][metric], href=ROUTE)
