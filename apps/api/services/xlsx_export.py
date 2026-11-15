"""Shared, bounded XLSX writer. Services return bytes and a filename.

JSON/base64 and binary HTTP responses are transport adapters over that result.
The caller keeps source authorization; finish records only successful exports.
"""
import base64
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from io import BytesIO
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Response
from fastapi.encoders import jsonable_encoder
from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import select

from ..models import now
from ..workspace_models import Employee
from .audit import log

MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
MONEY = '#,##0.00\\ "₽"'
NUMBER = '#,##0.00'
# Source percentages are already in percentage points (12.34 means 12.34%).
PERCENT = '0.00" %"'
DATE = 'dd.mm.yyyy'
DATETIME = 'dd.mm.yyyy hh:mm:ss'
ZONE = ZoneInfo('Europe/Moscow')
MAX_ROWS = 20_000
MAX_BYTES = 5 * 1024 * 1024
CONDITIONS = 'Условия выгрузки'

LABELS = {
    'provider': 'Площадка', 'q': 'Поиск', 'category': 'Категория', 'review': 'Требует проверки',
    'entry_kind': 'Назначение', 'role': 'Роль', 'assignee': 'Исполнитель', 'status': 'Статус',
    'priority': 'Приоритет', 'source': 'Источник', 'due': 'Срок', 'month': 'Месяц',
    'period': 'Период', 'since': 'Период с', 'until': 'Период по', 'months': 'Месяцы',
    'kind': 'Вид', 'report': 'Отчёт', 'account_id': 'Кабинет', 'ids': 'Выбранные объекты',
    'include_cost': 'Включая себестоимость', 'compare': 'Сравнение', 'breakdown': 'Разрез',
    'sort': 'Сортировка', 'tab': 'Раздел', 'dimensions': 'Измерения', 'metrics': 'Показатели',
    'filters': 'Фильтры', 'limit': 'Предел строк', 'cursor': 'Продолжение', 'offset': 'Смещение',
    'due_from': 'Срок с', 'due_until': 'Срок по', 'scope': 'Область', 'assignee_id': 'Исполнитель',
    'overdue': 'Просроченные', 'queries': 'Запросы', 'id': 'Объект', 'snapshot': 'Снимок экрана',
    'op': 'Условие', 'value': 'Значение', 'field': 'Поле', 'key': 'Поле',
    'revenue': 'Выручка', 'units': 'Продано, шт.', 'warehouse': 'Склад',
}
WORDS = {
    'all': 'Все', 'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет',
    'head': 'Руководитель', 'marketplace_manager': 'Менеджер маркетплейсов', 'designer': 'Дизайнер',
    'previous_period': 'Предыдущий период', 'previous_year': 'Предыдущий год', 'none': 'Без сравнения',
    'sku': 'Товар', 'category': 'Категория', 'day': 'День', 'week': 'Неделя', 'month': 'Месяц',
    'fees': 'Удержания', 'products': 'Товары', 'reports': 'Отчёты', 'operations': 'Операции',
    'pnl': 'P&L', 'structure': 'Структура расходов', 'unit': 'Юнит-экономика',
    'expenses': 'Журнал расходов', 'calendar': 'План ДДС', 'high': 'Высокий', 'normal': 'Обычный',
    'opex': 'Операционные расходы', 'salary': 'Зарплата', 'tax': 'Налоги',
    'financial_expense': 'Финансовые расходы', 'cogs_payment': 'Оплата товара',
    'marketplace_income': 'Поступление от площадки', 'other_income': 'Прочие доходы',
    'transfer': 'Перевод', 'financing': 'Кредиты и займы', 'unclassified': 'Не классифицировано',
    'mine': 'Мои', 'team': 'Команда', 'active': 'Активные', 'open': 'Открыта',
    'in_progress': 'В работе', 'waiting': 'Ожидает', 'done': 'Выполнена', 'cancelled': 'Отменена',
    'due': 'По сроку', 'priority': 'По приоритету', 'newest': 'Сначала новые', 'manual': 'Вручную',
    'system': 'Системные данные', 'source': 'Как в источнике', 'name': 'По названию',
    'net_amount': 'По сумме за вычетом возвратов', 'sales_quantity': 'По количеству продаж',
    'returns_quantity': 'По количеству возвратов', 'returns_share': 'По доле возвратов',
    'revenue': 'Выручка', 'units': 'Продано, шт.', 'orders': 'Заказы', 'returns': 'Возвраты',
    'commission': 'Комиссия', 'logistics': 'Логистика', 'storage': 'Хранение', 'ads': 'Реклама',
    'cogs': 'Себестоимость', 'profit_known': 'Валовая прибыль', 'margin': 'Маржа', 'drr': 'ДРР',
    'rent': 'Аренда', 'eq': 'Равно', 'ne': 'Не равно', 'in': 'В списке', 'gte': 'Не меньше', 'lte': 'Не больше',
}


def local_datetime(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    # Naive core timestamps represent UTC, including SQLite's DateTime values.
    return value.replace(tzinfo=timezone.utc).astimezone(ZONE).replace(tzinfo=None) if value.tzinfo is None else value.astimezone(ZONE).replace(tzinfo=None)


def human(value):
    if value is None or value == '':
        return 'Не задано'
    if isinstance(value, bool):
        return 'Да' if value else 'Нет'
    if isinstance(value, datetime):
        return local_datetime(value).strftime('%d.%m.%Y %H:%M:%S МСК')
    if isinstance(value, date):
        return value.strftime('%d.%m.%Y')
    if isinstance(value, dict):
        return '; '.join(f'{LABELS.get(k, k)}: {human(v)}' for k, v in value.items()) or 'Не заданы'
    if isinstance(value, (list, tuple)):
        return ', '.join(human(v) for v in value) or 'Не заданы'
    return WORDS.get(str(value), str(value))


def filename(section, object_name, period):
    def part(value):
        return re.sub(r'[\s\\/:*?"<>|\x00-\x1f]+', '-', str(value)).strip('.-')[:100] or 'данные'
    return '-'.join(part(v) for v in (section, object_name, period)) + '.xlsx'


def check_rows(count, limit=None):
    limit = MAX_ROWS if limit is None else min(limit, MAX_ROWS)
    if count > limit:
        raise HTTPException(422, f'Выгрузка превышает {limit:,} строк. Сократите период или уточните фильтры.'.replace(',', ' '))


def workbook():
    book = Workbook()
    book.remove(book.active)
    return book


def cell_value(cell, value, kind=None):
    if value is None:
        value = 'нет данных'
    if isinstance(value, datetime):
        value = local_datetime(value)
    if isinstance(value, (dict, list, tuple)):
        value = human(value)
    if kind in ('money', 'number', 'percent') and value != '':
        try:
            numeric = Decimal(str(value))
            if numeric.is_finite():
                value = numeric
        except (InvalidOperation, ValueError, TypeError):
            pass  # Unknown/missing values stay literal, never become zero.
    if isinstance(value, str) and len(value) > 32767:
        raise HTTPException(422, 'Текст ячейки превышает 32 767 символов. Сократите данные.')
    cell.value = value
    if isinstance(value, str):
        cell.data_type = 's'
    elif isinstance(value, datetime):
        cell.number_format = DATETIME
    elif isinstance(value, date):
        cell.number_format = DATE
    elif kind in ('money', 'number', 'percent'):
        cell.number_format = {'money': MONEY, 'number': NUMBER, 'percent': PERCENT}[kind]


def sheet(book, title, rows, columns, labels=None, *, kinds=None, conditions_sheet=False):
    name = re.sub(r'[\\/*?:\[\]]', ' ', title)[:31] or 'Данные'
    if name.casefold() == CONDITIONS.casefold() and not conditions_sheet:
        name = 'Данные отчёта'
    ws = book.create_sheet(name)
    for i, key in enumerate(columns, 1):
        cell_value(ws.cell(1, i), (labels or {}).get(key, key))
        ws.cell(1, i).font = Font(bold=True)
    prior = sum(max(0, page.max_row - 1) for page in book if page is not ws)
    size = 0
    for r, row in enumerate(rows, 2):
        if not conditions_sheet:
            check_rows(prior + r - 1)
        values = [row.get(key) for key in columns] if isinstance(row, dict) else row
        for c, (key, value) in enumerate(zip(columns, values), 1):
            size += len(str(value).encode('utf-8'))
            if size > MAX_BYTES:
                raise HTTPException(422, 'Выгрузка превышает 5 МиБ. Сократите период или уточните фильтры.')
            cell_value(ws.cell(r, c), value, (kinds or {}).get(key))
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(55, max(18, len(str(col[0].value or '')) + 2))
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = '1:1'
    return ws


@dataclass(frozen=True)
class Export:
    content: bytes
    filename: str

    def json(self):
        return {'filename': self.filename, 'content_base64': base64.b64encode(self.content).decode()}

    def response(self):
        return Response(self.content, media_type=MIME, headers={
            'Content-Disposition': 'attachment; filename="export.xlsx"; filename*=UTF-8\'\'' + quote(self.filename),
            'Cache-Control': 'no-store',
        })


def finish(db, user, book, name, conditions, *, action, filters=None, detail=None, row_limit=None):
    if not action.endswith('.exported'):
        raise ValueError('Export audit action must end in .exported')
    row_count = sum(max(0, page.max_row - 1) for page in book)
    check_rows(row_count, row_limit)
    author = db.scalar(select(Employee.name).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id']))
    author = author or user.get('name') or 'Имя автора не указано'
    entries = list(conditions.items()) if isinstance(conditions, dict) else list(conditions)
    entries = [(LABELS.get(k, k), v if isinstance(v, date) else human(v)) for k, v in entries]
    if not any(k.startswith('Период') for k, _ in entries):
        entries.insert(0, ('Период', 'Текущее состояние'))
    if row_count == 0:
        entries.append(('Причина отсутствия данных', 'Источник не содержит строк с выбранными фильтрами'))
    entries += [('Фильтры', human(filters or {})), ('Автор', author), ('Время МСК', now()), ('Количество строк', row_count)]
    sheet(book, CONDITIONS, entries, ['parameter', 'value'], {'parameter': 'Условие', 'value': 'Значение'}, conditions_sheet=True)
    size = 0
    # Also normalize workbooks loaded from legacy catalog source projections.
    for page in book:
        for row in page:
            for cell in row:
                size += len(str(cell.value or '').encode('utf-8'))
                if size > MAX_BYTES:
                    raise HTTPException(422, 'Выгрузка превышает 5 МиБ. Сократите период или уточните фильтры.')
                if isinstance(cell.value, str):
                    cell.data_type = 's'
    output = BytesIO()
    book.save(output)
    if output.tell() > MAX_BYTES:
        raise HTTPException(422, 'Выгрузка превышает 5 МиБ. Сократите период или уточните фильтры.')
    log(db, user, action, jsonable_encoder({**(detail or {}), 'filename': name, 'filters': filters or {},
        'row_count': row_count, 'sheets': book.sheetnames}))
    db.commit()
    return Export(output.getvalue(), name)
