"""Local, read-only marketplace analytics. Missing evidence is never a zero.

Current stock/price facts remain compatible with existing callers. Historical
observations start at deployment and are written in the capture transaction.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from ..models import SKU, now
from ..marketplace_work_models import (
    MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job,
    MarketplaceOffer as Offer, MarketplaceSnapshot as Snapshot, MarketplaceStream as Stream,
)
from .marketplace_work import coverage
from .money_v2 import PROVIDERS, GROUPS
from .offer_units import confirmed_factor
from . import product_names
from .marketplace_analytics_rules import aggregate, build_views, PARAMS, PARAMS_VERSION

ZERO = Decimal(0)
SNAPSHOT_KINDS = ('stocks', 'prices')
TITLES = {'orders': 'Заказы', 'sales': 'Реализация', 'finance': 'Услуги', 'stocks': 'Запас',
          'prices': 'Цены', 'quality': 'Качество данных', 'funnel': 'Ключевые показатели',
          'payments': 'Платежи', 'ads': 'Продвижение', 'promos': 'Акции',
          'reviews': 'Отзывы', 'questions': 'Вопросы'}


def save_snapshot(db, job):
    if db.scalar(select(Snapshot.id).where(Snapshot.tenant_id == job.tenant_id, Snapshot.job_id == job.id)):
        return
    facts = list(db.scalars(select(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == job.account_id,
                                             Fact.kind.in_((job.kind, 'price_benchmarks') if job.kind == 'prices' else (job.kind,)))))
    offers = list(db.scalars(select(Offer.external_sku).where(Offer.tenant_id == job.tenant_id, Offer.account_id == job.account_id)))
    db.add(Snapshot(tenant_id=job.tenant_id, account_id=job.account_id, job_id=job.id, kind=job.kind, captured_at=now(),
        payload={'result': job.result, 'offers': job.result.get('observed_offers', offers), 'rows': [
            {'sku': f.external_sku, 'kind': f.kind, 'category': f.category, 'quantity': f.quantity,
             'amount': str(f.amount) if f.amount is not None else None, 'warehouse': f.warehouse,
             'model': f.raw.get('_model'), 'campaign': f.raw.get('_campaign_id')} for f in facts]}))


def dimensions(raw):
    return str(raw.get('campaignId') or raw.get('_campaign_id') or ''), raw.get('programType') or raw.get('_model') or ''


def matches(raw, warehouse=None, campaign=None, model=None, *, kind=None):
    shop, placement = dimensions(raw)
    # FBS warehouses belong to the business; attributing them to the first
    # campaign used for discovery would multiply the same stock between shops.
    return (not campaign or shop == campaign and not (kind == 'stocks' and placement == 'FBS')) and (
        not model or placement == model) and (not warehouse or str(raw.get('_warehouse_id')) == warehouse)


def day_status(jobs, when, *, campaign=None, model=None, available_scopes=None):
    relevant = [j for j in jobs if j.since <= when <= j.until and j.status == 'done']
    if not campaign and not model and coverage(relevant, when, when):
        return 'complete'
    scopes, expected = set(), set()
    for job in relevant:
        shops = [s for s in job.checkpoint.get('campaigns', []) if
                 (not campaign or str(s['id']) == campaign) and (not model or s['model'] == model)]
        expected.update(str(s['id']) for s in shops)
        if job.result.get('coverage_scope') != 'partial':
            scopes.update(str(s['id']) for s in shops)
        loaded = (available_scopes or {}).get(job.id, job.result.get('available_scopes', []))
        scopes.update(str(s[0]) for s in loaded if s[1] == when.strftime('%Y-%m'))
    if expected and expected <= scopes:
        return 'complete'
    if scopes & expected:
        return 'partial'
    return 'unknown'


def report(db, user, kind, since, until, provider='all', *, campaign=None, model=None, warehouse=None, aggregation='WEEK'):
    tenant = user['tenant_id']
    source_provider = 'ym' if kind in ('funnel','payments','ads','promos','reviews','questions') else provider
    accounts = list(db.scalars(select(Account).where(Account.tenant_id == tenant,
        *([] if source_provider == 'all' else [Account.provider == source_provider])).order_by(Account.provider, Account.id)))
    ids = [a.id for a in accounts]
    jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id.in_(ids),
        Job.kind == kind).order_by(Job.updated_at.desc(), Job.id.desc())))
    streams = {s.account_id: s for s in db.scalars(select(Stream).where(Stream.tenant_id == tenant,
        Stream.account_id.in_(ids), Stream.kind == kind))}
    offers = list(db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.account_id.in_(ids)).order_by(Offer.name, Offer.external_sku)))
    products = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_([o.sku_id for o in offers if o.sku_id])))}
    offer_map = {(o.account_id, o.external_sku): o for o in offers}
    account_map = {a.id: a for a in accounts}
    # Older captures already retained monthly report markers in immutable
    # pages. Read that evidence without rewriting the jobs or fabricating a
    # complete month from the mere presence of a sale on one day.
    legacy_jobs = [j.id for j in jobs if kind == 'sales' and account_map[j.account_id].provider == 'ym'
        and j.status == 'done' and j.result.get('coverage_scope') == 'partial' and 'available_scopes' not in j.result
        and j.since <= until and j.until >= since]
    legacy_scopes = defaultdict(set)
    if legacy_jobs:
        from ..marketplace_work_models import MarketplacePage as Page
        for identity, payload in db.execute(select(Page.job_id, Page.payload).where(Page.tenant_id == tenant, Page.job_id.in_(legacy_jobs))):
            for raw in payload:
                if raw.get('_sheet') in ('report_available','delivered','returned') and raw.get('_campaign_id') and raw.get('_report_month'):
                    legacy_scopes[identity].add((str(raw['_campaign_id']), raw['_report_month']))
    snapshot_kind = kind in SNAPSHOT_KINDS
    facts = list(db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.account_id.in_(ids),
        Fact.kind.in_((kind, 'price_benchmarks') if kind == 'prices' else (kind,)),
        *([] if snapshot_kind or kind in ('payments','promos') else [Fact.day >= since, Fact.day <= until])).order_by(Fact.day, Fact.id)))
    facts = [f for f in facts if matches(f.raw, warehouse, campaign, model, kind=kind)]
    sources, days = [], {}
    from ..connectors.marketplace_work import CONTRACTS
    for account in accounts:
        own = [j for j in jobs if j.account_id == account.id]
        done = [j for j in own if j.status == 'done']
        stream = streams.get(account.id)
        latest = done[0] if done else None
        statuses = {}
        cursor = since
        while cursor <= until:
            statuses[str(cursor)] = day_status(done, cursor, campaign=campaign, model=model, available_scopes=legacy_scopes)
            cursor += timedelta(days=1)
        days[account.id] = statuses
        complete = bool(latest) and latest.result.get('coverage_scope') != 'partial' if snapshot_kind or kind in ('funnel','promos') else bool(statuses) and all(s == 'complete' for s in statuses.values())
        supported = (account.provider, kind) in CONTRACTS
        state = 'complete' if complete else 'partial' if latest or any(f.account_id == account.id for f in facts) else 'unloaded' if supported else 'unavailable'
        reason = stream.error if stream and stream.error else None
        if not reason and not supported:
            reason = 'Источник ещё не подключён; данные появятся после проверки доступа и успешной загрузки.'
        if not reason and state == 'unloaded':
            reason = 'Успешная загрузка источника ещё не выполнена.'
        if not reason and state == 'partial':
            reason = 'Получена только часть периода. Отсутствие отчёта не подтверждает отсутствие операций.'
        sources.append({'account_id': account.id, 'provider': account.provider, 'name': PROVIDERS[account.provider],
            'account_label': account.label,
            'status': state, 'complete': complete, 'reason': reason, 'updated_at': stream.last_success_at if stream else None,
            'period': {'since': str(latest.since), 'until': str(latest.until)} if latest else None,
            'available_periods': [{'since': d, 'until': d, 'status': s} for d, s in statuses.items() if s != 'unknown'],
            'missing_reports': latest.result.get('missing_reports', []) if latest else []})

    def metric(key, label, value, unit='number'):
        return {'key': key, 'label': label, 'value': str(value) if isinstance(value, Decimal) else value, 'unit': unit}

    def name_for(offer, external, raw=None):
        sku = products.get(offer.sku_id) if offer else None
        return product_names.display(sku.name if sku else None, offer.name if offer else None,
                                     product_names.fact_title(raw or {}), external)

    def head(f):
        offer = offer_map.get((f.account_id, f.external_sku))
        return {'id': f.id, 'day': str(f.day), 'offer_id': f.external_sku, 'name': name_for(offer, f.external_sku, f.raw),
                'provider': account_map[f.account_id].provider, 'account_id': f.account_id,
                'sku_id': offer.sku_id if offer else None, 'unit_confirmed': confirmed_factor(offer) is not None}

    metrics, rows, columns, lines, series, groups, weekly = [], [], [], [], [], [], []
    totals, daily = defaultdict(lambda: ZERO), defaultdict(lambda: defaultdict(lambda: ZERO))
    any_known = bool(facts) or bool(sources) and all(s['complete'] for s in sources)
    if kind == 'payments':
        from .yandex_market import day as parsed_day
        any_known = any(since <= f.day <= until or f.raw.get('bankOrderDate') and since <= parsed_day(f.raw['bankOrderDate']) <= until for f in facts) or bool(sources) and all(s['complete'] for s in sources)
    if kind in ('orders', 'sales', 'finance'):
        order_sets, top = defaultdict(set), defaultdict(lambda: {'units': 0, 'cancelled_units': 0})
        for f in facts:
            row = head(f)
            if kind == 'orders':
                cancelled = f.category == 'cancelled'
                key = 'cancelled_units' if cancelled else 'units'
                quantity = abs(f.quantity or 0)
                order_id = str(f.raw.get('campaignId', ''))+':'+str(f.raw.get('orderId') or f.raw.get('posting_number') or f.raw.get('gNumber') or f.source_id)
                order_sets[str(f.day), 'cancelled_orders' if cancelled else 'orders'].add((f.account_id, order_id))
                daily[str(f.day)][key] += quantity; totals[key] += quantity
                top[f.account_id, f.external_sku][key] += quantity
                row.update(quantity=quantity, status='Отмена' if cancelled else 'Заказ', order_id=order_id)
            elif kind == 'sales':
                returned = f.category == 'return'
                value, quantity = abs(f.amount or ZERO), abs(f.quantity or 0)
                key, qkey = ('returns_amount', 'returns') if returned else ('sales_amount', 'units')
                totals[key] += value; totals[qkey] += quantity; daily[str(f.day)][key] += value
                row.update(quantity=quantity, amount=str(value), status='Возврат' if returned else 'Продажа')
            else:
                value = -(f.amount or ZERO)
                parts = [(f.external_sku, f.category, -value)]
                if account_map[f.account_id].provider != 'ym':
                    from .money_v2 import ozon_operations, wb_operations
                    _, parts, _ = (ozon_operations if account_map[f.account_id].provider == 'ozon' else wb_operations)(f.raw)
                value = -sum((v for _, g, v in parts if g != 'revenue'), ZERO)
                for _, group, amount in parts:
                    if group != 'revenue':
                        totals[group] -= amount; daily[str(f.day)][group] -= amount
                totals['cost'] += value; daily[str(f.day)]['cost'] += value
                row.update(amount=str(value), status=GROUPS.get(f.category, f.category), service=f.raw.get('serviceName') or f.raw.get('_sheet') or f.category)
            rows.append(row)
        if kind == 'orders':
            for (d, key), values in order_sets.items():
                daily[d][key] = len(values)
            totals['orders'] = len(set().union(*(v for (d, key), v in order_sets.items() if key == 'orders')))
            totals['cancelled_orders'] = len(set().union(*(v for (d, key), v in order_sets.items() if key == 'cancelled_orders')))
            definitions = [('orders', 'Заказы'), ('units', 'Заказано, ед.'), ('cancelled_orders', 'Отменённые заказы'), ('cancelled_units', 'Отменено, ед.')]
            lines = [{'key': k, 'label': l, 'unit': 'number'} for k, l in definitions if k in ('orders', 'units', 'cancelled_units')]
            metrics = [metric(k, l, int(totals[k]) if any_known else None) for k, l in definitions]
            groups = [{'key': a+':'+s, 'label': name_for(offer_map.get((a, s)), s), **v} for (a, s), v in sorted(top.items(), key=lambda x: -x[1]['units'])[:25]]
        elif kind == 'sales':
            definitions = [('sales_amount', 'Продажи'), ('returns_amount', 'Возвраты'), ('net', 'Продажи минус возвраты')]
            totals['net'] = totals['sales_amount']-totals['returns_amount']
            metrics = [metric(k, l, totals[k] if any_known else None, 'money') for k, l in definitions]
            metrics += [metric('units', 'Продано, ед.', int(totals['units']) if any_known else None), metric('returns', 'Возвращено, ед.', int(totals['returns']) if any_known else None)]
            lines = [{'key': k, 'label': l, 'unit': 'money'} for k, l in definitions[:2]]
        else:
            metrics = [metric('cost', 'Услуги с учётом корректировок', totals['cost'] if any_known else None, 'money')]
            groups = [{'key': k, 'label': GROUPS.get(k, k), 'amount': str(v)} for k, v in totals.items() if k != 'cost']
            lines = [{'key': 'cost', 'label': 'Стоимость услуг', 'unit': 'money'}]
        cursor = since
        while cursor <= until:
            d = str(cursor)
            known = bool(accounts) and all(days[a.id][d] != 'unknown' for a in accounts)
            observed = any(f.day == cursor for f in facts)
            complete = bool(accounts) and all(days[a.id][d] == 'complete' for a in accounts)
            values = {l['key']: str(daily[d][l['key']]) if known or observed else None for l in lines}
            series.append({'date': d, 'complete': complete, 'values': values})
            cursor += timedelta(days=1)
        if kind == 'finance':
            weeks = {}
            for point in series:
                from datetime import date
                d = date.fromisoformat(point['date']); week = str(d-timedelta(days=d.weekday()))
                bucket = weeks.setdefault(week, {'date': week, 'amount': ZERO, 'complete': True, 'known': False})
                bucket['complete'] &= point['complete']
                value = point['values']['cost']
                if value is not None: bucket['amount'] += Decimal(value); bucket['known'] = True
            weekly = [{'date': w['date'], 'amount': str(w['amount']) if w['known'] else None, 'complete': w['complete']} for w in weeks.values()]
        columns = [{'key': 'day', 'label': 'Дата'}, {'key': 'name', 'label': 'Товар'}, {'key': 'status', 'label': 'Операция'},
                   {'key': 'quantity', 'label': 'Единицы'}] if kind != 'finance' else [{'key': 'day', 'label': 'Дата услуги'}, {'key': 'service', 'label': 'Услуга'}, {'key': 'name', 'label': 'Товар'}]
        if kind != 'orders': columns.append({'key': 'amount', 'label': 'Сумма', 'unit': 'money'})
    elif kind == 'stocks':
        stock = {}
        for f in facts:
            model_value = f.raw.get('_model') or ''
            warehouse_value = str(f.raw.get('_warehouse_id') or f.warehouse or '')
            item = stock.setdefault((f.account_id, f.external_sku, warehouse_value, model_value),
                {**head(f), 'warehouse': warehouse_value, 'model': model_value, 'available': None, 'reserve': None, 'fit': None})
            if f.category in ('quantity', 'available_stock_count'): item['available'] = f.quantity
            if f.category in ('ym_freeze', 'reserved_stock_count'): item['reserve'] = f.quantity
            if f.category == 'ym_fit': item['fit'] = f.quantity
        rows = list(stock.values())
        for item in rows:
            item['conflict'] = item['fit'] is not None and item['reserve'] is not None and item['reserve'] > item['fit']
            item['status'] = 'Резерв превышает годный запас' if item['conflict'] else 'Доступность неизвестна' if item['available'] is None else 'Подтверждено'
        metrics = [metric('available', 'Подтверждённый доступный запас, ед.', sum(r['available'] or 0 for r in rows) if any_known else None),
                   metric('reserve', 'Известный резерв, ед.', sum(r['reserve'] or 0 for r in rows) if any(r['reserve'] is not None for r in rows) else None),
                   metric('unknown', 'Строк с неизвестной доступностью', sum(r['available'] is None for r in rows) if any_known else None),
                   metric('conflicts', 'Противоречия', sum(r['conflict'] for r in rows) if any_known else None)]
        columns = [{'key': k, 'label': l} for k, l in [('name', 'Товар'), ('model', 'Модель'), ('warehouse', 'Склад'), ('available', 'Доступно, ед.'), ('reserve', 'Резерв, ед.'), ('status', 'Достоверность')]]
        lines = [{'key': 'available', 'label': 'Доступно, ед.', 'unit': 'number'}]
    elif kind == 'prices':
        current = {(f.account_id, f.external_sku): f for f in facts if f.kind == 'prices'}
        benchmarks = {(f.account_id, f.external_sku): f for f in facts if f.kind == 'price_benchmarks'}
        loaded = {s['account_id'] for s in sources if s['complete']}
        absent, checked = {}, set()
        for job in jobs:
            if job.status != 'done' or job.account_id in checked: continue
            checked.add(job.account_id)
            missing = job.result.get('without_price_offers')
            if missing is None and account_map[job.account_id].provider == 'ym':
                # Earlier successful jobs already contain explicit missing
                # prices in their immutable source pages, without any guess.
                from ..marketplace_work_models import MarketplacePage as Page
                missing = [r['offerId'] for payload in db.scalars(select(Page.payload).where(Page.tenant_id == tenant, Page.job_id == job.id))
                           for r in payload if r.get('offerId') and r.get('_sheet') != 'price_recommendation' and (r.get('price') or {}).get('value') is None]
            absent[job.account_id] = set(missing or [])
        for offer in offers:
            f, benchmark = current.get((offer.account_id, offer.external_sku)), benchmarks.get((offer.account_id, offer.external_sku))
            recommendation = (benchmark.raw.get('recommendation') or {}) if benchmark else {}
            thresholds = recommendation.get('competitivenessThresholds') or {}
            references = '; '.join(k+': '+str(v['value'])+' ₽' for k, v in thresholds.items() if v and v.get('value') is not None)
            rows.append({'id': f.id if f else benchmark.id if benchmark else None, 'name': name_for(offer, offer.external_sku),
                'offer_id': offer.external_sku, 'sku_id': offer.sku_id, 'provider': account_map[offer.account_id].provider,
                'amount': str(f.amount) if f and f.amount is not None else None, 'reference': references or None,
                'status': 'Установлена' if f else 'Цена отсутствует' if offer.external_sku in absent.get(offer.account_id, set()) else 'Не загружена'})
        metrics = [metric('priced', 'Товаров с ценой', len(current) if any_known else None),
                   metric('without_price', 'Без установленной цены', sum(r['status'] == 'Цена отсутствует' for r in rows) if any_known else None),
                   metric('benchmarks', 'Товаров с ориентирами Маркета', sum(bool(r['reference']) for r in rows) if any_known else None)]
        columns = [{'key': 'name', 'label': 'Товар'}, {'key': 'amount', 'label': 'Цена продавца', 'unit': 'money'}, {'key': 'reference', 'label': 'Ориентиры Маркета'}, {'key': 'status', 'label': 'Состояние'}]
        lines = [{'key': 'priced', 'label': 'С ценой', 'unit': 'number'}, {'key': 'without_price', 'label': 'Без цены', 'unit': 'number'}]
    elif kind == 'quality':
        for offer in offers:
            sku = products.get(offer.sku_id)
            rows.append({'name': name_for(offer, offer.external_sku), 'offer_id': offer.external_sku,
                'sku_id': offer.sku_id, 'provider': account_map[offer.account_id].provider,
                'mapping': 'Подтверждено' if sku else 'Не сопоставлен', 'cost': 'Указана' if sku and sku.cost is not None and sku.cost > 0 else 'Отсутствует',
                'packaging': 'Подтверждено' if confirmed_factor(offer) is not None else 'Требует проверки'})
        metrics = [metric('unmapped', 'Не сопоставлено', sum(r['mapping'] == 'Не сопоставлен' for r in rows)),
                   metric('cost_missing', 'Без себестоимости', sum(r['cost'] == 'Отсутствует' for r in rows)),
                   metric('units_unconfirmed', 'Упаковка требует проверки', sum(r['packaging'] != 'Подтверждено' for r in rows))]
        columns = [{'key': k, 'label': l} for k, l in [('name', 'Товар'), ('mapping', 'Сопоставление'), ('cost', 'Себестоимость'), ('packaging', 'Упаковка')]]
        missing = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id.in_(ids), Job.status == 'done', Job.kind.in_(('orders','sales','finance'))).order_by(Job.updated_at.desc())))
        latest = {}
        for job in missing: latest.setdefault((job.account_id, job.kind), job)
        metrics.append(metric('reports_missing', 'Источников без полного отчёта', sum(
            not coverage([j for j in missing if j.account_id == a.id and j.kind == k], since, until)
            for a in accounts for k in ('orders','sales','finance'))))
        sources = []
    else:
        from .yandex_analytics import read_model
        view = read_model(db, user, kind, facts, since, until, aggregation, head, metric, any_known)
        metrics, rows, columns, lines, series, groups = (view[k] for k in ('metrics','rows','columns','lines','series','groups'))
        if kind in ('payments','reviews','questions'):
            observed = {p['date']: p for p in series}
            series, cursor = [], since
            while cursor <= until:
                d = str(cursor)
                known = bool(accounts) and all(days[a.id][d] == 'complete' for a in accounts)
                series.append({'date': d, 'complete': known, 'values': observed[d]['values'] if d in observed else
                    {line['key']: '0' if known else None for line in lines}})
                cursor += timedelta(days=1)

    history_started_at = None
    if snapshot_kind:
        from datetime import datetime, time
        from zoneinfo import ZoneInfo
        scope = (Snapshot.tenant_id == tenant, Snapshot.account_id.in_(ids), Snapshot.kind == kind)
        history_started_at = db.scalar(select(func.min(Snapshot.captured_at)).where(*scope))
        observations = list(db.scalars(select(Snapshot).where(*scope,
            Snapshot.captured_at >= datetime.combine(since, time(), ZoneInfo('Europe/Moscow')).astimezone(ZoneInfo('UTC')),
            Snapshot.captured_at < datetime.combine(until+timedelta(days=1), time(), ZoneInfo('Europe/Moscow')).astimezone(ZoneInfo('UTC'))).order_by(Snapshot.captured_at, Snapshot.id)))
        for observation in observations:
            d = observation.captured_at.replace(tzinfo=observation.captured_at.tzinfo or ZoneInfo('UTC')).astimezone(ZoneInfo('Europe/Moscow')).date()
            if not since <= d <= until: continue
            values = observation.payload['rows']
            if kind == 'stocks':
                values = [r for r in values if (not model or r['model'] == model) and (not warehouse or (r['warehouse'] or '').endswith(' · '+warehouse) or r['warehouse'] == warehouse)]
                available = [r for r in values if r['category'] in ('quantity', 'available_stock_count')]
                point = {'available': sum(r['quantity'] or 0 for r in available) if available or not values else None}
            else:
                priced = sum(r['kind'] == 'prices' and r['amount'] is not None for r in values)
                point = {'priced': priced, 'without_price': max(0, len(observation.payload['offers'])-priced)}
            series.append({'date': observation.captured_at.replace(tzinfo=observation.captured_at.tzinfo or ZoneInfo('UTC')).isoformat(), 'account_id': observation.account_id, 'provider': account_map[observation.account_id].provider, 'complete': True, 'values': point})
        if history_started_at:
            from .marketplace_work import instant
            for job in jobs:
                at = instant(job.updated_at)
                if job.error and job.status in ('failed','retry') and at >= instant(history_started_at) and since <= at.astimezone(ZoneInfo('Europe/Moscow')).date() <= until:
                    series.append({'date': at.isoformat(), 'account_id': job.account_id, 'provider': account_map[job.account_id].provider,
                        'complete': False, 'values': {line['key']: None for line in lines}})
            series.sort(key=lambda p: p['date'])
    shops = {str(s['id']): s for j in jobs for s in j.checkpoint.get('campaigns', [])}
    warehouses = sorted({str(f.raw['_warehouse_id']) for f in facts if f.raw.get('_warehouse_id')})
    return {'kind': kind, 'title': TITLES[kind], 'provider': provider, 'since': str(since), 'until': str(until),
            'complete': bool(rows) if kind == 'quality' else bool(sources) and all(s['complete'] for s in sources), 'sources': sources,
            'metrics': metrics, 'series': series, 'lines': lines, 'rows': rows, 'columns': columns, 'groups': groups, 'weekly': weekly,
            'history_started_at': history_started_at, 'unit': 'marketplace_unit', 'external_writes': 0,
            'filters': {'shops': list(shops.values()) if provider == 'ym' and kind in ('orders', 'sales') else [],
                        'models': ['FBS', 'FBY'] if provider == 'ym' and kind in ('orders', 'sales', 'stocks') and accounts else [],
                        'warehouses': warehouses if provider == 'ym' and kind == 'stocks' else []},
            'scope_note': 'Данные бизнес-кабинета; по магазинам и моделям не распределяются.' if kind in ('prices', 'finance') else
                          'Остатки FBS общие для бизнес-кабинета; фильтр магазина не применяется.' if kind == 'stocks' else None}


# Team View lives alongside the existing marketplace evidence reports above.
SOURCE_LABELS = {'wb': 'WB', 'ozon': 'Ozon'}


def analytics_access(user, permission, *, write=False):
    from fastapi import HTTPException
    from ..security import permissions
    from .calculation_center import whole_workspace
    rights = permissions(user)
    if permission not in rights or (write and user.get('demo')):
        raise HTTPException(403, 'Недостаточно прав на аналитику площадок')
    whole_workspace(user)


def analytics_views(provider):
    from .marketplace_analytics_columns import VIEWS
    return {key: label for key, label in VIEWS.items()
            if key != 'reconciliation' and (key != 'scenarios' or provider == 'ozon')}


def analytics_source(user, source):
    from fastapi import HTTPException
    analytics_access(user, 'marketplace_reports.read')
    parts = source.split(':')
    if len(parts) != 3 or parts[1] not in SOURCE_LABELS or parts[2] not in analytics_views(parts[1]):
        raise HTTPException(422, 'Неизвестный отчёт площадки')
    return parts[1], parts[2]


def analytics_catalog(db, user, source):
    from .marketplace_analytics_columns import columns, column, METRICS
    provider, view = analytics_source(user, source)
    specs = columns(provider, view)
    if view in ('dashboard', 'scenarios'):
        keys = (
            ('revenue_7d', 'revenue_30d', 'sales_7d', 'sales_30d', 'active_sku', 'new_sku', 'urgent',
             'soon', 'overstock', 'dormant', 'stop_buy', 'manual', 'sku_count') if view == 'dashboard' else
            ('revenue_30d', 'observed_oos_impact', 'modeled_oos_recovery', 'modeled_lost_units',
             'no_oos_revenue', 'observed_price_impact', 'modeled_price_upside', 'modeled_extra_units',
             'healthy_revenue', 'healthy_count', 'healthy_share', 'healthy_average', 'capital_at_risk',
             'capital_share', 'potential_revenue', 'potential_upside'))
        specs = [column(provider, key, METRICS.get(key)) for key in keys]
    specs.append(column(provider, 'snapshot_date', 'Дата данных'))
    metrics, dims = [], []
    for c in specs:
        key, kind = c['key'], c['kind']
        if kind in ('text', 'date'):
            if key not in {d['key'] for d in dims}:
                dims.append(dict(key=key, name=c['label']))
        else:
            aggregate = analytics_operator(key, kind)
            metrics.append(dict(key=key, name=c['label'], formula=aggregate, source=source,
                                unit='₽' if kind == 'money' else '%' if kind == 'percent' else 'число',
                                higher_is_better=None, description='Вычисляется по последнему снимку в выбранном периоде.'))
    return dict(source=source, metrics=metrics, dimensions=dims)


def analytics_operator(key, kind):
    nonadditive = ('price', 'avg_', 'cv_', 'std', 'days_to', 'days_until', 'priority_rank', 'trend', 'in_stock_ratio',
                   'confidence', 'revenue_share', 'cumulative_share', 'cum_share', 'share', 'intensity')
    return 'AVG' if kind in ('percent', 'percent_per_day') or key.startswith(nonadditive) else 'SUM'


def analytics_aggregate(db, user, body, period):
    from .marketplace_analytics_worker import latest
    from .marketplace_analytics_columns import number_format
    from .reports_v3 import cell
    provider, view = analytics_source(user, body.source)
    snap = latest(db, user['tenant_id'], provider, view, since=period.since, until=period.until)
    data = ([{**snap.summary.get('kpi', {}), 'snapshot_date': str(snap.snapshot_date)}]
            if snap and view in ('dashboard', 'scenarios') else snapshot_display(db, user['tenant_id'], snap)[0] if snap else [])
    selected, grouped = [], defaultdict(list)
    for row in data:
        if any(row.get(k) not in values for k, values in body.filters.items()):
            continue
        selected.append(row)
        grouped[tuple(row.get(k) for k in body.dimensions)].append(row)

    def result(rows, dims):
        metrics = {}
        for key in body.metrics:
            values = [Decimal(str(row[key])) for row in rows if isinstance(row.get(key), (int, float))]
            kind = number_format(key)
            val = sum(values, ZERO) if values else None
            if val is not None and analytics_operator(key, kind) == 'AVG':
                val /= len(values)
            if val is not None and kind == 'percent':
                val *= 100
            metrics[key] = cell(val, val is not None and len(values) == len(rows))
        return dict(dimensions=dims, metrics=metrics, previous=None, delta=None)
    return [result(rows, dict(zip(body.dimensions, key))) for key, rows in grouped.items()], result(selected, {})

def snapshot_display(db, tenant, snapshot):
    """Resolve presentation names without mutating the stored snapshot."""
    if snapshot is None:
        return [], {}
    rows, summary = snapshot.rows, snapshot.summary
    sections = summary.get('sections', {})
    all_rows = [*rows, *summary.get('driver_summary', []), *(row for group in sections.values() for row in group)]
    names = product_names.catalog_names(db, tenant, (row.get('sku_id') for row in all_rows))

    def present(group):
        return [{**row, 'name': product_names.display(names.get(row.get('sku_id')), row['name'])}
                if 'name' in row and ('sku_id' in row or 'row_key' in row) else row for row in group]

    return present(rows), {
        **summary,
        **({'sections': {key: present(group) for key, group in sections.items()}} if sections else {}),
        **({'driver_summary': present(summary['driver_summary'])} if 'driver_summary' in summary else {}),
    }
