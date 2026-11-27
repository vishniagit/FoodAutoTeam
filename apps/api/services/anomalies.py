"""Deterministic local signals; no inference, network or implicit missing-day zeros."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from math import sqrt
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..models import SKU, Audit
from ..opex_models import OpexEntry
from ..report_models import FactSKUDay as Fact, BITS
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceSnapshot as Snapshot
from ..security import permissions
from .marketplace_reports import today
from . import calc_settings, sales_settlement


def month_shift(day, delta):
    index = day.year * 12 + day.month - 1 + delta
    return date(index // 12, index % 12 + 1, 1)


def calculate(db, user, days=28, end=None):
    from .calculation_center import whole_workspace
    whole_workspace(user)
    allowed = permissions(user)
    if 'reports.read' not in allowed:
        raise HTTPException(403, 'Нет права на подсказки')
    end = end or today() - timedelta(days=1)
    start = end - timedelta(days=days-1)
    monetary = 'finance.read' in allowed
    tenant = user['tenant_id']
    limits = sales_settlement.cutoffs(db, tenant, today())
    minimum = calc_settings.get(db, tenant, 'insights.anomaly_base')
    z_threshold = calc_settings.get(db, tenant, 'insights.anomaly_z')
    products = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    series = defaultdict(dict)
    for row in db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.grain == 'offer',
            Fact.sku_id.in_(products), Fact.day >= start - timedelta(days=28), Fact.day <= end)):
        bucket = series[row.sku_id, row.provider].setdefault(row.day, {'units': Decimal(0), 'revenue': Decimal(0), 'valid': set(('units', 'revenue'))})
        for metric, column in (('units', 'units'), ('revenue', 'revenue_operational')):
            value = getattr(row, column)
            if value is None or not row.complete_mask & BITS[column] or row.completeness.get(column) is False:
                bucket['valid'].discard(metric)
            else:
                bucket[metric] += value
    found = []

    def add(kind, obj, metric, value, expected, z, day, href, size):
        found.append(dict(kind=kind, object=obj, metric=metric, value=str(value), expected=str(expected),
                          z=round(z, 4) if z is not None else None, day=str(day), href=href, _size=size))

    for (sku, provider), daily in series.items():
        for day in sorted(d for d in daily if start <= d <= sales_settlement.cutoff(limits, provider)):
            baseline = [daily.get(day-timedelta(days=i)) for i in range(1, 29)]
            # All 28 observed complete days are required. No observations means no signal.
            if any(p is None or 'units' not in p['valid'] for p in baseline): continue
            if sum(p['units'] for p in baseline) / 28 < minimum: continue
            for metric in (('units', 'revenue') if monetary else ('units',)):
                if metric not in daily[day]['valid'] or any(metric not in p['valid'] for p in baseline): continue
                values = [float(p[metric]) for p in baseline]
                mean = sum(values)/28
                sd = sqrt(sum((v-mean)**2 for v in values)/28)
                value = float(daily[day][metric])
                # A z-score is undefined for a zero-variance baseline.
                if not sd: continue
                z = (value-mean)/sd
                if abs(z) >= z_threshold:
                    add('sales', products[sku].name+' · '+provider, metric, daily[day][metric],
                        round(mean, 2), z, day, '/sales?sku='+quote(sku)+'&provider='+provider, abs(z))
    if monetary:
        month = end.replace(day=1)
        totals = defaultdict(lambda: defaultdict(Decimal))
        names = {}
        for row in db.scalars(select(OpexEntry).where(OpexEntry.tenant_id == tenant, OpexEntry.deleted_at.is_(None),
                OpexEntry.direction == 'out', OpexEntry.planned.is_(False), OpexEntry.kind.not_in(('salary', 'unclassified')),
                OpexEntry.period >= month_shift(month, -3), OpexEntry.period < month_shift(month, 1))):
            if (row.source or {}).get('split_payroll'): continue
            totals[row.category_code][row.period.replace(day=1)] += row.amount
            names[row.category_code] = row.category
        prior = [month_shift(month, i) for i in (-3, -2, -1)]
        for code, months in totals.items():
            if not all(m in months for m in prior): continue
            mean = sum(months[m] for m in prior)/3
            value = months.get(month, Decimal(0))
            if value > 20000 and value >= 2*mean:
                add('expense', names[code], 'expense', value, mean.quantize(Decimal('.01')), None, end,
                    '/finance?tab=expenses&month='+str(month)[:7], float(value/mean) if mean else 99)
    # Reuse the existing stock-normalization and complete snapshot handling.
    from .insights_v3 import stock_series
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    offers = {(o.account_id, o.external_sku): o for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.sku_id.in_(products)))}
    required, stocks = stock_series(db, tenant, accounts, offers, start-timedelta(days=1), end)
    for (sku, provider), daily in series.items():
        keys = [key for key, offer in offers.items() if offer.sku_id == sku and key[0] in accounts and accounts[key[0]].provider == provider]
        if not keys: continue
        for day in sorted(d for d in daily if d >= start):
            def quantity(at):
                needed = [(sku, account, at) for account in {k[0] for k in keys}]
                return sum(stocks[k] for k in needed) if all(k in stocks for k in needed) else None
            current, before = quantity(day), quantity(day-timedelta(days=1))
            if current == 0 and before is not None and before > 0 and 'units' in daily[day]['valid'] and daily[day]['units'] > 0:
                add('stockout', products[sku].name+' · '+provider, 'stock', 0, before, None, day,
                    '/supply?tab=stock&sku='+quote(sku), 100)
    found.sort(key=lambda r: (-r['_size'], r['day'], r['object'], r['metric']))
    return {'items': [{k: v for k, v in r.items() if k != '_size'} for r in found[:20]],
            'reason': None if found else 'нет данных: нет отклонений с достаточной историей наблюдений'}


_CACHE = {}
CACHE_SECONDS = 600


def cached(db, user, days=28):
    """«Мой день» asks on every visit and the calculation takes seconds on real data. Same answer while the
    inputs are unchanged: keyed by tenant, money access, period, day and the newest input rows."""
    import time as clock
    from sqlalchemy import func
    from .calculation_center import whole_workspace
    whole_workspace(user)
    allowed = permissions(user)
    if 'reports.read' not in allowed:
        raise HTTPException(403, 'Нет права на подсказки')
    tenant = user['tenant_id']
    version = (calc_settings.get(db, tenant, 'insights.anomaly_base'),
               calc_settings.get(db, tenant, 'insights.anomaly_z'), db.scalar(select(func.max(Fact.updated_at)).where(Fact.tenant_id == tenant)),
               db.scalar(select(func.max(OpexEntry.updated_at)).where(OpexEntry.tenant_id == tenant)),
               db.scalar(select(func.max(Snapshot.captured_at)).where(Snapshot.tenant_id == tenant, Snapshot.kind == 'stocks')),
               db.scalar(select(func.max(SKU.updated_at)).where(SKU.tenant_id == tenant)),
               tuple(sales_settlement.cutoffs(db, tenant, today()).values()))
    key = (tenant, 'finance.read' in allowed, days, today(), version)
    hit = _CACHE.get(key)
    if hit and clock.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = calculate(db, user, days)
    if len(_CACHE) > 64:
        _CACHE.clear()
    _CACHE[key] = (clock.monotonic(), value)
    return value


def tick(engine):
    """Once daily after facts; transactionally append events for K10 automations."""
    end = today()-timedelta(days=1)
    result = {'tenants': 0, 'found': 0}
    with Session(engine) as db:
        tenants = list(db.scalars(select(SKU.tenant_id).distinct()))
    for tenant in tenants:
        with Session(engine) as db:
            if db.bind.dialect.name == 'postgresql':
                db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'), {'key': 'anomalies:'+tenant})
            identity = str(uuid5(NAMESPACE_URL, f'anomalies:{tenant}:{end}'))
            if db.get(Audit, identity): continue
            items = calculate(db, {'tenant_id': tenant, 'id': 'system:anomalies', 'roles': ['admin']}, end=end)['items']
            for item in items:
                db.add(Audit(tenant_id=tenant, actor='system:anomalies', action='anomaly.found',
                    detail={**item, 'magnitude': item['z'] if item['z'] is not None else item['value']}))
            db.add(Audit(id=identity, tenant_id=tenant, actor='system:anomalies', action='anomalies.calculated',
                         detail={'day': str(end), 'count': len(items)}))
            db.commit()
            result['tenants'] += 1
            result['found'] += len(items)
    return result


def source(db, user, identity):
    from .report_summary import fresh_user
    user = fresh_user(db, user)
    try: end = date.fromisoformat(identity)
    except ValueError: raise HTTPException(422, 'Нужна дата расчёта') from None
    if end != today()-timedelta(days=1): raise HTTPException(422, 'Объясняются резкие скачки и падения последнего дня расчёта')
    return {'day': identity, 'items': calculate(db, user, end=end)['items'][:5]}


def prompt(facts):
    import json
    return ('Объясни аномалии на русском только по фактам. Корреляция не доказывает причину. '
            'Не выдумывай числа и причины; если данных не хватает — так и скажи. Предложи действие. '
            'Схема: {"summary":str,"drivers":[{"text":str,"value":str|null}],"next_steps":[str],"caveats":[str]}. '
            'Факты:\n'+json.dumps(facts, ensure_ascii=False))
