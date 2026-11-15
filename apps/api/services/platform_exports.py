"""Server-built spreadsheets from the same authorized projections as the UI."""
import base64
import json
import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font
from ..models import now
from ..report_models import SavedReport, Dashboard
from ..report_schemas import Query
from . import platform_core as core, platform_sales_ui as sales, platform_sales_reports as source, reports_v3
from .audit import log

MONEY = '# ##0.00 "₽"'
NAMES = {
    'key': 'SKU / ключ строки',
    'returns_share': 'Доля возвратов, %',
    'metric': 'Показатель', 'value': 'Значение', 'unit': 'Единица', 'period': 'Период источника',
    'provider': 'Площадка', 'day': 'Дата', 'week': 'Неделя', 'month': 'Месяц', 'category': 'Категория',
    'sku': 'SKU', 'code': 'Артикул', 'name': 'Название', 'revenue': 'Выручка', 'units': 'Продано, шт.',
    'orders': 'Заказы', 'returns': 'Возвраты, шт.', 'average_price': 'Средняя цена', 'buyout_rate': 'Выкуп, %',
    'drr': 'ДРР, %', 'share': 'Доля, %', 'profit': 'Валовая прибыль', 'abc': 'ABC по выручке',
    'profit_abc': 'ABC по прибыли', 'count': 'Товаров', 'price': 'Цена продавца', 'buyer_price': 'Цена покупателя',
    'index': 'Индекс цены', 'discount': 'Скидка, %', 'promotion': 'Акция', 'spend': 'Расход рекламы',
    'views': 'Показы', 'clicks': 'Переходы', 'sales_quantity': 'Продано, шт.', 'returns_quantity': 'Возвращено, шт.',
    'sales_amount': 'Продажи', 'returns_amount': 'Возвраты', 'net_amount': 'За вычетом возвратов',
    'article': 'Артикул', 'before': 'Было', 'after': 'После изменения', 'current': 'Выбранный период',
    'previous': 'Предыдущий период', 'delta': 'Изменение', 'delta_pct': 'Изменение, %',
    'units_change': 'Изменение продаж, %', 'revenue_change': 'Изменение выручки, %', 'conclusion': 'Наблюдение',
    'current_price': 'Наша цена', 'benchmark': 'Ориентир', 'fresh': 'Данные актуальны',
    'reason': 'Причина', 'status': 'Статус', 'note': 'Комментарий', 'task_id': 'Задача',
    'net_revenue': 'Продажи за вычетом возвратов', 'net_units': 'Продано за вычетом возвратов, шт.',
    'ad_spend': 'Расход рекламы', 'ad_orders': 'Заказы из рекламы', 'kind': 'Вид решения',
    'seller': 'Конкурент', 'region': 'Регион', 'equivalent_price': 'Цена за нашу упаковку',
    'observed_at': 'Дата наблюдения', 'condition': 'Условие цены', 'available': 'В наличии',
    'captured_at': 'Время снимка',
    'gap_percent': 'Разница, %', 'comparable': 'Сопоставимо', 'before_units': 'Обычно за неделю, шт.',
    'after_units': 'За неделю, шт.', 'percent': 'Изменение, %', 'causes': 'Возможные причины',
    'daily': 'Продаж в день', 'top_region': 'Основной регион', 'top_share': 'Доля региона, %',
    'deficit_regions': 'Регионы дефицита', 'regions_with_stock': 'Регионов с остатком',
}
MONETARY = {'revenue', 'profit', 'average_price', 'price', 'buyer_price', 'spend', 'sales_amount',
    'returns_amount', 'net_amount', 'before', 'after', 'current_price', 'net_revenue', 'ad_spend',
    'equivalent_price', 'benchmark', 'minimum', 'median'}
TABS = {'overview': 'Сводка', 'trends': 'Тренды', 'abc': 'ABC', 'geo': 'География', 'prices': 'Цены и акции',
    'funnel': 'Воронка', 'ads': 'Реклама', 'signals': 'Сигналы', 'marketplaces': 'Отчёт по площадкам', 'competition': 'Конкуренты'}


def value(raw, key):
    if isinstance(raw, dict) and 'complete' in raw and ('value' in raw or 'known_value' in raw):
        return Decimal(str(raw['value'])) if raw.get('complete') and raw.get('value') is not None else raw.get('reason') or 'нет данных: показатель неполон'
    if raw is None:
        return 'нет данных'
    if isinstance(raw, (dict, list)):
        return json.dumps(raw, ensure_ascii=False, default=str)
    if isinstance(raw, str):
        if key == 'provider':
            return {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет', 'all': 'Все площадки'}.get(raw, raw)
        if key == 'status':
            return {'proposed': 'Принято · задача создана', 'implemented': 'Выполнено · ожидает оценки',
                    'evaluated': 'Результат сохранён', 'cancelled': 'Отклонено'}.get(raw, raw)
        if key in {'day', 'week', 'observed_at', 'captured_at'}:
            try:
                return datetime.fromisoformat(raw.replace('Z', '+00:00')).replace(tzinfo=None) if 'T' in raw else date.fromisoformat(raw)
            except ValueError:
                pass
        if key in MONETARY or key in {'units', 'orders', 'returns', 'count', 'sales_quantity', 'returns_quantity', 'returns_share', 'drr', 'share', 'net_units', 'ad_orders', 'daily', 'percent'}:
            try:
                return Decimal(raw)
            except Exception:
                pass
    return raw


def sheet(book, title, rows, columns, labels=None, *, conditions_sheet=False):
    name = re.sub(r'[\\/*?:\[\]]', ' ', title)[:31] or 'Данные'
    if name.casefold() == 'условия выгрузки' and not conditions_sheet:
        name = 'Данные отчёта'
    ws = book.create_sheet(name)
    ws.append([labels.get(key, NAMES.get(key, key)) if labels else NAMES.get(key, key) for key in columns])
    for row in rows:
        ws.append([value(row.get(key), key) for key in columns])
    if not rows:
        ws.append(['нет данных: источник не содержит строк'])
    for cell in ws[1]:
        cell.font = Font(bold=True)
        if isinstance(cell.value, str): cell.data_type = 's'
    for row in ws.iter_rows(min_row=2):
        for key, cell in zip(columns, row):
            if isinstance(cell.value, str):
                # Explicit string cells protect names, notes and external IDs
                # from formula injection without changing their visible text.
                cell.data_type = 's'
            elif isinstance(cell.value, (date, datetime)):
                cell.number_format = 'DD.MM.YYYY HH:MM' if isinstance(cell.value, datetime) else 'DD.MM.YYYY'
            elif key in MONETARY:
                cell.number_format = MONEY
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(55, max(18, len(str(col[0].value or ''))+2))
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = '1:1'
    return ws


def finish(db, user, book, filename, conditions):
    sheet(book, 'Условия выгрузки', [dict(parameter=NAMES.get(k, k), value=v) for k, v in conditions],
          ['parameter', 'value'], {'parameter': 'Условие', 'value': 'Значение'}, conditions_sheet=True)
    output = BytesIO()
    book.save(output)
    log(db, user, 'platform.report_exported', {'filename': filename, 'sheets': book.sheetnames})
    db.commit()
    return dict(filename=filename, content_base64=base64.b64encode(output.getvalue()).decode())


def workbook():
    book = Workbook()
    book.remove(book.active)
    return book


def sales_export(db, user, body):
    core.authorize(user, 'marketplace_reports.read' if body.tab == 'marketplaces' else 'sales.read')
    window = core.period(body.period, db, user)
    book = workbook()
    comparison = None if body.compare == 'none' else body.compare
    conditions = [('Раздел', TABS[body.tab]), ('Период с', window.since), ('Период по', window.until),
        ('provider', body.provider), ('Сравнение', body.compare), ('Время расчёта', now().replace(tzinfo=None)), ('Автор', user['id'])]
    def table(title, rows, columns):
        return sheet(book, title, rows, columns)
    def breakdown(title, rows):
        columns = list(dict.fromkeys(k for r in rows for k in [*r.get('dimensions', {}), *r.get('metrics', {})]))
        table(title, [{**r['dimensions'], **r['metrics']} for r in rows], columns or ['name'])
    if body.tab == 'marketplaces':
        data = source.marketplaces(db, user, window, body.provider, body.breakdown, body.q, body.sort)
        conditions.append(('Разрез', body.breakdown))
        conditions.extend([('Поиск', body.q), ('Сортировка', body.sort)])
        for item in data['sources']:
            columns = ['key', 'name', 'article', 'sales_quantity', 'returns_quantity', 'returns_share', 'sales_amount', 'returns_amount', 'net_amount']
            if body.breakdown == 'day':
                for row in item['rows']: row['day'] = row['key']
                columns = ['day', *columns[3:]]
            ws = table(item['provider'].upper(), item['rows'], columns)
            if item['totals']: table(item['provider'].upper()+' · итого', [dict(item['totals'], returns_share=item['returns_share'])], columns[3:] if body.breakdown != 'day' else columns[1:])
            conditions.extend([(item['provider']+' · обновлено', item['updated_at']),
                (item['provider']+' · полнота', item['complete']), (item['provider']+' · источник', item['notes']),
                (item['provider']+' · причина', item['reason'])])
    elif body.tab == 'overview':
        data = sales.overview(db, user, window, body.provider, comparison)
        for section, label in [('current', 'Сводка'), ('previous', 'Сравнение'), ('delta', 'Изменение'), ('delta_pct', 'Изменение в процентах')]:
            table(label, [data[section]] if data[section] else [], sales.METRICS)
        table('По площадкам', [dict(provider=r['provider'], **r['current'], share=r['share']) for r in data['providers']], ['provider', *sales.METRICS, 'share'])
        table('По дням', [dict(day=r['day'], provider=r['provider'], **r['metrics']) for r in data['daily']], ['day', 'provider', *sales.METRICS])
    elif body.tab == 'trends':
        data = sales.trends(db, user, window, body.provider, comparison)
        for key, label in [('growing', 'Рост'), ('falling', 'Падение')]:
            ws = table(label, data[key], ['name', 'code', 'current', 'previous', 'delta', 'delta_pct'])
            for row in ws.iter_rows(min_row=2, min_col=3, max_col=5):
                for cell in row:
                    if isinstance(cell.value, (int, float, Decimal)): cell.number_format = MONEY
        for key, label in [('weekly', 'По неделям'), ('monthly', 'По месяцам'), ('categories', 'По категориям')]: breakdown(label, data[key])
    elif body.tab == 'abc':
        data = sales.abc(db, user, window, body.provider)
        table('ABC', data['items'], ['name', 'code', 'revenue', 'units', 'abc', 'profit', 'profit_abc', 'share'])
        table('ABC по площадкам', data['matrix'], ['provider', 'abc', 'count'])
    elif body.tab == 'geo':
        data = sales.geo(db, user, window, body.provider)
        for key, label in [('countries', 'Страны'), ('regions', 'Регионы'), ('warehouses', 'Склады')]:
            table(label, data.get(key, []), ['name', 'units', 'returns', 'share'])
    elif body.tab == 'funnel':
        provider = 'wb' if body.provider == 'all' else body.provider
        data = sales.funnel(db, user, window, provider, comparison)
        stages = {'viewCount': 'Показы', 'openCount': 'Переходы', 'cartCount': 'В корзину', 'orderCount': 'Заказы', 'buyoutCount': 'Выкупы'}
        table('Воронка', [dict(name=name, current=data['current'].get(k), previous=data['previous'].get(k)) for k, name in stages.items()], ['name', 'current', 'previous'])
        conditions.append(('Доступный период воронки', data.get('period')))
    elif body.tab == 'prices':
        data = sales.prices(db, user, window, body.provider)
        table('Цены и акции', data['items'], ['name', 'provider', 'price', 'buyer_price', 'index', 'discount', 'promotion'])
        table('Эффект цены', data['effects'], ['name', 'provider', 'day', 'before', 'after', 'units_change', 'revenue_change', 'conclusion'])
        conditions.append(('Источник', data['snapshot_reason']))
    elif body.tab == 'ads':
        data = sales.ads(db, user, window, body.provider)
        table('Реклама · итого', [data['summary']], ['spend', 'revenue', 'orders', 'views', 'clicks', 'drr'])
        for key, label in [('campaigns', 'Кампании'), ('items', 'Товары')]:
            table(label, data[key], ['name', 'spend', 'revenue', 'drr', 'orders', 'views', 'clicks'])
    elif body.tab == 'signals':
        from . import sales_decisions
        data = source.signals(db, user, window, body.provider)
        rows = []
        for row in data['items']:
            values = {}
            for key in ['net_revenue', 'net_units', 'ad_spend', 'ad_orders', 'drr']:
                complete = row['observation']['ads_complete'] if key.startswith('ad_') else row['observation']['sales_complete']
                if key == 'drr': complete = row['observation']['sales_complete'] and row['observation']['ads_complete']
                values[key] = core.measure(row['observation'].get(key), complete,
                    reason='нет данных: источник наблюдений неполон')
            rows.append(dict(name=row['name'], provider=row['provider'], **values))
        table('Наблюдения', rows, ['name', 'provider', 'net_revenue', 'net_units', 'ad_spend', 'ad_orders', 'drr'])
        # Export every decision, not just the first page of history.
        offset, rows = 0, []
        while True:
            page = sales_decisions.listing(db, user, 100, offset)
            rows.extend(page['items'])
            if not page['has_more']: break
            offset += 100
        table('Решения', rows, ['name', 'provider', 'kind', 'status', 'note', 'task_id'])
        for key, title in [('drops', 'Продажи упали'), ('growth', 'Продажи растут'), ('stockouts', 'Нет остатка'), ('own_stock', 'Свой склад'), ('one_region', 'Один регион')]:
            table(title, data['weekly'][key], ['name', 'code', 'before', 'after', 'percent', 'provider', 'available', 'daily', 'top_region', 'deficit_regions', 'causes'])
        conditions.append(('Период недельных сигналов', data['weekly']['period']))
        from .platform_sales_focus import overview as focus
        focus_rows = [dict(name=c['title'], metric=m['label'], value=Decimal(m['value']) if m['value'] is not None else m['reason'],
                          unit=m['unit'], reason=m['reason'], period=c['period']) for c in focus(db, user)['items'] for m in c['metrics']]
        ws = table('Недельный фокус', focus_rows, ['name', 'metric', 'value', 'unit', 'reason', 'period'])
        for row in ws.iter_rows(min_row=2):
            if row[3].value == '₽' and isinstance(row[2].value, (Decimal, int, float)): row[2].number_format = MONEY
    else:
        from . import competition
        data = competition.overview(db, user)
        rows = [r for r in data['items'] if body.provider == 'all' or r['provider'] == body.provider]
        table('Конкуренты', [dict(r, benchmark=r['benchmark']['price']) for r in rows], ['name', 'provider', 'current_price', 'benchmark', 'fresh', 'captured_at'])
        table('Наблюдения конкурентов', [dict(name=r['name'], **w, **{k: (w['latest'] or {}).get(k) for k in ['observed_at', 'price', 'condition', 'available']}) for r in rows for w in r['watches']],
              ['name', 'seller', 'region', 'price', 'equivalent_price', 'gap_percent', 'fresh', 'comparable', 'observed_at', 'condition', 'available'])
        conditions.append(('Источник', 'Текущий загруженный снимок; период продаж не изменяет цены конкурентов.'))
    for key, val in data.items():
        if key == 'reason' or key.endswith('_reason'):
            if val: conditions.append(('Примечание', val))
    return finish(db, user, book, 'sales-'+body.tab+'.xlsx', conditions)


def report_sheet(book, db, user, query, title):
    data = reports_v3.execute(db, user, query)
    catalog = reports_v3.catalog(db, user, query.source)
    labels = {r['key']: r['name'] for r in catalog['metrics']+catalog['dimensions']}
    columns = [*query.dimensions, *query.metrics]
    money = {r['key'] for r in catalog['metrics'] if r['unit'] == '₽'}
    currency_columns = set(query.metrics) & money
    if query.compare:
        for key in query.metrics:
            for suffix, label in [('previous', 'предыдущий период'), ('delta', 'изменение')]:
                columns.append(key+'__'+suffix)
                labels[key+'__'+suffix] = labels[key]+' · '+label
                if key in money: currency_columns.add(key+'__'+suffix)
    partial = []
    for key in query.metrics:
        if any(not row['metrics'][key]['complete'] for row in [*data['rows'], data['totals']]):
            meta = []
            for suffix, label in [('known', 'известная часть'), ('reason', 'причина неполноты')]:
                extra = key+'__'+suffix
                while extra in columns: extra += '_'
                columns.append(extra); labels[extra] = labels[key]+' · '+label; meta.append(extra)
            partial.append((key, *meta))
            if key in money: currency_columns.add(meta[0])
    rows = []
    for row in [*data['rows'], data['totals']]:
        flat = {**row['dimensions'], **row['metrics']}
        if row is data['totals'] and query.dimensions: flat[query.dimensions[0]] = 'Итого'
        for key in query.metrics:
            if query.compare:
                flat[key+'__previous'] = (row.get('previous') or {}).get(key)
                delta = (row.get('delta') or {}).get(key)
                flat[key+'__delta'] = Decimal(str(delta)) if delta is not None else None
        for key, known_key, reason_key in partial:
            metric = row['metrics'][key]
            known = metric.get('known_value') if metric.get('known_value') is not None else metric.get('value')
            flat[known_key] = Decimal(str(known)) if known is not None else ''
            flat[reason_key] = metric.get('reason') or ('' if metric['complete'] else 'нет данных: показатель неполон')
        rows.append(flat)
    ws = sheet(book, title, rows, columns, labels)
    for i, key in enumerate(columns, 1):
        if key in currency_columns:
            for cells in ws.iter_cols(min_col=i, max_col=i, min_row=2):
                for cell in cells:
                    if isinstance(cell.value, (int, float, Decimal)): cell.number_format = MONEY
    return [('Отчёт', title), ('Период с', query.period.since), ('Период по', query.period.until),
        ('Запрос и фильтры', query.model_dump(mode='json')), ('Всего строк', data['row_count']),
        ('Строки ограничены как на экране', data['truncated']), ('Примечания', data['notes'])]


def report_export(db, user, query=None, identity=None, dashboard=False):
    book = workbook()
    conditions = [('Время расчёта', now().replace(tzinfo=None)), ('Автор', user['id'])]
    if identity:
        obj = reports_v3.document(db, user, Dashboard if dashboard else SavedReport, identity)
        if dashboard:
            for i, widget in enumerate(obj.widgets, 1):
                report = reports_v3.document(db, user, SavedReport, widget['report_id'])
                conditions += report_sheet(book, db, user, Query.model_validate(report.query), str(i)+' '+report.name)
        else:
            conditions += report_sheet(book, db, user, Query.model_validate(obj.query), obj.name)
    else:
        conditions += report_sheet(book, db, user, query, 'Отчёт')
    return finish(db, user, book, 'dashboard.xlsx' if dashboard else 'report.xlsx', conditions)
