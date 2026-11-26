"""WB bid decisions from complete local snapshots and closed Moscow dates."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

from fastapi import HTTPException
from sqlalchemy import select

from ..ads_search_models import MarketplaceAdCluster as Cluster
from ..connectors.mp_actions import AdsMinus, clean
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from . import calc_settings
from .ads_search import average_position, cluster_states, product_label, product_labels
from .autopilot_planning import decision
from .marketplace_data_policy import business_day
from .marketplace_work import account_key, digest
from .marketplace_price_rules import positive_money, rubles

ACTION_KINDS = ('ads_cluster_bid', 'ads_campaign_pause')
LIMIT_NOTICE = 'Контроль по вчерашнему дню: WB обновляет статистику с задержкой до 3 минут, платформа загружает её раз в сутки.'
STRATEGIES = {'cpo': 'Целевая цена заказа (CPO)', 'drr': 'Целевой ДРР (оценка)',
              'position': 'Диапазон средней рекламной позиции'}


def money_text(value):
    return str(value.quantize(Decimal('.01'))) if value is not None else None


def percentage(value, *, signed=False):
    return (f'{value:+.1f}' if signed else f'{value:.1f}').replace('.', ',') + '%'


def complete_sum(values):
    return sum(values) if values and None not in values else None


def measured(rows, key):
    return complete_sum([row.metrics.get(key) for row in rows])


def data_for_strategy(strategy, spend, orders, position, unit_price, cpo, drr, settings):
    if strategy == 'position' and position is not None and position > 0:
        edge = max(settings.position_min, min(settings.position_max, position))
        return position, Decimal(edge), f'Диапазон средней рекламной позиции {settings.position_min}–{settings.position_max}'
    if strategy == 'cpo' and cpo is not None:
        return cpo, settings.target_cpo, f'CPO = {rubles(spend)} ÷ {orders} = {rubles(cpo)} · цель {rubles(settings.target_cpo)}'
    if strategy == 'drr' and drr is not None:
        revenue = orders * unit_price
        formula = (f'Выручка (оценка) = {orders} × {rubles(unit_price)} = {rubles(revenue)}. '
                   f'ДРР (оценка) = {rubles(spend)} ÷ {rubles(revenue)} × 100 = {percentage(drr)}'
                   f' · цель {percentage(settings.target_drr_pct)}')
        return drr, settings.target_drr_pct, formula
    return None, None, None


def proposed_rate(current, deviation, settings, step, dead_zone=Decimal('.1')):
    if abs(deviation) < dead_zone:
        return None
    share = max(-step / 100, min(step / 100, deviation))
    lower = max(Decimal(settings.min_bid), current * (1 - step / 100))
    upper = min(Decimal(settings.max_bid), current * (1 + step / 100))
    if lower.to_integral_value(rounding=ROUND_CEILING) > upper.to_integral_value(rounding=ROUND_FLOOR):
        return None
    raw = max(lower, min(upper, current * (1 + share)))
    # Round towards the old bid so rounding cannot exceed the permitted change.
    new = raw.to_integral_value(rounding=ROUND_FLOOR if share > 0 else ROUND_CEILING)
    new = max(lower.to_integral_value(rounding=ROUND_CEILING), min(upper.to_integral_value(rounding=ROUND_FLOOR), new))
    return int(new) if (new - current) * deviation > 0 else None


def cluster_decision(pair, term, rows, state, current, unit_price, settings, step, start, end,
                     dead_zone=Decimal('.1'), *, product_name=None):
    strategy = settings.strategy
    spend = complete_sum([row.spend for row in rows])
    views, clicks, orders = (measured(rows, key) for key in ('views', 'clicks', 'orders'))
    position = average_position(rows, exact=True)
    cpo = spend / orders if spend is not None and orders else None
    drr = cpo / unit_price * 100 if cpo is not None and unit_price else None
    value, target, formula = data_for_strategy(strategy, spend, orders, position, unit_price, cpo, drr, settings)
    campaign, sku = pair[1:]
    summary = (f'{start:%d.%m.%Y}–{end:%d.%m.%Y} · показы: {views if views is not None else "нет данных"}'
               f' · клики: {clicks if clicks is not None else "нет данных"} · заказы: {orders if orders is not None else "нет данных"}')
    if position is not None:
        summary += ' · средняя рекламная позиция ' + f'{position:.2f}'.replace('.', ',')
    evidence = {'period': [str(start), str(end)], 'strategy': strategy, 'views': views, 'clicks': clicks, 'orders': orders,
                'avg_position': money_text(position), 'spend': money_text(spend), 'sku_order_price': money_text(unit_price),
                'cpo': money_text(cpo), 'drr_estimate_pct': money_text(drr), 'metric': money_text(value), 'target': money_text(target)}
    reason = None
    new = None
    if state != 'active':
        reason = 'Кластер исключён, архивирован или отсутствует в списке активных'
    elif not ((views or 0) >= settings.min_views or (clicks or 0) >= settings.min_clicks):
        reason = 'Недостаточно показов и кликов за окно'
    elif current is None or current <= 0:
        reason = 'Нет текущей ставки в снимке WB'
    elif value is None:
        reason = 'Нет данных для расчёта ' + STRATEGIES[strategy]
    else:
        deviation = (value - target) / target
        if strategy != 'position':
            deviation = -deviation
        if abs(deviation) < dead_zone:
            percent = format((dead_zone * 100).normalize(), 'f').replace('.', ',')
            reason = f'Отклонение меньше {percent} %'
        elif deviation > 0 and strategy != 'position' and not views:
            reason = 'Для повышения ставки по CPO или ДРР нужны показы'
        else:
            new = proposed_rate(current, deviation, settings, step, dead_zone)
            if new is None:
                reason = 'Нет целой ставки в нужном направлении в пределах шага и границ'
    title = f'WB {campaign} · {product_name or f"SKU {sku}"} · {term}'
    before = {'bid': money_text(current)}
    explanation = [formula] if formula else []
    if strategy != 'cpo' and cpo is not None:
        explanation.append(f'CPO {rubles(cpo)}')
    if strategy != 'drr' and drr is not None:
        explanation.append(f'ДРР (оценка) {percentage(drr)}')
    explanation.append(summary)
    public = [formula, summary] if strategy == 'position' and formula else [summary]
    if new is not None:
        change = (Decimal(new) - current) / current * 100
        detail = f'Изменение ставки {percentage(change, signed=True)} · предел шага {percentage(step)}'
        explanation.append(detail)
        public.append(detail)
    payload = {'account_id': pair[0], 'campaign_id': campaign, 'external_sku': sku, 'phrase': term,
               'before': before, 'bid': new, 'bid_evidence': evidence, 'explanation': '. '.join(explanation),
               'public_explanation': '. '.join(public),
               'limits': {'min_bid': settings.min_bid, 'max_bid': settings.max_bid, 'max_step_pct': str(step)}}
    return {**decision('bid:' + digest([*pair, term]), title, evidence, payload, reason=reason or 'ready', blocked=bool(reason)),
            'action_kind': 'ads_cluster_bid', 'display_before': before, 'display_after': {'bid': new},
            'explanation': payload['explanation'], 'public_explanation': payload['public_explanation']}


def sku_order_prices(db, tenant, scope, start, end):
    samples = defaultdict(lambda: defaultdict(list))
    if not scope:
        return {}
    accounts = {key[0] for key in scope}
    skus = {key[1] for key in scope}
    facts = db.scalars(select(Fact).where(*bid_facts(tenant, accounts),
        Fact.external_sku.in_(skus), Fact.day.between(start, end), Fact.kind.in_(('orders', 'sales'))))
    for row in facts:
        key = row.account_id, row.external_sku
        if key not in scope or not row.quantity or row.quantity < 0:
            continue
        if row.kind == 'orders' and row.category == 'ordered':
            amount = positive_money(row.raw.get('priceWithDisc'))
            if amount:
                samples[key]['orders'].append((amount * row.quantity, row.quantity))
        elif row.kind == 'sales' and row.category == 'sale' and row.amount and row.amount > 0:
            samples[key]['sales'].append((row.amount, row.quantity))
    return {key: sum(amount for amount, _ in rows) / sum(quantity for _, quantity in rows)
            for key, kinds in samples.items() if (rows := kinds.get('orders') or kinds.get('sales'))}


def bid_facts(tenant, aids):
    return (Fact.tenant_id == tenant, Fact.account_id.in_(aids))


def campaigns(db, tenant):
    return sorted({value for value in db.scalars(select(Fact.category).join(
        Account, (Account.id == Fact.account_id) & (Account.tenant_id == Fact.tenant_id)).where(
        Fact.tenant_id == tenant, Account.provider == 'wb', Fact.kind.in_(('ads', 'ads_cluster_list'))).distinct())
        if value.isascii() and value.isdecimal() and not value.startswith('0')})


def proposals(db, policy, config, cursor, at, limit):
    settings = config.ads_bid
    tenant = policy.tenant_id
    dead_zone = calc_settings.get(db, tenant, 'ads.dead_zone_pct', 'wb') / 100
    accounts = select(Account.id).where(Account.tenant_id == tenant, Account.provider == 'wb',
                                        Account.account_key == account_key('wb'))
    if config.account_ids:
        accounts = accounts.where(Account.id.in_(config.account_ids))
    aids = list(db.scalars(accounts))
    cards, names = product_labels(db, tenant, aids)
    end = business_day(at) - timedelta(days=1)
    start = end - timedelta(days=settings.window_days - 1)
    conditions = bid_facts(tenant, aids)
    facts = select(Fact).where(*conditions, Fact.kind.in_(('ads_cluster_list', 'ads_cluster_bids')))
    daily = select(Cluster).where(Cluster.tenant_id == tenant, Cluster.account_id.in_(aids), Cluster.day.between(start, end))
    if settings.campaign_ids:
        facts = facts.where(Fact.category.in_(settings.campaign_ids))
        daily = daily.where(Cluster.campaign_id.in_(settings.campaign_ids))
    offers = {key for key, card in cards.items() if card.sku_id in config.sku_ids} if config.sku_ids else None

    cluster_rows = defaultdict(list)
    for row in db.scalars(daily.order_by(Cluster.day)):
        if offers is None or (row.account_id, row.external_sku) in offers:
            cluster_rows[row.account_id, row.campaign_id, row.external_sku, row.phrase].append(row)
    snapshots = [row for row in db.scalars(facts.order_by(Fact.updated_at, Fact.id))
                 if offers is None or (row.account_id, row.external_sku) in offers]
    states = cluster_states([row for row in snapshots if row.kind == 'ads_cluster_list'])
    bids = {(row.account_id, row.category, row.external_sku, row.raw['phrase']): row.amount
            for row in snapshots if row.kind == 'ads_cluster_bids'}
    minus = {(row.account_id, row.category, row.external_sku): sorted(set(row.raw['minus']))
             for row in snapshots if row.kind == 'ads_cluster_list' and 'minus' in row.raw}
    keys = states.keys() | cluster_rows.keys() | bids.keys()
    sku_keys = {(key[0], key[2]) for key in keys}
    prices = sku_order_prices(db, tenant, sku_keys, start, end)
    rejected = defaultdict(dict)
    proposals = []
    for account, campaign, sku, term in sorted(keys):
        key = (account, campaign, sku, term)
        pair = key[:3]
        rows, state = cluster_rows[key], states.get(key)
        spend = complete_sum([row.spend for row in rows])
        if (settings.reject_spend is not None and state == 'active' and spend is not None
                and spend >= settings.reject_spend and measured(rows, 'orders') == 0
                and term not in minus.get(pair, [])):
            rejected[pair][term] = spend
            continue
        proposals.append(cluster_decision(pair, term, rows, state, bids.get(key), prices.get((account, sku)),
                                          settings, config.max_step_pct, start, end, dead_zone,
                                          product_name=product_label(cards.get((account, sku)), names, sku)))

    for pair, terms in sorted(rejected.items()):
        account, _, sku = pair
        proposals.append(minus_decision(pair, terms, minus.get(pair), settings, start, end,
                                        product_name=product_label(cards.get((account, sku)), names, sku)))
    if settings.daily_limit is not None:
        scoped_campaigns = {(aid, cid) for aid, cid, sku, _ in keys}
        if offers is not None:
            yesterday = db.execute(select(Fact.account_id, Fact.category, Fact.external_sku).where(
                *conditions, Fact.kind == 'ads', Fact.day == end))
            scoped_campaigns.update((aid, cid) for aid, cid, sku in yesterday if (aid, sku) in offers)
        proposals.extend(pause_decisions(db, conditions, settings, end, scoped_campaigns if offers is not None else None))

    page = sorted((item for item in proposals if item['target_ref'] > cursor),
                  key=lambda item: item['target_ref'])[:limit + 1]
    return page[:limit], page[limit - 1]['target_ref'] if len(page) > limit else ''


def minus_decision(pair, terms, previous, settings, start, end, *, product_name=None):
    account, campaign, sku = pair
    final = sorted(set(previous or []) | terms.keys())
    reason = None
    if previous is None:
        reason = 'Нет полного снимка текущих минус-фраз WB'
    elif not AdsMinus.valid_terms(final) or clean(final) != final:
        reason = 'Проверьте минус-фразы и лимит WB в 1000 фраз'
    before = {'norm_queries': previous}
    explanation = f'{len(terms)} кластеров с расходом от {rubles(settings.reject_spend)} и 0 заказов за окно'
    evidence = {'period': [str(start), str(end)], 'spend_by_phrase': [[term, money_text(spend)] for term, spend in sorted(terms.items())],
                'orders': 0, 'reject_spend': money_text(settings.reject_spend)}
    payload = {'account_id': account, 'campaign_id': campaign, 'external_sku': sku, 'before': before,
               'norm_queries': final, 'bid_evidence': evidence, 'explanation': explanation,
               'public_explanation': f'{len(terms)} кластеров без заказов за окно'}
    return {**decision('minus:' + digest(pair), f'Минус-фразы WB {campaign} · {product_name or f"SKU {sku}"}', evidence,
                       payload, reason=reason or 'ready', blocked=bool(reason)),
            'action_kind': 'ads_minus', 'display_before': before, 'display_after': {'norm_queries': final},
            'explanation': explanation, 'public_explanation': payload['public_explanation']}


def pause_decisions(db, conditions, settings, day, scope):
    query = select(Fact).where(*conditions, Fact.kind == 'ads', Fact.day == day)
    if settings.campaign_ids:
        query = query.where(Fact.category.in_(settings.campaign_ids))
    rows = defaultdict(list)
    for row in db.scalars(query):
        pair = row.account_id, row.category
        if scope is None or pair in scope:
            rows[pair].append(row.amount)
    for pair, amounts in sorted(rows.items()):
        spend = complete_sum(amounts)
        if spend is None or spend <= settings.daily_limit:
            continue
        account, campaign = pair
        explanation = f'Расход за {day:%d.%m.%Y}: {rubles(spend)} · лимит {rubles(settings.daily_limit)}. {LIMIT_NOTICE}'
        evidence = {'day': str(day), 'spend': money_text(spend), 'daily_limit': money_text(settings.daily_limit)}
        payload = {'account_id': account, 'campaign_id': campaign, 'before': {'status': 9},
                   'explanation': explanation, 'public_explanation': LIMIT_NOTICE, 'bid_evidence': evidence}
        yield {**decision('pause:' + digest(pair), f'Пауза кампании WB {campaign}', evidence, payload),
               'action_kind': 'ads_campaign_pause', 'display_before': {'status': 9}, 'display_after': {'status': 11},
               'explanation': explanation, 'public_explanation': LIMIT_NOTICE}


def confirmation_issue(db, tenant, kind, payload):
    """Re-read the latest local bid and cluster list before confirming a draft."""
    from ..autopilot_models import AutopilotPolicy
    from ..domains.platform_v3.autopilot_schemas import DraftSettings
    from ..models import now

    ref = payload.get('autopilot', {})
    rule = db.scalar(select(AutopilotPolicy).where(AutopilotPolicy.tenant_id == tenant,
        AutopilotPolicy.id == ref.get('rule_id'), AutopilotPolicy.kind == 'ads_bid', AutopilotPolicy.provider == 'wb'))
    if (rule is None or rule.mode != 'drafts'
            or rule.configuration_version != ref.get('rule_version')):
        return 'Правило биддера изменилось или выключено. Создайте новый черновик.'
    account = db.scalar(select(Account).where(Account.tenant_id == tenant, Account.id == payload.get('account_id'),
        Account.provider == 'wb', Account.account_key == account_key('wb')))
    if account is None:
        return 'Кабинет WB изменился. Обновите область правила.'
    config = DraftSettings.model_validate(rule.settings)
    settings = config.ads_bid
    conditions = (*bid_facts(tenant, [account.id]), Fact.category == payload['campaign_id'])
    if kind == 'ads_campaign_pause':
        day = business_day(now()) - timedelta(days=1)
        amounts = list(db.scalars(select(Fact.amount).where(*conditions, Fact.kind == 'ads', Fact.day == day)))
        spend = complete_sum(amounts)
        if (payload['bid_evidence']['day'] != str(day) or settings.daily_limit is None
                or spend is None or spend <= settings.daily_limit):
            return 'Вчерашний расход больше не подтверждает паузу. Повторите пробный прогон.'
        return None

    query = select(Fact).where(*conditions, Fact.external_sku == payload['external_sku'])
    listings = list(db.scalars(query.where(Fact.kind == 'ads_cluster_list').order_by(Fact.updated_at.desc(), Fact.id.desc())))
    if kind == 'ads_minus':
        previous = next((sorted(set(row.raw['minus'])) for row in listings if 'minus' in row.raw), None)
        if previous is None or previous != payload['before']['norm_queries']:
            return 'Список минус-фраз изменился. Создайте новый черновик.'
        return None

    term = payload['phrase']
    listing = next((row for row in listings if 'active' in row.raw), None)
    if listing is None or cluster_states([listing]).get((account.id, payload['campaign_id'], payload['external_sku'], term)) != 'active':
        return 'Кластер больше не активен. Создайте новый черновик после синхронизации.'
    current = db.scalar(select(Fact.amount).where(*conditions, Fact.external_sku == payload['external_sku'],
        Fact.kind == 'ads_cluster_bids', Fact.raw['phrase'].as_string() == term)
        .order_by(Fact.updated_at.desc(), Fact.id.desc()).limit(1))
    if current is None or current <= 0:
        return 'В свежем снимке WB нет текущей ставки кластера.'
    new = payload['bid']
    if not settings.min_bid <= new <= settings.max_bid or abs(new - current) * 100 > config.max_step_pct * current:
        return 'Ставка выходит за пределы правила или превышает допустимый шаг от текущей ставки.'
    if current != Decimal(payload['before']['bid']):
        return 'Текущая ставка изменилась. Создайте новый черновик.'
    return None
