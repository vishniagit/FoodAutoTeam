"""Server XLSX of displayed tables, using only existing authorized projections."""
from datetime import date
from decimal import Decimal
from . import xlsx_export as xl
from .platform_table_export import columns as displayed

MONTHS = ('январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь')


def group_id(value):
    value_hash = 0xcbf29ce484222325
    for char in value:
        value_hash = ((value_hash ^ ord(char)) * 0x100000001b3) & 0xffffffffffffffff
    return f'{value_hash:016x}'


def month_label(value):
    year, month = value.split('-')
    return f'{MONTHS[int(month)-1]} {year} г.'


def number(value, reason=None):
    return Decimal(str(value)) if value is not None else 'нет данных: ' + (reason or 'источник не содержит значения')


def metric(item, unit=''):
    if not item:
        return number(None)
    if not item.get('complete') or item.get('value') is None:
        known = item.get('known_value')
        return number(None, item.get('reason')) + (f'; известная часть: {known} {unit}' if known is not None else '')
    return number(item['value'])


def dimension_label(key, value):
    if value is None: return '—'
    text = str(value)
    if key == 'provider': return xl.WORDS.get(text, text)
    if key == 'month': return f'{text[5:7]}.{text[:4]}'
    if key in ('day', 'week'):
        try: return date.fromisoformat(text[:10]).strftime('%d.%m.%Y')
        except ValueError: pass
    return text


def dimension(key, value):
    if value is not None and key in ('day', 'week', 'month'):
        try: return date.fromisoformat(str(value)[:10])
        except ValueError: pass
    return dimension_label(key, value)


def report_sheet(book, db, user, query, title, table_id, *, pivot=False, preview=False):
    from . import reports_v3
    data = reports_v3.execute(db, user, query)
    catalog = reports_v3.catalog(db, user, query.source)
    dimensions, metrics = query.dimensions, query.metrics
    names = {item['key']: item['name'] for item in [*catalog['dimensions'], *catalog['metrics']]}
    units = {item['key']: item.get('unit') or '' for item in catalog['metrics']}
    def named(key, value):
        return data['sku_names'].get(str(value), value) if key in ('sku', 'sku_id') else value

    compared = bool(data.get('previous_period')) and (pivot or not preview)
    columns, labels, kinds, rows = [], {}, {}, []
    def add(key, label, kind='text'):
        columns.append(key); labels[key] = label; kinds[key] = kind
    def fields(prefix='', group=''):
        result = []
        for key in metrics:
            identity = f'{prefix}:{key}' if prefix else key
            add(identity, f'{group} · {names[key]} · {units[key]}' if prefix else f'{names[key]} · {units[key]}',
                'money' if units[key] == '₽' else 'percent' if units[key] == '%' else 'number')
            result.append((identity, key, 'current'))
            if compared:
                for suffix, label in [('previous', 'Предыдущий период'), ('delta', 'Изменение'), ('delta_percent', 'Изменение, %')]:
                    cell = f'{identity}:{suffix}' if prefix else f'{key}__{suffix}'
                    add(cell, label if prefix else f'{names[key]} · {label}', 'percent' if suffix == 'delta_percent' else kinds[identity])
                    result.append((cell, key, suffix))
        return result
    def cells(row, specs):
        result = {}
        for identity, key, kind in specs:
            if kind in ('current', 'previous'):
                result[identity] = metric(((row or {}).get('metrics' if kind == 'current' else 'previous') or {}).get(key), units[key])
            else:
                result[identity] = number(((row or {}).get(kind) or {}).get(key))
        return result
    if pivot and len(dimensions) >= 2:
        first, rest = dimensions[0], dimensions[1:]
        def group(row): return ' · '.join(dimension_label(key, row['dimensions'].get(key)) for key in rest)
        groups = {group(row): ' · '.join(dimension_label(key, named(key, row['dimensions'].get(key))) for key in rest)
                  for row in data['rows']}
        values = list(dict.fromkeys(row['dimensions'].get(first) for row in data['rows']))
        lookup = {(row['dimensions'].get(first), group(row)): row for row in data['rows']}
        add(first, names[first], 'date' if first in ('day', 'week', 'month') else 'text')
        specs = {value: fields('group:' + group_id(value), label) for value, label in groups.items()}
        total_specs = fields('total', 'Итого')
        marginals = data.get('marginals') or {}
        for value in values:
            row = {first: dimension(first, named(first, value))}
            for group_value in groups: row.update(cells(lookup.get((value, group_value)), specs[group_value]))
            marginal = next((r for r in marginals.get('rows', []) if r['dimensions'].get(first) == value), None)
            row.update(cells(marginal, total_specs)); rows.append(row)
        total = {first: 'Итого'}
        for group_value in groups:
            marginal = next((r for r in marginals.get('columns', []) if group(r) == group_value), None)
            total.update(cells(marginal, specs[group_value]))
        total.update(cells(data['totals'], total_specs)); rows.append(total)
    else:
        for key in dimensions: add(key, names[key], 'date' if key in ('day', 'week', 'month') else 'text')
        specs = fields()
        for source in [*data['rows'], data['totals']]:
            row = {key: dimension(key, named(key, source['dimensions'].get(key))) for key in dimensions}
            if source is data['totals'] and dimensions: row[dimensions[0]] = 'Итого'
            row.update(cells(source, specs)); rows.append(row)
    has_actions = not preview and not pivot
    defaults = columns if len(columns) + int(has_actions) <= 8 else columns[:6] + ([] if has_actions else columns[-1:])
    selected = displayed(db, user, table_id, columns, labels, default_visible=defaults)
    page = xl.sheet(book, title, rows, selected, labels, kinds=kinds)
    for index, key in enumerate(selected, 1):
        if key == 'month':
            for cell in page.iter_cols(min_col=index, max_col=index, min_row=2):
                for item in cell:
                    if isinstance(item.value, date): item.number_format = 'mm.yyyy'
    return [('Отчёт', title), ('Период с', query.period.since), ('Период по', query.period.until),
            ('Запрос и фильтры', query.model_dump(mode='json')), ('Всего строк', data['row_count']),
            ('Примечания', data['notes']), ('Вид таблицы', table_id)]


def finance(db, user, body):
    from . import platform_finance, platform_finance_input
    requested = body.months.split(',')
    months = sorted(requested) if body.kind == 'pnl' else requested
    book = xl.workbook()
    month_keys = [key for i, month in enumerate(months) for key in ([month, month + ':delta'] if i else [month])]
    labels = {'article': 'Статья', **{month: month_label(month) for month in months},
              **{month + ':delta': 'Отклонение' for month in months[1:]},
              'status': 'Статус', 'source': 'Источник / вопрос', 'share': 'Доля выручки, %'}
    kinds = {key: 'money' for key in month_keys}; kinds['share'] = 'percent'
    def write(title, rows, keys, table_id):
        defaults = keys if len(keys) <= 8 else keys[:6] + keys[-1:]
        selected = displayed(db, user, table_id, keys, labels, default_visible=defaults)
        xl.sheet(book, title, rows, selected, labels, kinds=kinds)
    if body.kind == 'pnl':
        data = platform_finance.screen(db, user, body.months, snapshots=True)
        by_month = {month['month']: month for month in data['months']}
        latest = by_month[requested[-1]]
        def rows(kind):
            result = []
            for item in latest[kind]:
                identity = item['code' if kind == 'rows' else 'key']
                row = {'article': item['label']}
                for index, month in enumerate(months):
                    current = next((r for r in by_month[month][kind] if r['code' if kind == 'rows' else 'key'] == identity), {})
                    amount = current.get('amount')
                    if kind == 'totals' and not current.get('known_count'): amount = None
                    elif kind == 'totals' and amount is None: amount = current.get('draft_amount')
                    reason = '; '.join(issue['title'] for issue in current.get('issues', []))
                    row[month] = number(amount, reason or None)
                    if index:
                        delta = next((r for r in data.get('row_deviations' if kind == 'rows' else 'deviations', []) if r['month'] == month and r['code'] == identity), {})
                        row[month + ':delta'] = number(delta.get('amount'), delta.get('reason'))
                if kind == 'rows':
                    row['status'] = 'Подтверждено' if item['complete'] else 'Нет данных' if item['amount'] is None else 'Нужны документы' if item.get('manual_stale') or any(any(key in issue['code'] for key in ('document', 'verification', 'proof')) for issue in item.get('issues', [])) else 'Предварительно'
                    row['source'] = '; '.join(issue['title'] for issue in item.get('issues', [])) or xl.human((item.get('auto') or {}).get('source')) or 'нет данных'
                result.append(row)
            return result
        write('Статьи P&L', rows('rows'), ['article', *month_keys, 'status', 'source'], 'finance.pnl.1')
        write('Итоги P&L', rows('totals'), ['article', *month_keys], 'finance.pnl.2')
    else:
        from ..domains.platform_v3 import finance as source
        sources = {month: source.structure(month, user, db) for month in months}
        latest = sources[months[-1]]
        rows = []
        for item in latest['rows']:
            row = {'article': item['label'], 'share': number(item.get('share')), 'source': item.get('source') or 'нет данных'}
            for month in months:
                current = next((r for r in sources[month]['rows'] if r['key'] == item['key']), {})
                row[month] = number(current.get('amount'))
            rows.append(row)
        # Structure has no deviation columns in its displayed grid.
        write('Структура расходов', rows, ['article', *months, 'share', 'source'], 'finance.readouts.1')
    return xl.finish(db, user, book, xl.filename('финансы', 'вид-таблицы-' + body.kind, body.months),
                     {'Период': body.months, 'Основание': 'Видимые столбцы таблицы из витрины платформы'},
                     action='platform.finance.exported', filters=body.model_dump(mode='json'))
