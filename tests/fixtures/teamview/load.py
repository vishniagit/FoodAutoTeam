"""Adapt value-only owner sheets to inputs for the A16 rules and browser stand."""
from pathlib import Path

from apps.api.services.marketplace_analytics_columns import number_format
from apps.api.services.marketplace_analytics_reconciliation import read_book, number
from apps.api.services.marketplace_analytics_rules import build_views

ROOT = Path(__file__).parent


def reference(provider, path=None):
    day, tables, blocks = read_book(path or ROOT / f'{provider}.xlsx', provider)
    for table in tables.values():
        for row in table:
            for key, value in row.items():
                if number_format(key) in ('number', 'money', 'percent'):
                    parsed = number(value)
                    row[key] = float(parsed) if parsed is not None else None
    return day, tables, blocks


def reference_views(provider, path=None):
    day, tables, blocks = reference(provider, path)
    wb = provider == 'wb'
    def key(row, single=False):
        return (row['nmID'] if single else row['nmID'] + ':' + row.get('barcode', '')) if wb else row['offer_id']
    forecast = {key(row): row for row in tables['forecast']}
    replenish = {key(row): row for row in tables['replenishment']}
    drivers = {key(row): row for row in tables['drivers']}
    abc_index = {key(row, True): row for row in tables['abcxyz']}
    items, abc = [], []
    for identity in dict.fromkeys([*forecast, *drivers]):
        f, d, r = forecast.get(identity, {}), drivers.get(identity, {}), replenish.get(identity, {})
        source = f or d
        a = abc_index.get(key(source, True), {})
        row = {k: source[k] for k in ('nmID', 'barcode', 'offer_id', 'name') if k in source}
        row.update(row_key=identity, catalog=bool(f), stock_now=f.get('stock_now'),
                   sales_30d=f.get('sales_30d', d.get('units_now')), sales_prev_30d=d.get('units_prev', f.get('sales_prev_30d')),
                   sales_7d=f.get('sales_7d'), sales_14d=f.get('sales_14d'),
                   sales_90d=f.get('sales_90d'), revenue_30d=d.get('revenue_now', a.get('revenue_30d', 0)),
                   revenue_prev_30d=d.get('revenue_prev', 0), revenue_90d=a.get('revenue_90d'),
                   price_now=(f if wb else r).get('price_now'), price_at_now=d.get('price_now'), price_at_prev=d.get('price_prev'),
                   competitor_price_now=r.get('competitor_price_now') or None,
                   inbound=[], account_label=provider)
        if f.get('sales_14d') is not None and f.get('sales_7d') is not None:
            row['sales_prev_7d'] = f['sales_14d'] - f['sales_7d']
        if not wb:
            row.update({k: f.get(k) for k in ('stock_history_days', 'days_in_stock', 'days_oos', 'sales_per_active_day', 'stddev_units_active_days')
                        if k in f})
            if row.get('days_in_stock'):
                days = row['days_in_stock']
                row['sales_per_active_day'] = round(row['sales_per_active_day'] * days) / days
            # Exact std is not present. The separately published CV is available
            # as an aggregate input to the confidence rule.
            row['forecast_cv'] = f.get('cv_active_days')
            row['cv_active'] = a.get('cv_active')
            for suffix in ('now', 'prev'):
                fields = {f'{k}_30d_{suffix}': f.get(f'{k}_30d_{suffix}')
                          for k in ('promo_days', 'base_velocity', 'promo_velocity', 'promo_share')}
                row.update(fields)
                row[f'marketing_spike_{suffix}'] = f.get(f'marketing_spike_{suffix}')
                days, speed = fields[f'promo_days_30d_{suffix}'], fields[f'promo_velocity_30d_{suffix}']
                row[f'promo_units_{suffix}'] = days*speed if days is not None and speed is not None else None
        items.append(row)
    if wb:
        for identity, row in abc_index.items():
            abc.append(dict(row, row_key=identity, sales_90d=round(row['avg_daily_sales_90d']*90)))
    return day, build_views(provider, day, items, abc if wb else None), tables, blocks
