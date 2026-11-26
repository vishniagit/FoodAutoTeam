"""Tenant-scoped projections for promotion analytics and seller SEO."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
import re
from urllib.parse import urlencode

from fastapi import HTTPException
from sqlalchemy import func, select

from ..ads_search_models import MarketplaceAdCluster as Cluster, MarketplaceSearchQuery as Search
from ..connectors.ads_search import performance_credentials, search_stream_error
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplaceStream as Stream
from ..mp_action_models import MPAction
from ..security import permissions
from . import calc_settings, attention_rules, content_v2, product_names
from .marketplace_work import coverage, digest, instant

ZONES = ('search', 'recommendation')
MONEY = Decimal('.01')
SEARCH_METRICS = dict(frequency='frequency', median_position='medianPosition', avg_position='avgPosition',
                      visibility='visibility', transitions='openCard', carts='addToCart', orders='orders',
                      open_to_cart='openToCart', cart_to_order='cartToOrder')
SEARCH_EMPTY = 'За выбранный период нет загруженных поисковых запросов WB.'
NO_SKU_ADS = 'По этому товару нет рекламных показов — кластеры появятся после запуска кампании'
NO_CLUSTERS = 'За выбранный период WB не передал рекламные кластеры.'
AD_KINDS = ('ads', 'ads_zones', 'ads_cluster_list', 'ads_cluster_bids',
            'ozon_ads_campaigns', 'ozon_ads_daily', 'ozon_ads_products')


def accounts(db, user, providers, account_id=None):
    query = select(Account).where(Account.tenant_id == user['tenant_id'], Account.provider.in_(providers))
    if account_id:
        query = query.where(Account.id == account_id)
    rows = {row.id: row for row in db.scalars(query)}
    if account_id and not rows:
        raise HTTPException(404, 'Кабинет площадки не найден')
    return rows


def total(values):
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def percent(part, whole):
    return (Decimal(part) * 100 / whole).quantize(MONEY) if part is not None and whole else None


def fraction(part, whole):
    return (Decimal(part) / whole).quantize(MONEY) if part is not None and whole else None


def ad_metrics(rows, financial):
    spend = total(row.amount for row in rows) if financial else None
    revenue = total(Decimal(value) for row in rows if (value := row.raw.get('sales', row.raw.get('sum_price'))) is not None)
    return {'spend': spend, 'views': total(row.raw.get('views') for row in rows),
            'clicks': total(row.raw.get('clicks') for row in rows), 'orders': total(row.quantity for row in rows),
            'drr': percent(spend, revenue)}


def zones(rows, financial):
    parts = {name: ad_metrics([row for row in rows if row.raw['placement'] == name], financial) for name in ZONES}
    spend = total(part['spend'] for part in parts.values())
    orders = total(part['orders'] for part in parts.values())
    views = total(part['views'] for part in parts.values())
    if not rows:
        return []
    return [{'placement': name, **part, 'spend_share': percent(part['spend'], spend),
             'orders_share': percent(part['orders'], orders), 'views_share': percent(part['views'], views)}
            for name, part in parts.items()]


def reconcile(baseline, cluster_rows, placements, complete):
    cluster_spend = total(row.spend for row in cluster_rows)
    if complete and not cluster_rows:
        cluster_spend = Decimal('0.00')
    zone_spend = total(row.amount for row in placements)
    # Campaign v3 covers all spend, including phrases hidden by WB. When the
    # cluster API returns more, preserve the signed variance for investigation.
    cluster_delta = baseline - cluster_spend if baseline is not None and cluster_spend is not None and complete else None
    return {'campaign': baseline, 'clusters': cluster_spend, 'zones': zone_spend,
            'outside_clusters': max(Decimal(0), cluster_delta) if cluster_delta is not None else None,
            'cluster_delta': cluster_delta,
            'zone_delta': baseline - zone_spend if baseline is not None and zone_spend is not None else None}


def cluster_metrics(text, rows, week, settings, financial, status, bid):
    spend = total(row.spend for row in rows) if financial else None
    totals = {key: total(row.metrics.get(key) for row in rows) for key in ('views', 'clicks', 'orders')}
    complete_views = rows and all(row.metrics.get('views') is not None for row in rows)
    if not complete_views:
        totals['views'] = None
    recent_spend = total(row.spend for row in week) if financial else None
    evidence = week and all(row.metrics.get('orders') == 0 and row.spend is not None for row in week)
    return {'phrase': text, 'spend': spend, **totals, 'avg_position': average_position(rows),
            'carts': total(row.metrics.get('atbs') for row in rows),
            'ctr': percent(totals['clicks'], totals['views']) if complete_views else None,
            'cpm': fraction(spend * 1000, totals['views']) if spend is not None and complete_views else None,
            'order_cost': fraction(spend, totals['orders']),
            'cpc': fraction(spend, totals['clicks']), 'drr': None, 'bid': bid if financial else None,
            'status': status, 'attention': attention_rules.evaluate(settings, 'ad_cluster_waste', recent_spend) if evidence else None}


def average_position(rows, *, exact=False):
    positions = [(Decimal(row.metrics['avgPos']), row.metrics.get('views'))
                 for row in rows if row.metrics.get('avgPos') is not None]
    if not positions:
        return None
    if all(weight for _, weight in positions):
        average = sum(value * weight for value, weight in positions) / sum(weight for _, weight in positions)
    else:
        average = sum(value for value, _ in positions) / len(positions)
    return average if exact else average.quantize(MONEY)


def cluster_states(listing):
    return {(row.account_id, row.category, row.external_sku, term): state for row in listing
            for state in ('active', 'archived', 'excluded') for term in row.raw.get(state, [])}


def pending_bids(db, user, account, campaign, sku, financial):
    from .mp_actions import visible

    rows = db.execute(select(MPAction.id, MPAction.payload).where(
        visible(user), MPAction.provider == 'wb', MPAction.kind == 'ads_cluster_bid',
        MPAction.status == 'draft', MPAction.payload['account_id'].as_string() == account,
        MPAction.payload['campaign_id'].as_string() == campaign,
        MPAction.payload['external_sku'].as_string() == sku
    ).order_by(MPAction.created_at.desc(), MPAction.id.desc()))
    proposals = {}
    for identity, payload in rows:
        explanation = payload['explanation' if financial else 'public_explanation']
        proposals.setdefault(payload['phrase'], {'action_id': identity, 'bid': payload['bid'], 'explanation': explanation})
    return proposals


def ozon_summary(db, tenant, account_ids, window, financial):
    rows = list(db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.account_id.in_(account_ids),
        Fact.kind == 'ozon_ads_daily', Fact.day.between(window.since, window.until))))
    return ad_metrics(rows, financial) if rows else None


def product_labels(db, tenant, account_ids):
    offers = {(offer.account_id, offer.external_sku): offer for offer in db.scalars(select(Offer).where(
        Offer.tenant_id == tenant, Offer.account_id.in_(account_ids)))}
    names = product_names.catalog_names(db, tenant, (offer.sku_id for offer in offers.values()))
    return offers, names


def product_label(offer, names, external, fallback=None):
    return product_names.display(names.get(offer.sku_id) if offer else None, offer.name if offer else None,
                                 fallback, f'SKU {external}')


def advertising(db, user, window, provider='all', account_id=None, campaign_id=None, external_sku=None, compare=None):
    tenant = user['tenant_id']
    policies = permissions(user)
    financial = 'finance.read' in policies
    managed = accounts(db, user, ('wb', 'ozon') if provider == 'all' else (provider,), account_id)
    can_see_minus = 'ads_search.minus.write' in policies
    week_start = window.until - timedelta(days=calc_settings.get(db, tenant, 'ads.waste_days', 'wb') - 1)
    fact_query = select(Fact).where(Fact.tenant_id == tenant, Fact.account_id.in_(managed), Fact.kind.in_(AD_KINDS),
        (Fact.day.between(window.since, window.until)) | Fact.kind.in_(('ozon_ads_campaigns', 'ads_cluster_list', 'ads_cluster_bids')))
    facts = defaultdict(lambda: defaultdict(list))
    for row in db.scalars(fact_query):
        facts[row.account_id, row.category][row.kind].append(row)
    cluster_query = select(Cluster).where(Cluster.tenant_id == tenant, Cluster.account_id.in_(managed),
        Cluster.day.between(min(window.since, week_start), window.until))
    daily = defaultdict(list)
    for row in db.scalars(cluster_query):
        daily[row.account_id, row.campaign_id].append(row)
    campaigns, products, clusters = [], [], []
    offers, names = product_labels(db, tenant, managed)
    selected = (account_id, campaign_id)
    keys = facts.keys() | daily.keys()
    if campaign_id and selected not in keys:
        raise HTTPException(404, 'Кампания не найдена')
    settings = attention_rules.read(db, user)
    loaded = defaultdict(list)
    wb_accounts = [key for key, account in managed.items() if account.provider == 'wb']
    for job in db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id.in_(wb_accounts),
        Job.kind == 'ads_clusters', Job.status == 'done', Job.since <= window.until, Job.until >= window.since)):
        loaded[job.account_id].append(job)
    for aid, cid in sorted(keys):
        mode = managed[aid].provider
        store = facts.get((aid, cid), {})
        data = store.get('ads' if mode == 'wb' else 'ozon_ads_daily', [])
        sku_facts = data if mode == 'wb' else store.get('ozon_ads_products', [])
        zone_facts = store.get('ads_zones', [])
        cluster_facts = daily.get((aid, cid), [])
        in_window = [row for row in cluster_facts if row.day >= window.since]
        metadata = (store.get('ozon_ads_campaigns') or [None])[0]
        meta = metadata.raw if metadata else {}
        if not (data or sku_facts or zone_facts or in_window or meta) and selected != (aid, cid):
            continue
        metrics = ad_metrics(data, financial)
        title = meta.get('title') or next((row.raw.get('campaign_name') or row.raw.get('title') for row in data
                                         if row.raw.get('campaign_name') or row.raw.get('title')), f'Кампания {cid}')
        outside = None
        if mode == 'wb' and financial:
            complete = all(coverage(loaded[aid], when, when) for when in {row.day for row in data})
            outside = reconcile(metrics['spend'], in_window, zone_facts, complete)
        campaigns.append({'account_id': aid, 'campaign_id': cid, 'provider': mode, 'title': title,
                          **metrics, 'zones': zones(zone_facts, financial), 'reconciliation': outside,
                          'strategy': meta.get('productAutopilotStrategy'), 'placement': meta.get('placement'),
                          'budget': meta.get('budget') if financial else None,
                          'daily_budget': meta.get('dailyBudget') if financial else None,
                          'weekly_budget': meta.get('weeklyBudget') if financial else None})
        if selected != (aid, cid):
            continue
        listing = store.get('ads_cluster_list', [])
        rates = store.get('ads_cluster_bids', [])
        skus = {row.external_sku for row in [*sku_facts, *zone_facts, *in_window, *listing, *rates]}
        for sku in sorted(skus):
            current = [row for row in sku_facts if row.external_sku == sku]
            minus = next((row.raw['minus'] for row in listing if row.external_sku == sku and 'minus' in row.raw), None)
            products.append({'external_sku': sku, 'title': product_label(offers.get((aid, sku)), names, sku,
                             next((product_names.fact_title(row.raw) for row in current if product_names.fact_title(row.raw)), None)),
                             'clusters': len({row.phrase for row in in_window if row.external_sku == sku}),
                             **ad_metrics(current, financial),
                             'zones': zones([row for row in zone_facts if row.external_sku == sku], financial),
                             'minus': minus if can_see_minus else None})
        # A merged card lists every nm of the campaign; WB returns clusters only for the advertised ones, so those come first.
        products.sort(key=lambda row: (-(row['clusters'] > 0), -(row.get('spend') or 0), -(row.get('clicks') or 0), row['external_sku']))
        if external_sku:
            if external_sku not in skus:
                raise HTTPException(404, 'SKU не найден в кампании')
            by_phrase, weekly = defaultdict(list), defaultdict(list)
            for row in cluster_facts:
                if row.external_sku == external_sku:
                    if row.day >= window.since:
                        by_phrase[row.phrase].append(row)
                    if row.day >= week_start:
                        weekly[row.phrase].append(row)
            states = {key[3]: state for key, state in cluster_states(listing).items() if key[2] == external_sku}
            bids = {row.raw['phrase']: row.amount for row in rates if row.external_sku == external_sku}
            can_see_bids = mode == 'wb' and 'mp_actions.read' in policies
            proposals = pending_bids(db, user, aid, cid, external_sku, financial) if can_see_bids else {}
            clusters = [cluster_metrics(text, by_phrase.get(text, []), weekly.get(text, []), settings, financial,
                                        states.get(text), bids.get(text)) for text in by_phrase.keys() | states.keys() | bids.keys()]
            for item in clusters:
                if item['phrase'] in proposals:
                    item['bid'] = bids.get(item['phrase'])
                    item['bid_proposal'] = proposals[item['phrase']]
            clusters.sort(key=lambda row: (-(row['spend'] or 0), -(row['clicks'] or 0), row['phrase']))
    summary = previous_summary = None
    if provider == 'ozon' and not campaign_id:
        from .reports_v3 import previous_period
        summary = ad_metrics([row for store in facts.values() for row in store.get('ozon_ads_daily', [])], financial)
        if compare and compare != 'none' and (previous := previous_period(window, compare)):
            previous_summary = ozon_summary(db, tenant, managed, previous, financial)
    return {'period': window, 'campaigns': campaigns, 'products': products, 'clusters': clusters,
            'summary': summary, 'previous_summary': previous_summary,
            'ozon_connected': all(performance_credentials()), 'financial': financial}


WORD = re.compile(r'[а-яёa-z0-9]+', re.IGNORECASE)
# Inflectional endings for Russian nouns/adjectives. Longest first; leave at least
# three characters. Latin and mixed model names are compared as written.
ENDINGS = re.compile(r'(иями|ями|ами|ыми|ими|ого|его|ому|ему|ая|яя|ое|ее|ые|ие|ую|юю|ий|ый|ой|ых|их|ым|им|ом|ем|ов|ев|ах|ях|ам|ям|ы|и|а|я|о|е|у|ю|ь|й)$')


def stem(word):
    value = word.casefold().replace('ё', 'е')
    if re.fullmatch('[а-я]+', value):
        match = ENDINGS.search(value)
        if match and match.start() >= 3:
            return value[:match.start()]
    return value


def missing_words(query, card):
    content = {stem(word) for word in WORD.findall(f"{card.get('title') or ''} {card.get('description') or ''}")}
    return list(dict.fromkeys(word for word in WORD.findall(query) if stem(word) not in content))


def cluster_search(db, user, window, account_id=None, sku=None, subject=None, campaign=None, term=None, offset=0, limit=25):
    tenant = user['tenant_id']
    managed = accounts(db, user, ('wb',), account_id)
    policy = permissions(user)
    financial = 'finance.read' in policy
    offers, names = product_labels(db, tenant, managed)
    cards = content_v2.latest_cards(db, tenant)
    daily = defaultdict(list)
    for row in db.scalars(select(Cluster).where(Cluster.tenant_id == tenant, Cluster.account_id.in_(managed),
                                              Cluster.day.between(window.since, window.until))):
        daily[row.account_id, row.campaign_id, row.external_sku, row.phrase].append(row)
    listing, placements = [], []
    campaign_titles = {}
    for row in db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.account_id.in_(managed),
        (Fact.kind == 'ads_cluster_list') | (Fact.kind.in_(('ads', 'ads_zones')) & Fact.day.between(window.since, window.until)))):
        if row.kind == 'ads_cluster_list':
            listing.append(row)
        elif row.kind == 'ads_zones':
            placements.append(row)
        elif title := row.raw.get('campaign_name') or row.raw.get('title'):
            campaign_titles[row.account_id, row.category] = title
    states = cluster_states(listing)
    pairs = (offers.keys() | {key for key in cards if key[0] in managed}
             | {(aid, code) for aid, _, code, _ in daily.keys() | states.keys()}
             | {(row.account_id, row.external_sku) for row in placements})
    if account_id and sku and (account_id, sku) not in pairs:
        raise HTTPException(404, 'SKU не найден в кабинете WB')
    product_info = {}
    for aid, code in sorted(pairs):
        offer = offers.get((aid, code))
        card = cards.get((aid, code), ({}, None))[0]
        product_info[aid, code] = {'account_id': aid, 'external_sku': code,
            'code': card.get('vendorCode') or (offer.article if offer else None),
            'title': product_label(offer, names, code, card.get('title')),
            'subject': card.get('subjectName')}
    selected_pairs = {key for key, product in product_info.items()
                      if (not sku or key[1] == sku) and (not subject or product['subject'] == subject)}
    rows = [{'account_id': aid, 'campaign_id': cid, 'external_sku': code,
             'campaign_title': campaign_titles.get((aid, cid), f'Кампания {cid}'),
             **cluster_metrics(phrase, daily.get((aid, cid, code, phrase), []), (), {}, financial,
                               states.get((aid, cid, code, phrase)), None)}
            for aid, cid, code, phrase in daily.keys() | states.keys() if (aid, code) in selected_pairs]
    rows.sort(key=lambda row: (-(row['orders'] or 0), -(row['clicks'] or 0), -(row['views'] or 0), row['phrase'],
                               row['account_id'], row['external_sku'], row['campaign_id']))
    days = [{'day': row.day, 'avg_position': average_position([row]), 'orders': row.metrics.get('orders')}
            for row in sorted(daily.get((account_id, campaign, sku, term), []), key=lambda row: row.day)]
    card, factory, checks, sku_zones = None, None, {}, []
    if sku and len(selected_pairs) == 1:
        key = next(iter(selected_pairs))
        card = cards.get(key, (None, None))[0]
        offer = offers.get(key)
        if offer and offer.sku_id and {'content.read', 'catalog.read'} & policy:
            factory = '/factory?' + urlencode({'sku': offer.sku_id, 'provider': 'wb'})
        if card is not None:
            for row in rows:
                if row['orders'] or row['clicks']:
                    words = missing_words(row['phrase'], card)
                    if words:
                        checks[row['phrase']] = words
        sku_zones = zones([row for row in placements if (row.account_id, row.external_sku) == key], financial)
    freshness = db.scalar(select(func.max(Stream.last_success_at)).where(Stream.tenant_id == tenant,
        Stream.account_id.in_(managed), Stream.kind == 'ads_clusters'))
    reason = None
    if not rows:
        has_sku_impressions = any(zone['views'] for zone in sku_zones)
        reason = NO_SKU_ADS if sku and not has_sku_impressions else NO_CLUSTERS
    return {'period': window, 'reason': reason, 'last_success': instant(freshness) if freshness else None,
            'products': list(product_info.values()), 'rows': rows[offset:offset+limit], 'total': len(rows), 'days': days,
            'zones': sku_zones, 'card_available': card is not None,
            'card_checks': [{'phrase': phrase, 'missing_words': words} for phrase, words in list(checks.items())[:25]],
            'factory_href': factory, 'financial': financial}


def search_report(db, user, window=None, account_id=None, sku=None, subject=None, term=None, offset=0, limit=100):
    tenant = user['tenant_id']
    managed = accounts(db, user, ('wb',), account_id)
    streams = list(db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id.in_(managed),
                                                 Stream.kind == 'search_queries', Stream.enabled.is_(True))))
    if not streams:
        raise HTTPException(404, 'Источник поисковых запросов недоступен')
    managed = {row.account_id for row in streams}
    last_success = max((instant(row.last_success_at) for row in streams if row.last_success_at), default=None)
    conditions = [Search.tenant_id == tenant, Search.account_id.in_(managed)]
    scope = [*conditions, Search.grain == 'period']
    if window:
        scope.extend((Search.until >= window.since, Search.until <= window.until))
    latest = (select(Search.account_id.label('account_id'), Search.external_sku.label('sku'),
                     func.max(Search.until).label('day')).where(*scope)
              .group_by(Search.account_id, Search.external_sku).subquery())
    candidates = list(db.scalars(select(Search).join(latest, (Search.account_id == latest.c.account_id)
        & (Search.external_sku == latest.c.sku) & (Search.until == latest.c.day)).where(*scope).order_by(
            Search.account_id, Search.external_sku, Search.since, Search.phrase)))
    groups, selected = {}, []
    for row in candidates:
        key = (row.account_id, row.external_sku)
        groups.setdefault(key, row)
        if groups[key].since != row.since:
            continue
        if (not sku or sku == row.external_sku) and (not subject or subject == row.metrics.get('subjectName')):
            selected.append(row)
    if sku and account_id and (account_id, sku) not in groups and not db.scalar(select(Offer.id).where(
            Offer.tenant_id == tenant, Offer.account_id == account_id, Offer.external_sku == sku)):
        raise HTTPException(404, 'SKU не найден в кабинете WB')
    offers, names = product_labels(db, tenant, managed)
    card, factory = None, None
    if sku:
        keys = {key for key in groups if key[1] == sku}
        if len(keys) == 1:
            key = next(iter(keys))
            card = content_v2.latest_cards(db, tenant).get(key, (None, None))[0]
            offer = offers.get(key)
            if offer and offer.sku_id and ('content.read' in permissions(user) or 'catalog.read' in permissions(user)):
                factory = '/factory?' + urlencode({'sku': offer.sku_id, 'provider': 'wb'})
    def rank(row):
        return tuple(-Decimal(row.metrics.get(metric, {}).get('current') or 0) for metric in ('orders', 'frequency'))

    selected.sort(key=rank)
    rows = [{'account_id': row.account_id, 'external_sku': row.external_sku, 'phrase': row.phrase,
             'since': row.since, 'until': row.until, 'week_frequency': row.metrics.get('weekFrequency'),
             'missing_words': missing_words(row.phrase, card) if card is not None else None,
             **{key: row.metrics.get(source) for key, source in SEARCH_METRICS.items()}}
            for row in selected[offset:offset+limit]]
    chart = []
    if sku and term:
        days = select(Search).where(*conditions, Search.external_sku == sku, Search.grain == 'day', Search.phrase_key == digest(term))
        if window:
            days = days.where(Search.since.between(window.since, window.until))
        chart = [{'day': row.since, 'avg_position': row.metrics.get('avgPosition'), 'orders': row.metrics.get('orders')}
                 for row in db.scalars(days.order_by(Search.since.desc()).limit(365))]
        chart.reverse()
    reason = next((search_stream_error(row.kind, row.error) for row in streams if row.error), None)
    return {'enabled': True, 'reason': reason or (SEARCH_EMPTY if not rows else None), 'last_success': last_success,
            'products': [{'account_id': row.account_id, 'external_sku': row.external_sku,
                          'code': row.metrics.get('vendorCode'), 'title': product_label(
                              offers.get((row.account_id, row.external_sku)), names, row.external_sku, row.metrics.get('name')),
                          'subject': row.metrics.get('subjectName')} for row in groups.values()],
            'rows': rows, 'total': len(selected), 'days': chart, 'card_available': card is not None, 'factory_href': factory}
