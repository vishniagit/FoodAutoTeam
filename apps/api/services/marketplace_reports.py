"""Sales snapshots separated by tenant and configured account, exact money."""
import asyncio
import hashlib
import json
import os
import uuid
from threading import Lock
from zoneinfo import ZoneInfo
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy import select, func, and_, or_
from .marketplace_report_store import connection, upsert
from ..marketplace_report_models import reports as report_table, limits as limit_table, names as name_table

from ..connectors.http import ConnectorError, RateLimitError, ResponseError
from ..connectors.marketplace_sales import configured, sales_pages, product_names

PROVIDERS = ('wb', 'ozon')
OPERATING_PROVIDERS = (*PROVIDERS, 'ym')
JOBS = {}
JOB_LOCK = Lock()
NOTES = {
    'wb': 'WB: дата продажи/возврата, время Москвы. Сумма — priceWithDisc, цена со скидкой продавца до удержаний WB. Данные могут уточняться площадкой; история API ограничена 90 днями.',
    'ozon': 'Ozon: дата начисления из API, цена продавца seller_price × количество. Учтены только товарные начисления с ценой продажи; доставка, комиссии и прочие услуги исключены. Возвраты — отрицательные товарные начисления. Это не дата заказа и не сумма выплаты.',
    'ym': 'Яндекс Маркет: месячный отчёт по реализации. Продажи — по дате доставки, возвраты — по дате приёма возврата складом/СЦ. Суммы с НДС и скидками из отчёта, до удержаний. Заказы, невыкупы и банковские платежи не считаются продажами.',
}


def today():
    return datetime.now(ZoneInfo('Europe/Moscow')).date()


def valid_period(since, until):
    if since > until or (until - since).days > 30:
        raise ValueError('Выберите период от 1 до 31 дня.')
    if until > today():
        raise ValueError('Конец периода не может быть в будущем.')


def account_id(provider):
    if provider == 'ym':
        return hashlib.sha256(os.getenv('YANDEX_BUSINESS_ID', '').encode()).hexdigest()
    names = ('WB_API_TOKEN',) if provider == 'wb' else ('OZON_CLIENT_ID', 'OZON_API_KEY')
    value = '\0'.join(os.getenv(name, '') for name in names)
    return hashlib.sha256(value.encode()).hexdigest()


def scope(table, tenant, provider):
    return and_(table.c.tenant == tenant, table.c.account == account_id(provider), table.c.provider == provider)


def set_cooldown(tenant, provider, seconds):
    until = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    with connection() as db, db.begin():
        upsert(db, limit_table, {'tenant': tenant, 'account': account_id(provider), 'provider': provider, 'next_retry_at': until.isoformat()})


def cooldown(db, tenant, provider):
    value = db.scalar(select(limit_table.c.next_retry_at).where(scope(limit_table, tenant, provider)))
    return value if value and datetime.fromisoformat(value) > datetime.now(timezone.utc) else None


def save_report(tenant, provider, since, until, report):
    with connection() as db, db.begin():
        upsert(db, report_table, {'tenant': tenant, 'account': account_id(provider), 'provider': provider,
                                'since': str(since), 'until': str(until), 'payload': json.dumps(report, ensure_ascii=False)})


def save_product_names(tenant, provider, names):
    with connection() as db, db.begin():
        upsert(db, name_table, [{'tenant': tenant, 'account': account_id(provider), 'provider': provider,
                                'sku': sku, 'name': item['name'], 'article': item['article']} for sku, item in names.items()])


def apply_product_names(db, tenant, provider, report):
    if report is None:
        return None
    names = {sku: (name, article) for sku, name, article in db.execute(
        select(name_table.c.sku, name_table.c.name, name_table.c.article).where(scope(name_table, tenant, provider)))}
    for product in report['products']:
        if product['sku'] in names:
            product['name'], product['article'] = names[product['sku']]
            product['name_source'] = 'product_card'
    return report


def read_reports(tenant, since, until):
    with connection() as db:
        result = []
        for provider in PROVIDERS:
            payload = db.scalar(select(report_table.c.payload).where(scope(report_table, tenant, provider),
                                report_table.c.since == str(since), report_table.c.until == str(until)))
            result.append({'provider': provider, 'configured': configured(provider),
                           'report': apply_product_names(db, tenant, provider, json.loads(payload) if payload else None),
                           'next_retry_at': cooldown(db, tenant, provider)})
        return {'since': str(since), 'until': str(until), 'sources': result}


def latest_report_period(tenant):
    with connection() as db:
        row = db.execute(select(report_table.c.since, report_table.c.until).where(
            report_table.c.tenant == tenant, report_table.c.until <= str(today()),
            or_(and_(report_table.c.provider == 'wb', report_table.c.account == account_id('wb')),
                and_(report_table.c.provider == 'ozon', report_table.c.account == account_id('ozon'))),
        ).group_by(report_table.c.since, report_table.c.until).order_by(
            report_table.c.until.desc(), func.count(func.distinct(report_table.c.provider)).desc(), report_table.c.since.desc()).limit(1)).first()
        return {'since': row[0], 'until': row[1]} if row else None


def money(value, *, round_value=True):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or abs(amount) > Decimal('1000000000000'):
            raise ValueError
        return amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if round_value else amount
    except (InvalidOperation, ValueError, TypeError):
        raise ResponseError('invalid_sales_amount') from None


WB_OPERATIONS = {'S': 'sale', 'B': 'sale', 'R': 'return', 'A': 'return'}


def wb_rows(raw, since, until):
    seen = {}
    for item in raw:
        day = str(item.get('date', ''))[:10]
        try:
            parsed = date.fromisoformat(day)
        except ValueError:
            raise ResponseError('invalid_sales_date') from None
        if not since <= parsed <= until:
            continue
        identity = item.get('saleID')
        if not isinstance(identity, str) or not identity:
            raise ResponseError('unknown_wb_operation')
        # saleID prefix: S sale, R return, A sale reversal, B return reversal,
        # D surcharge. A reversal moves units like the opposite operation; a
        # surcharge is money only and is not a sale of goods.
        if identity[0] == 'D':
            continue
        kind = WB_OPERATIONS.get(identity[0])
        if kind is None:
            raise ResponseError('unknown_wb_operation')
        sku = str(item.get('nmId') or '')
        if not sku:
            raise ResponseError('missing_sales_sku')
        amount = abs(money(item.get('priceWithDisc')))
        record = {'day': day, 'sku': sku, 'article': str(item.get('supplierArticle') or ''),
                  'name': str(item.get('subject') or ''), 'kind': kind,
                  'quantity': 1, 'amount': amount}
        key = (identity, sku, str(item.get('barcode') or ''))
        previous = seen.get(key)
        changed = str(item.get('lastChangeDate') or '')
        if previous is None or changed >= previous[0]:
            seen[key] = (changed, record)
    return [value[1] for value in seen.values()]


def ozon_rows(raw, since, until):
    # Accrual IDs identify whole operations, not accrual type IDs. Deduplicate
    # at that level; one operation may contain multiple entries of one SKU.
    seen = {}
    for item in raw:
        identity = item.get('accrual_id')
        if identity in (None, ''):
            raise ResponseError('missing_ozon_operation_id')
        day = str(item.get('date', ''))[:10]
        try:
            parsed = date.fromisoformat(day)
        except ValueError:
            raise ResponseError('invalid_sales_date') from None
        if since <= parsed <= until:
            seen[str(identity)] = item
    records = []
    for item in seen.values():
        for product in (item.get('posting') or {}).get('products', []):
            price = (product.get('commission') or {}).get('seller_price')
            if not price:
                continue  # Delivery-only postings have no sale revenue.
            if price.get('currency') != 'RUB':
                raise ResponseError('unsupported_sales_currency')
            amount = money(price.get('amount'), round_value=False)
            quantity = product.get('quantity')
            if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity == 0:
                raise ResponseError('missing_sales_quantity')
            sku = str(product.get('sku') or '')
            if not sku:
                raise ResponseError('missing_sales_sku')
            is_return = amount < 0 or quantity < 0
            records.append({'day': str(item['date'])[:10], 'sku': sku, 'article': '',
                            'name': str(product.get('name') or ''), 'kind': 'return' if is_return else 'sale',
                            'quantity': abs(quantity), 'amount': money(abs(amount) * abs(quantity))})
    return records


def empty_totals():
    return {'sales_quantity': 0, 'returns_quantity': 0, 'sales_amount': Decimal(0), 'returns_amount': Decimal(0)}


def add(bucket, record):
    kind = 'returns' if record['kind'] == 'return' else 'sales'
    bucket[kind + '_quantity'] += record['quantity']
    bucket[kind + '_amount'] += record['amount']


def serialize(bucket):
    return {**bucket, 'sales_amount': format(bucket['sales_amount'], '.2f'),
            'returns_amount': format(bucket['returns_amount'], '.2f'),
            'net_quantity': bucket['sales_quantity'] - bucket['returns_quantity'],
            'net_amount': format(bucket['sales_amount'] - bucket['returns_amount'], '.2f')}


def build_report(provider, raw, since, until):
    records = (wb_rows if provider == 'wb' else ozon_rows)(raw, since, until)
    totals, daily, products = empty_totals(), {}, {}
    for record in records:
        add(totals, record)
        add(daily.setdefault(record['day'], empty_totals()), record)
        product = products.setdefault(record['sku'], {**empty_totals(), 'sku': record['sku'],
                                                     'article': record['article'], 'name': record['name']})
        add(product, record)
    return {'provider': provider, 'since': str(since), 'until': str(until),
            'updated_at': datetime.now(timezone.utc).isoformat(), 'notes': NOTES[provider],
            'totals': serialize(totals), 'operation_count': len(records),
            'daily': [{'day': day, **serialize(values)} for day, values in sorted(daily.items())],
            'products': [serialize(values) for values in sorted(products.values(), key=lambda row: row['sales_amount'] - row['returns_amount'], reverse=True)]}


def error_message(error):
    if isinstance(error, ConnectorError):
        if error.status in (401, 403):
            return 'Ключ отклонён или не имеет права на чтение отчёта.'
        if error.status == 429:
            seconds = getattr(error, 'retry_after', 60)
            return f'Площадка ограничила запросы. Повторите через {max(1, (seconds + 59) // 60)} мин.'
        if error.status == 404:
            return 'Метод площадки недоступен; требуется проверить версию API.'
        return {'credentials_missing': 'Ключ API не заполнен.',
                'wb_history_limit': 'API WB хранит продажи только за последние 90 дней.',
                'missing_sales_quantity': 'Площадка не вернула количество товаров; отчёт не сохранён.',
                'unsupported_sales_currency': 'В ответе есть валюта, отличная от RUB; отчёт не сохранён.',
                'network_unavailable': 'Нет связи с API площадки.'}.get(error.code, 'Ответ площадки не прошёл проверку. Отчёт не сохранён.')
    if isinstance(error, TimeoutError):
        return 'Загрузка заняла более 15 минут. Сократите период и повторите.'
    return 'Не удалось загрузить отчёт. Предыдущие сохранённые данные не изменены.'


def start_job(tenant, since, until, providers):
    with JOB_LOCK:
        return _start_job(tenant, since, until, providers)


def _start_job(tenant, since, until, providers):
    for job in JOBS.values():
        if job['tenant'] == tenant and job['status'] in ('queued', 'running'):
            return job, False
    if len(JOBS) >= 100:
        for key in list(JOBS):
            if JOBS[key]['status'] not in ('queued', 'running'):
                del JOBS[key]
    job = {'id': str(uuid.uuid4()), 'tenant': tenant, 'since': str(since), 'until': str(until),
           'providers': providers, 'status': 'queued', 'progress': 'Ожидает запуска', 'results': {}}
    JOBS[job['id']] = job
    return job, True


def public_job(job):
    return {key: value for key, value in job.items() if key != 'tenant'}


async def run_job(job):
    job['status'] = 'running'
    since, until = date.fromisoformat(job['since']), date.fromisoformat(job['until'])

    async def load(provider):
        raw = []

        async def progress(message):
            job['progress'] = message

        try:
            db = connection()
            try:
                next_retry_at = cooldown(db, job['tenant'], provider)
            finally:
                db.close()
            if next_retry_at:
                error = RateLimitError('source_cooldown', 429)
                error.retry_after = max(1, int((datetime.fromisoformat(next_retry_at) - datetime.now(timezone.utc)).total_seconds()))
                raise error
            if provider == 'wb' and (today() - since).days >= 90:
                raise ResponseError('wb_history_limit')
            async with asyncio.timeout(900):
                async for rows in sales_pages(provider, since, until, progress):
                    raw.extend(rows)
                    if len(raw) > 1_000_000:
                        raise ResponseError('report_size_limit')
                report = build_report(provider, raw, since, until)
                try:
                    async with asyncio.timeout(60):
                        names = await product_names(provider, [item['sku'] for item in report['products']])
                    save_product_names(job['tenant'], provider, names)
                except (ConnectorError, TimeoutError, ValueError, TypeError):
                    # Card permissions and limits are independent of finance.
                    # A missing title must never discard verified sales totals.
                    report['notes'] += ' Названия части товаров недоступны в API карточек.'
                db = connection()
                try:
                    apply_product_names(db, job['tenant'], provider, report)
                finally:
                    db.close()
                save_report(job['tenant'], provider, since, until, report)
            job['results'][provider] = {'ok': True, 'operations': report['operation_count']}
        except Exception as error:
            if isinstance(error, RateLimitError) and error.code != 'source_cooldown':
                set_cooldown(job['tenant'], provider, getattr(error, 'retry_after', 60))
            job['results'][provider] = {'ok': False, 'error': error_message(error)}

    await asyncio.gather(*(load(provider) for provider in job['providers']))
    success = sum(result['ok'] for result in job['results'].values())
    job['status'] = 'done' if success == len(job['providers']) else 'partial' if success else 'failed'
    job['progress'] = 'Загрузка завершена'
