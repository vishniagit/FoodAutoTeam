"""P17 uses the same stored report and decisions as the legacy sales screens."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select
from ..models import SKU, now
from ..domains.marketplace_reports import account_tenant, period as valid_period, linked
from . import marketplace_work, platform_core, sales_decision_metrics, signals_v2


def returns_share(row):
    return str((Decimal(row['returns_quantity'])*100/Decimal(row['sales_quantity'])).quantize(Decimal(1), rounding=ROUND_HALF_UP)) if row['sales_quantity'] else None


def marketplaces(db, user, window, provider='all', breakdown='sku', q='', sort='source'):
    platform_core.authorize(user, 'marketplace_reports.read')
    account_tenant(user)
    valid_period(window.since, window.until)
    source = linked(db, user['tenant_id'], marketplace_work.read_reports(db, user['tenant_id'], window.since, window.until))
    categories = dict(db.execute(select(SKU.id, SKU.category).where(SKU.tenant_id == user['tenant_id'])).all())
    sources = []
    for item in source['sources']:
        if provider != 'all' and provider != item['provider']:
            continue
        report = item.get('report')
        rows = []
        if report:
            if breakdown == 'day':
                rows = [dict(r, key=r['day'], name=r['day']) for r in report['daily']]
            elif breakdown == 'category':
                groups = defaultdict(lambda: dict(sales_quantity=0, returns_quantity=0,
                    sales_amount=Decimal(0), returns_amount=Decimal(0), net_amount=Decimal(0)))
                for row in report['products']:
                    category = categories.get(row.get('product_id')) or 'Без категории'
                    for key in groups[category]:
                        groups[category][key] += int(row[key]) if key.endswith('quantity') else Decimal(str(row[key]))
                rows = [dict(key=key, name=key, **{k: str(v) if isinstance(v, Decimal) else v for k, v in values.items()})
                        for key, values in sorted(groups.items())]
            else:
                rows = [dict(r, key=str(r['sku']), name=r.get('name') or str(r['sku'])) for r in report['products']]
        for row in rows:
            row['returns_share'] = returns_share(row)
        words = q.casefold().split()
        rows = [r for r in rows if all(word in ' '.join(str(r.get(k) or '') for k in ('key', 'name', 'article')).casefold() for word in words)]
        if sort == 'name': rows.sort(key=lambda r: r['name'].casefold())
        elif sort != 'source': rows.sort(key=lambda r: Decimal(str(r.get(sort) if r.get(sort) is not None else -1)), reverse=True)
        reason = item.get('error') or ('нет данных: отчёт за период не загружен' if not report else
            'нет данных: период загружен не полностью' if not report.get('complete', True) else None)
        sources.append(dict(provider=item['provider'], complete=bool(report and report.get('complete', True)),
            returns_share=returns_share(report['totals']) if report else None,
            updated_at=report.get('updated_at') if report else None, totals=report.get('totals') if report else None,
            reason=reason, notes=report.get('notes', '') if report else '', next_retry_at=item.get('next_retry_at'), rows=rows))
    return dict(period=window, calculated_at=now(), sources=sources)


def signals(db, user, window, provider='all'):
    from . import platform_snapshots
    params = dict(since=str(window.since), until=str(window.until), provider=provider)
    return platform_snapshots.read(db, user, 'sales_signals', params, lambda: compute_signals(db, user, window, provider))


def compute_signals(db, user, window, provider='all'):
    platform_core.authorize(user, 'sales.read')
    start, end = sales_decision_metrics.window(window.since, window.until)
    data = sales_decision_metrics.observations(db, user, start, end, provider)
    for item in data['items']:
        # Sources carry thousands of job references; detail resolves them on demand.
        item.pop('sources', None)
        item.pop('campaign_ids', None)
    # Weekly anomalies retain their actual source period, independently of the
    # period selected for commercial decisions; they are never relabelled.
    return {**data, 'weekly': signals_v2.overview(db, user)}
