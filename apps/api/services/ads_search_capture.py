"""Prepare stable capture scopes and atomically publish validated MS3 facts."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import delete, func, select

from ..ads_search_models import MarketplaceAdCluster as Cluster, MarketplaceSearchQuery as Search
from ..connectors import ads_search as contracts
from ..connectors.http import ResponseError
from ..marketplace_work_models import MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceOffer as Offer
from .audit import log

CENT = Decimal('.01')
METRICS = ('frequency', 'medianPosition', 'avgPosition', 'openCard', 'addToCart', 'openToCart',
           'orders', 'cartToOrder', 'visibility')


def number(value, divisor=1):
    if value is None or value == '':
        return None
    try:
        result = Decimal(str(value)) / divisor
        if not result.is_finite() or abs(result) >= Decimal('1e16'):
            raise InvalidOperation
        return result
    except (InvalidOperation, ValueError):
        raise ResponseError('invalid_ads_search_number') from None


def count(value):
    result = number(value)
    if result is None:
        return None
    if result < 0 or result != result.to_integral_value():
        raise ResponseError('invalid_ads_search_count')
    return int(result)


def money(value, divisor=1):
    result = number(value, divisor)
    return result.quantize(CENT) if result is not None else None


def as_text(value):
    return str(value) if value is not None else None


def ident(value):
    result = count(value)
    if not result:
        raise ResponseError('invalid_ads_search_identity')
    return str(result)


def phrase(value):
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        raise ResponseError('invalid_ads_search_phrase')
    return value


def phrases(value):
    if not isinstance(value, list):
        raise ResponseError('invalid_ads_search_phrases')
    return list(dict.fromkeys(phrase(item) for item in value))


def day(value, job):
    stamp = str(value)[:10]
    try:
        result = datetime.strptime(stamp, '%d.%m.%Y').date() if '.' in stamp else date.fromisoformat(stamp)
    except ValueError:
        raise ResponseError('invalid_ads_search_date') from None
    if not job.since <= result <= job.until:
        raise ResponseError('ads_search_date_outside_window')
    return result


def rotate(ids, after):
    if after not in ids:
        return ids
    start = ids.index(after) + 1
    return ids[start:] + ids[:start]


def search_scope(db, job):
    prior = db.scalar(select(Job).where(Job.tenant_id == job.tenant_id, Job.stream_id == job.stream_id,
        Job.status == 'done').order_by(Job.updated_at.desc(), Job.id.desc()).limit(1))
    cursor = prior.result if prior else {}
    revenue = dict(db.execute(select(Fact.external_sku, func.sum(Fact.amount)).where(
        Fact.tenant_id == job.tenant_id, Fact.account_id == job.account_id, Fact.kind == 'sales',
        Fact.category == 'sale', Fact.day.between(job.until - timedelta(days=29), job.until)
    ).group_by(Fact.external_sku)).all())
    offers = db.scalars(select(Offer.external_sku).where(Offer.tenant_id == job.tenant_id,
        Offer.account_id == job.account_id)).all()
    ordered = sorted({sku for sku in offers if sku.isascii() and sku.isdecimal() and int(sku) > 0},
                     key=lambda sku: (-(revenue.get(sku) or 0), int(sku)))
    batch = rotate(ordered, cursor.get('last_sku'))[:50]
    saved = {}
    for sku, text, _ in db.execute(select(Search.external_sku, Search.phrase, Search.until).where(
        Search.tenant_id == job.tenant_id, Search.account_id == job.account_id, Search.grain == 'period',
        Search.until >= job.until - timedelta(days=30)
    ).order_by(Search.until.desc(), Search.phrase)):
        saved.setdefault(sku, [])
        if len(saved[sku]) < 30 and text not in saved[sku]:
            saved[sku].append(text)
    eligible = set(batch) | saved.keys()
    focus = next((sku for sku in rotate(ordered, cursor.get('last_order_sku')) if sku in eligible), None)
    return {'ids': list(map(int, batch)), 'focus': int(focus) if focus else None,
            'texts': saved.get(focus, []), 'prior_order_sku': cursor.get('last_order_sku')}


def prepare(db, job):
    """Freeze source identities before the first request so paging survives retries."""
    kind = job.kind
    if kind == 'ozon_ads_campaigns':
        return {'page': 1}
    if kind == 'search_queries':
        return search_scope(db, job)
    query = select(Fact.category, Fact.external_sku).where(
        Fact.tenant_id == job.tenant_id, Fact.account_id == job.account_id)
    if kind in contracts.OZON_KINDS:
        ids = sorted({int(ad) for ad, _ in db.execute(query.where(Fact.kind == 'ozon_ads_campaigns'))})
    else:
        start = job.since if kind in ('ads_zones', 'ads_clusters') else job.until - timedelta(days=30)
        pairs = {(int(ad), int(sku)) for ad, sku in db.execute(query.where(
            Fact.kind.in_(('ads', 'ads_zones')), Fact.day.between(start, job.until)).distinct())
            if ad.isascii() and ad.isdecimal() and sku.isascii() and sku.isdecimal()}
        ids = sorted({ad for ad, _ in pairs}) if kind == 'ads_zones' else [list(pair) for pair in sorted(pairs)]
        if kind == 'ads_zones':
            # WB's campaign discovery also returns campaigns with no v3 SKU rows.
            listing = db.scalar(select(Job).where(Job.tenant_id == job.tenant_id, Job.account_id == job.account_id,
                Job.kind == 'ads', Job.status == 'done', Job.since <= job.until, Job.until >= job.since)
                .order_by(Job.updated_at.desc()).limit(1))
            if listing:
                ids = sorted(set(ids) | set(listing.checkpoint.get('ids', [])))
    return {'ids': ids, 'offset': 0}


def validate_scope(job):
    if job.kind not in ('ozon_ads_campaigns', 'search_queries') and not job.checkpoint.get('ids'):
        raise ResponseError('ozon_ads_campaigns_required' if job.kind in contracts.OZON_KINDS else 'wb_ads_seed_required')


def capture_clusters(db, job, rows):
    from .marketplace_work import digest

    valid_pairs = {(str(ad), str(sku)) for ad, sku in job.checkpoint['ids']}
    records = {}
    for item in rows:
        campaign, sku = ident(item.get('advertId')), ident(item.get('nmId'))
        if (campaign, sku) not in valid_pairs:
            raise ResponseError('unexpected_ads_search_identity')
        # WB omits dailyStats for a campaign × SKU pair without statistics; that pair simply has no rows.
        for part in (contracts.rows_at(item, 'dailyStats') if item.get('dailyStats') is not None else []):
            when = day(part.get('date'), job)
            stat = part.get('stat')
            if not isinstance(stat, dict):
                raise ResponseError('unexpected_response_schema')
            text = phrase(stat.get('normQuery'))
            key = (campaign, sku, when, text)
            values = {name: count(stat.get(name)) for name in ('views', 'clicks', 'atbs', 'orders', 'shks')}
            values.update({name: as_text(number(stat.get(name))) for name in ('ctr', 'cpm', 'avgPos')})
            values['cpc'] = as_text(money(stat.get('cpc')))
            records[key] = (values, money(stat.get('spend')))
    db.execute(delete(Cluster).where(Cluster.tenant_id == job.tenant_id, Cluster.account_id == job.account_id,
                                    Cluster.day.between(job.since, job.until)))
    for (campaign, sku, when, text), (metrics, spend) in records.items():
        db.add(Cluster(tenant_id=job.tenant_id, account_id=job.account_id, campaign_id=campaign, external_sku=sku,
                       day=when, phrase_key=digest(text), phrase=text, spend=spend, metrics=metrics, job_id=job.id))
    return len(records)


def capture_search(db, job, rows):
    from .marketplace_work import digest

    batch = list(map(str, job.checkpoint['ids']))
    focus = str(job.checkpoint.get('order_sku') or '')
    ordered_terms = job.checkpoint.get('order_texts', [])
    conditions = (Search.tenant_id == job.tenant_id, Search.account_id == job.account_id)
    records = {}
    for row in rows:
        sku, text = ident(row.get('nmId')), phrase(row.get('text'))
        grain = row.get('grain')
        if grain == 'day' and sku == focus and text in ordered_terms:
            start = end = day(row.get('dt'), job)
            metrics = {name: count(row.get(name)) for name in ('frequency', 'avgPosition', 'orders')}
        elif grain == 'period' and sku in batch:
            start, end = job.since, job.until
            metrics = {name: {key: as_text(number(raw.get(key))) for key in ('current', 'dynamics', 'percentile')
                               if raw.get(key) is not None}
                       for name in METRICS if isinstance(raw := row.get(name), dict)}
            metrics.update(weekFrequency=count(row.get('weekFrequency')), subjectName=row.get('subjectName'),
                           vendorCode=row.get('vendorCode'), name=row.get('name'))
        else:
            raise ResponseError('unexpected_ads_search_identity')
        records[sku, grain, start, end, text] = metrics
    db.execute(delete(Search).where(*conditions, Search.grain == 'period', Search.external_sku.in_(batch),
                                    Search.since == job.since, Search.until == job.until))
    if focus:
        db.execute(delete(Search).where(*conditions, Search.grain == 'day', Search.external_sku == focus,
                                       Search.since.between(job.since, job.until),
                                       Search.phrase_key.in_([digest(term) for term in ordered_terms])))
    for (sku, grain, start, end, text), metrics in records.items():
        db.add(Search(tenant_id=job.tenant_id, account_id=job.account_id, external_sku=sku,
                      grain=grain, since=start, until=end, phrase_key=digest(text), phrase=text, metrics=metrics, job_id=job.id))
    job.result = {'last_sku': batch[-1] if batch else None,
                  'last_order_sku': str(job.checkpoint.get('focus') or '') or job.checkpoint.get('prior_order_sku')}
    return len(records)


def fact_rows(job, rows):
    kind = job.kind
    for row in rows:
        if kind == 'ads_zones':
            ad, sku = ident(row.get('advertId')), ident(row.get('nmId'))
            placement, conversion = row.get('placement'), row.get('conversionType')
            if placement not in ('search', 'recommendation') or conversion not in ('direct', 'multicard', 'associated'):
                raise ResponseError('unknown_ad_placement')
            raw = {**row, 'sumPrice': as_text(money(row.get('sumPrice')))}
            spend = money(row.get('sum')) if conversion == 'direct' else None
            yield (ad, sku, day(row.get('date'), job), placement, conversion), spend, count(row.get('orders')), raw
        elif kind == 'ads_cluster_list':
            if row.get('section') == 'minus':
                ad, sku = ident(row.get('advert_id')), ident(row.get('nm_id'))
                raw = {'minus': phrases(row.get('norm_queries'))}
            else:
                ad, sku = ident(row.get('advertId')), ident(row.get('nmId'))
                groups = row.get('normQueries')
                if not isinstance(groups, dict):
                    raise ResponseError('unexpected_response_schema')
                raw = {group: phrases(groups.get(group)) for group in ('active', 'excluded', 'archived')}
            yield (ad, sku, job.until, row['section']), None, None, raw
        elif kind == 'ads_cluster_bids':
            ad, sku = ident(row.get('advert_id')), ident(row.get('nm_id'))
            text = phrase(row.get('norm_query'))
            value = money(row['bid_kopecks'], 100) if row.get('bid_kopecks') is not None else money(row.get('bid'))
            yield (ad, sku, job.until, text), value, None, {'phrase': text, 'currency': row.get('currency')}
        elif kind == 'ozon_ads_campaigns':
            ad = ident(row.get('id'))
            raw = {**row, **{key: as_text(money(row.get(key), 1_000_000)) for key in ('budget', 'dailyBudget', 'weeklyBudget')}}
            yield (ad, '', job.until), None, None, raw
        else:
            ad = ident(row.get('campaignId') or row.get('id'))
            sku = ident(row.get('sku')) if kind == 'ozon_ads_products' else ''
            raw = {**row, 'views': count(row.get('views')), 'clicks': count(row.get('clicks')),
                   'sales': as_text(money(row.get('sales', row.get('ordersMoney'))))}
            yield (ad, sku, day(row.get('date'), job)), money(row.get('expense', row.get('moneySpent'))), count(row.get('orders')), raw


def capture_facts(db, job, rows):
    from .marketplace_work import digest, save_fact

    records = {key: (amount, quantity, raw) for key, amount, quantity, raw in fact_rows(job, rows)}
    query = delete(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == job.account_id, Fact.kind == job.kind)
    if job.kind in ('ads_zones', 'ozon_ads_daily', 'ozon_ads_products'):
        allowed = set(map(str, job.checkpoint['ids']))
        if any(key[0] not in allowed for key in records):
            raise ResponseError('unexpected_ads_search_identity')
        query = query.where(Fact.day.between(job.since, job.until))
    elif job.kind.startswith('ads_cluster'):
        allowed = {(str(ad), str(sku)) for ad, sku in job.checkpoint['ids']}
        if any(key[:2] not in allowed for key in records):
            raise ResponseError('unexpected_ads_search_identity')
    db.execute(query)
    for (ad, sku, when, *parts), (amount, quantity, raw) in records.items():
        save_fact(db, job, digest([ad, sku, str(when), *parts]), sku, when, ad, amount, quantity, raw)
    return len(records)


def capture(db, job, rows):
    validate_scope(job)
    adapter = {'ads_clusters': capture_clusters, 'search_queries': capture_search}.get(job.kind, capture_facts)
    rows_saved = adapter(db, job, rows)
    job.result = {**job.result, 'rows': rows_saved}
    log(db, {'id': 'system:marketplace', 'tenant_id': job.tenant_id}, 'marketplace.ads_search_captured',
        {'job_id': job.id, 'kind': job.kind, 'rows': rows_saved})
