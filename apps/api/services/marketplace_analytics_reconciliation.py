"""Reconcile same-day Team View exports, retaining column coverage and exceptions."""
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from tempfile import TemporaryDirectory
from pathlib import Path

from openpyxl import Workbook
from openpyxl.utils.datetime import from_excel

from . import finance_sources_download
from .calculation_import import read_linked_file
from .marketplace_analytics_columns import (
    columns, section_columns, number_format, column, code_label, METRICS, SECTION_LABELS, VIEWS,
)

SHEETS = {
    'dashboard': 'Dashboard', 'forecast': 'Forecast', 'replenishment': 'Replenishment',
    'abcxyz': 'ABCXYZ', 'drivers': 'Change_Drivers', 'scenarios': 'Scenarios',
}
# Owner exports have older headings for these same columns.
ALIASES = {
    'driver': 'business_driver', 'revenue_delta': 'delta', 'reorder_flag': 'buy_decision',
    'days_of_stock': 'days_to_oos', 'avg_day_7d': 'forecast_velocity', 'avg_day_30d': 'forecast_velocity',
    'recom_qty_30d': 'recommended_qty', 'recom_qty_21d': 'final_recommended_qty', 'competitor': 'competitor_price_now',
    'gap_pct': 'price_gap_pct', 'units_30d': 'sales_30d', 'clean_velocity': 'forecast_velocity',
}
OWNER_METRICS = dict(line.split('|') for line in '''Revenue 7d|revenue_7d
Revenue 30d|revenue_30d
Units 7d|sales_7d
Units 30d|sales_30d
Active SKU 30d|active_sku
New SKU 30d|new_sku
Urgent SKU Count|urgent
Soon SKU Count|soon
Overstock SKU Count|overstock
No Sales / No Stock|dormant
STOP BUY Count|stop_buy
CHECK MANUAL Count|manual
Total Number of SKUs|sku_count
Revenue 7d vs prev 7d|dynamics/revenue_7d
Units 7d vs prev 7d|dynamics/sales_7d
Revenue 30d vs prev 30d|dynamics/revenue_30d
Units 30d vs prev 30d|dynamics/sales_30d
Active SKU 30d vs prev 30d|dynamics/active_sku
Revenue trend angle 180 days|trend/angle
Revenue acceleration|trend/acceleration
Trend status|trend/status
Normalized revenue trend angle|normalized_trend/angle
Normalized revenue acceleration|normalized_trend/acceleration
Normalized trend status|normalized_trend/status
My Avg Price Now (SKU)|pricing/price_average
My Weighted Avg Price Now|pricing/price_weighted
Competitor Avg Price (SKU)|pricing/competitor_average
Competitor Weighted Avg Price|pricing/competitor_weighted
Weighted Price Index|pricing/weighted_price_index
Weighted Price Index Gap %|pricing/weighted_price_gap
OOS SKU current|recovery/oos_now
OOS SKU 7d ago|recovery/oos_before
OOS trend %|recovery/oos_trend
Restocked last 7d|recovery/restocked
Recovered sales last 7d|recovery/recovered
Still suppressed after restock|recovery/suppressed
Recovery rate %|recovery/recovery_rate
Current Revenue 30d|revenue_30d
Observed OOS Impact|observed_oos_impact
Observed Recoverable OOS Impact|observed_oos_impact
Modeled OOS Recovery|modeled_oos_recovery
Modeled Recoverable OOS Revenue|modeled_oos_recovery
Price Optimization Upside|modeled_price_upside
Modeled Price Upside|modeled_price_upside
Total Potential Revenue 30d|potential_revenue
Total Potential Upside %|potential_upside
No OOS Revenue 30d|no_oos_revenue
Modeled Lost Units|modeled_lost_units
Observed Price Impact|observed_price_impact
Modeled Extra Units|modeled_extra_units
Healthy Core Revenue 30d|healthy_revenue
Healthy Core Share|healthy_share
Healthy Core SKU Count|healthy_count
Avg Revenue per Healthy Core SKU|healthy_average
Overstock Capital at Risk|capital_at_risk
Capital at Risk / Revenue 30d|capital_share'''.splitlines())


def sheet_names(provider):
    return {key: f'AUTO_{provider.upper()}_{suffix}'+('_Detail' if provider == 'wb' and key == 'drivers' else '')
            for key, suffix in SHEETS.items() if provider == 'ozon' or key != 'scenarios'}


def number(value):
    if value is None:
        return None
    try:
        out = Decimal(str(value))
        return out if out.is_finite() else None
    except InvalidOperation:
        return None


def id_text(value):
    n = number(value)
    if n is not None and n == n.to_integral_value() and '.' in str(value):
        return str(int(n))
    return str(value or '')


def data_date(value):
    n = number(value)
    if n is not None:
        result = from_excel(float(n))
        return result.date() if isinstance(result, datetime) else None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        try:
            return datetime.strptime(value, '%d.%m.%Y').date()
        except (ValueError, TypeError):
            return None


def metric_value(value):
    if number(value) is not None or not value:
        return value
    first = re.split(r'\s*[▲▼→]\s*', value, maxsplit=1)[0].strip()
    return first.replace(' ', '').replace('\xa0', '').replace(',', '.').rstrip('%') if re.match(r'^[-+]?\d', first) else first


def read_book(path, provider):
    names = sheet_names(provider)
    data = read_linked_file(path, names.values())
    sheets = {s['name']: [{re.sub(r'\d+$', '', c['cell']): c['v'] for c in r['cells']} for r in s['rows']] for s in data['sheets']}
    tables = {}
    for view in ('forecast', 'drivers', 'replenishment', 'abcxyz'):
        rows = sheets[names[view]]
        id_key = 'nmID' if provider == 'wb' else 'offer_id'
        header_idx, header = next((i, r) for i, r in enumerate(rows) if r.get('A') in (id_key, 'priority_rank'))
        cols = {c: key for c, key in header.items() if key in {col['key'] for col in columns(provider, view)}}
        id_column = next(c for c, v in cols.items() if v == id_key)
        parsed = []
        for r in rows[header_idx+1:]:
            if r.get(id_column) is None or (r.get(id_column) in ('ID', 'ID товара') and provider == 'ozon'):
                continue
            row = {key: r.get(c) for c, key in cols.items()}
            row[id_key] = id_text(row[id_key])
            if 'barcode' in row:
                row['barcode'] = id_text(row['barcode'])
            parsed.append(row)
        tables[view] = parsed
    if provider == 'wb':
        days = {data_date(row['snapshot_date']) for row in tables['forecast']}
        if len(days) != 1 or None in days:
            raise ValueError('invalid_snapshot_date')
        snapshot_date = days.pop()
    else:
        updated = next((r.get('A') for r in sheets[names['dashboard']] if str(r.get('A')).startswith('Last update:')), '')
        match = re.search(r'\d{2}\.\d{2}\.\d{4}', updated)
        captured = data_date(match.group()) if match else None
        if captured is None:
            raise ValueError('invalid_snapshot_date')
        snapshot_date = captured - timedelta(days=1)
    owner_blocks = {}
    for view in ('dashboard', 'scenarios'):
        if view not in names:
            continue
        rows = sheets[names[view]]
        blocks = defaultdict(list)
        for r in rows:
            key = OWNER_METRICS.get(r.get('A'))
            if key and r.get('B') is not None:
                group, _, metric = key.rpartition('/')
                blocks[group or 'kpi'].append(dict(metric=metric, value=metric_value(r['B'])))
        # Find section headers by their columns, then take the contiguous table at that offset.
        for i, r in enumerate(rows):
            for start, value in tuple(r.items()):
                if value not in ('nmID', 'offer_id', 'driver'):
                    continue
                start_idx = ord(start) - ord('A') if len(start) == 1 else 100
                contiguous = {}
                for j in range(start_idx, min(26, start_idx+8)):
                    col = chr(ord('A') + j)
                    if col not in r:
                        break
                    if j > start_idx and r[col] in ('nmID', 'offer_id'):
                        break
                    contiguous[col] = r[col]
                keys = set(contiguous.values())
                block = ('driver_summary' if value == 'driver' else 'negative' if 'driver' in keys else
                         'urgent' if 'reorder_flag' in keys else 'dormant' if 'risk_flag' in keys else
                         'price' if 'extra_revenue' in keys else 'price_risk' if 'competitor' in keys else
                         'oos' if 'lost_revenue' in keys else 'core' if 'abc_xyz' in keys else
                         'top' if 'revenue_30d_est' in keys else None)
                if block is None or value == 'driver' and r.get(chr(ord(start) - 1)) == 'name':
                    continue
                for line in rows[i+1:]:
                    if not line.get(start) or value != 'driver' and number(line[start]) is None:
                        break
                    if value == 'driver' and (number(line.get(chr(ord(start) + 1))) is None or line[start].startswith('Top ')):
                        break
                    values = {ALIASES.get(k, k): line.get(col) for col, k in contiguous.items()}
                    if value in values:
                        values[value] = id_text(values[value])
                    if block == 'top' and provider == 'ozon':
                        values['revenue_30d'] = values.pop('revenue_30d_est')
                    blocks[block].append(values)
        owner_blocks[view] = dict(blocks)
    return snapshot_date, tables, owner_blocks


def owner_loader(sheet_id, provider, *, temp_prefix='slimteam-team-view-', temp_dir=None):
    with TemporaryDirectory(prefix=temp_prefix, dir=temp_dir) as folder:
        path = Path(folder) / 'team-view.xlsx'
        finance_sources_download.download(sheet_id, path)
        return read_book(path, provider)


def compare_value(key, actual, expected, *, kind=None):
    kind = kind or number_format(key)
    if expected in ('', None) and actual in ('', None):
        return True, None
    if kind in ('money', 'number', 'percent', 'percent_per_day'):
        a, b = number(actual), number(expected)
        if kind == 'money' or kind == 'percent' or key in {
            'trend_ratio', 'cv_sales_90d', 'cv_active', 'cv_active_days', 'active_day_intensity', 'weighted_price_index',
        }:
            tolerance = Decimal(1) if kind == 'money' else Decimal('.005')
        else:
            # XLSX writes binary floating-point values with fewer digits than Python.
            tolerance = Decimal('1e-9') if isinstance(actual, float) or isinstance(expected, float) else Decimal(0)
        if a is not None and b is not None:
            difference = a - b
            return abs(difference) <= tolerance, float(difference)
        return expected == actual, None
    if kind == 'date':
        return actual is not None and expected is not None and data_date(actual) == data_date(expected), None
    return str(actual if actual is not None else '') == str(expected if expected is not None else ''), None


def reconcile(provider, native, owner_rows, owner_blocks):
    differences, missing, summaries = [], [], []
    sheet = sheet_names(provider)
    identity = 'nmID' if provider == 'wb' else 'offer_id'
    def display_key(key):
        return ' · '.join(part for part in key if part) if isinstance(key, tuple) else str(key)

    def compare(view, block, ours, theirs, keys):
        def key(row):
            if block in ('kpi', 'dynamics', 'pricing', 'trend', 'normalized_trend', 'recovery'):
                return row.get('metric')
            if block == 'driver_summary':
                return row.get('business_driver')
            identity_part = id_text(row.get(identity))
            return (identity_part, id_text(row.get('barcode'))) if provider == 'wb' and not block and view != 'abcxyz' else identity_part

        def index(rows):
            out = defaultdict(list)
            for row in rows:
                out[key(row)].append(row)
            return out

        counts = {k: [0, 0] for k in keys}
        index_ours, index_theirs = index(ours), index(theirs)
        for k in sorted(index_ours.keys() | index_theirs.keys(), key=str):
            left, right = index_ours.get(k, []), index_theirs.get(k, [])
            for a, b in zip(left, right):
                for col in keys:
                    if col == 'value':
                        metric = b['metric']
                        kind = 'percent' if block == 'dynamics' else number_format(metric)
                        current, source = a.get(col), b.get(col)
                        out_key = metric
                        counts.setdefault(metric, [0, 0])
                    else:
                        kind, current, source = number_format(col), a.get(col), b.get(col)
                        out_key = col
                    equal, delta = compare_value(out_key, current, source, kind=kind)
                    counts[out_key][0] += equal
                    counts[out_key][1] += 1
                    if not equal:
                        if kind == 'date' and source is not None:
                            parsed_date = data_date(source)
                            source = str(parsed_date) if parsed_date else source
                        differences.append(dict(sheet=sheet[view], block=block, sku=display_key(k), sku_id=a.get('sku_id'),
                                                column=out_key, actual=current, expected=source, difference=delta))
            for side, rows in (('platform', right[len(left):]), ('sheet', left[len(right):])):
                for row in rows:
                    reason = 'Нет связи с SKU' if side == 'sheet' and row.get('sku_id') is None else 'Другой состав товаров'
                    missing.append(dict(sheet=sheet[view], block=block, sku=display_key(k), name=row.get('name'), missing_in=side, reason=reason))
        for col, (matched, checked) in counts.items():
            if col == 'value':
                continue
            summaries.append(dict(sheet=sheet[view], block=block, column=col, matched=matched, checked=checked,
                                  ratio=matched/checked if checked else None))

    for view, rows in owner_rows.items():
        if view in native:
            compare(view, '', native[view][0], rows, [c['key'] for c in columns(provider, view)])
    for view, blocks in owner_blocks.items():
        if view not in native:
            continue
        summary = native[view][1]
        for block, rows in blocks.items():
            if block in section_columns(provider):
                current = summary.get('driver_summary', []) if block == 'driver_summary' else summary.get('sections', {}).get(block, [])
                compare(view, block, current, rows, list(section_columns(provider)[block]))
            else:
                current = [dict(metric=k, value=v) for k, v in summary.get(block, {}).items()]
                compare(view, block, current, rows, ['value'])
    return {'columns': summaries, 'differences': differences, 'missing': missing}


def export(provider, view, rows, summary, stream):
    wb = Workbook(write_only=True)
    def add(name, specs, values):
        ws = wb.create_sheet(name[:31])
        ws.append([c['label'] for c in specs])
        for row in values:
            line = []
            for c in specs:
                key = c['key']
                value = code_label(key, row.get(key))
                if c['kind'] == 'date' and value:
                    value = data_date(value)
                if isinstance(value, str) and value.startswith(('=', '+', '-', '@')):
                    from openpyxl.cell import WriteOnlyCell
                    safe = WriteOnlyCell(ws, value=value)
                    safe.data_type = 's'
                    value = safe
                line.append(value)
            ws.append(line)
    if view in ('dashboard', 'scenarios'):
        groups = {'kpi': 'Показатели', 'dynamics': 'Динамика продаж', 'pricing': 'Цены',
                  'trend': 'Тренд · формула платформы', 'normalized_trend': 'Нормализованный тренд',
                  'recovery': 'Восстановление наличия'}
        for key, name in groups.items():
            if key in summary:
                add(name, [{'key': 'metric', 'label': 'Показатель', 'kind': 'text'}, {'key': 'value', 'label': 'Значение', 'kind': 'number'}],
                    [dict(metric=METRICS.get(m, m), value=v) for m, v in summary[key].items()])
        for name, values in summary.get('sections', {}).items():
            add(SECTION_LABELS[name], [column(provider, k) for k in section_columns(provider)[name]], values)
    elif view == 'reconciliation':
        headings = {'sheet': 'Лист', 'block': 'Блок', 'sku': 'SKU', 'column': 'Колонка', 'ratio': 'Доля совпадений',
                    'matched': 'Совпало', 'checked': 'Проверено', 'actual': 'В платформе', 'expected': 'В таблице',
                    'difference': 'Разница', 'name': 'Товар', 'missing_in': 'Где отсутствует', 'reason': 'Причина'}
        for key, title, fields in (
            ('columns', 'Совпадения по колонкам', ('sheet', 'block', 'column', 'matched', 'checked', 'ratio')),
            ('differences', 'Расхождения', ('sheet', 'block', 'sku', 'column', 'actual', 'expected', 'difference')),
            ('missing', 'Отсутствующие строки', ('sheet', 'block', 'sku', 'name', 'missing_in', 'reason')),
        ):
            add(title, [dict(key=k, label=headings[k], kind='text') for k in fields], summary.get(key, []))
    else:
        add(VIEWS[view], columns(provider, view), rows)
    if 'driver_summary' in summary:
        add(SECTION_LABELS['driver_summary'], [column(provider, k) for k in section_columns(provider)['driver_summary']], summary['driver_summary'])
    wb.save(stream)
