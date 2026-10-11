"""Sales snapshots separated by tenant and configured account, exact money."""
import asyncio
import hashlib
import json
import os
import sqlite3
import uuid
from threading import Lock
from zoneinfo import ZoneInfo
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from ..connectors.http import ConnectorError, RateLimitError, ResponseError
from ..connectors.marketplace_sales import configured, sales_pages, product_names

PROVIDERS = ('wb', 'ozon')
JOBS = {}
JOB_LOCK = Lock()
NOTES = {
    'wb': 'WB: дата продажи/возврата, время Москвы. Сумма — priceWithDisc, цена со скидкой продавца до удержаний WB. Данные могут уточняться площадкой; история API ограничена 90 днями.',
    'ozon': 'Ozon: дата начисления из API, цена продавца seller_price × количество. Учтены только товарные начисления с ценой продажи; доставка, комиссии и прочие услуги исключены. Возвраты — отрицательные товарные начисления. Это не дата заказа и не сумма выплаты.',
}


def today():
    return datetime.now(ZoneInfo('Europe/Moscow')).date()


def valid_period(since, until):
    if since > until or (until - since).days > 30:
        raise ValueError('Выберите период от 1 до 31 дня.')
    if until > today():
        raise ValueError('Конец периода не может быть в будущем.')


def account_id(provider):
    names = ('WB_API_TOKEN',) if provider == 'wb' else ('OZON_CLIENT_ID', 'OZON_API_KEY')
    value = '\0'.join(os.getenv(name, '') for name in names)
    return hashlib.sha256(value.encode()).hexdigest()


def connection():
    path = Path(os.getenv('MARKETPLACE_REPORTS_DB', 'marketplace-reports.sqlite3'))
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.touch(mode=0o600)
    db = sqlite3.connect(path, timeout=10)
    db.execute('''CREATE TABLE IF NOT EXISTS marketplace_reports (
        tenant TEXT NOT NULL, account TEXT NOT NULL, provider TEXT NOT NULL,
        since TEXT NOT NULL, until TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY (tenant, account, provider, since, until))''')
    db.execute('''CREATE TABLE IF NOT EXISTS marketplace_report_limits (
        tenant TEXT NOT NULL, account TEXT NOT NULL, provider TEXT NOT NULL,
        next_retry_at TEXT NOT NULL, PRIMARY KEY (tenant, account, provider))''')
    db.execute('''CREATE TABLE IF NOT EXISTS marketplace_product_names (
        tenant TEXT NOT NULL, account TEXT NOT NULL, provider TEXT NOT NULL,
        sku TEXT NOT NULL, name TEXT NOT NULL, article TEXT NOT NULL,
        PRIMARY KEY (tenant, account, provider, sku))''')
    return db


def set_cooldown(tenant, provider, seconds):
    until = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    db = connection()
    try:
        with db:
            db.execute('INSERT OR REPLACE INTO marketplace_report_limits VALUES (?, ?, ?, ?)',
                       (tenant, account_id(provider), provider, until.isoformat()))
    finally:
        db.close()


def cooldown(db, tenant, provider):
    row = db.execute('SELECT next_retry_at FROM marketplace_report_limits WHERE tenant=? AND account=? AND provider=?',
                     (tenant, account_id(provider), provider)).fetchone()
    if row and datetime.fromisoformat(row[0]) > datetime.now(timezone.utc):
        return row[0]
    return None


def save_report(tenant, provider, since, until, report):
    db = connection()
    try:
        with db:
            db.execute('INSERT OR REPLACE INTO marketplace_reports VALUES (?, ?, ?, ?, ?, ?)',
                       (tenant, account_id(provider), provider, str(since), str(until), json.dumps(report, ensure_ascii=False)))
    finally:
        db.close()


def save_product_names(tenant, provider, names):
    db = connection()
    try:
        with db:
            db.executemany('INSERT OR REPLACE INTO marketplace_product_names VALUES (?, ?, ?, ?, ?, ?)',
                           [(tenant, account_id(provider), provider, sku, item['name'], item['article'])
                            for sku, item in names.items()])
    finally:
        db.close()


def apply_product_names(db, tenant, provider, report):
    if report is None:
        return None
    names = {sku: (name, article) for sku, name, article in db.execute(
        'SELECT sku, name, article FROM marketplace_product_names WHERE tenant=? AND account=? AND provider=?',
        (tenant, account_id(provider), provider))}
    for product in report['products']:
        if product['sku'] in names:
            product['name'], product['article'] = names[product['sku']]
            product['name_source'] = 'product_card'
    return report


def read_reports(tenant, since, until):
    db = connection()
    try:
        result = []
        for provider in PROVIDERS:
            row = db.execute('SELECT payload FROM marketplace_reports WHERE tenant=? AND account=? AND provider=? AND since=? AND until=?',
                             (tenant, account_id(provider), provider, str(since), str(until))).fetchone()
            result.append({'provider': provider, 'configured': configured(provider), 'report': apply_product_names(db, tenant, provider, json.loads(row[0]) if row else None),
                           'next_retry_at': cooldown(db, tenant, provider)})
        return {'since': str(since), 'until': str(until), 'sources': result}
    finally:
        db.close()


def latest_report_period(tenant):
    db = connection()
    try:
        row = db.execute(
            '''SELECT since, until FROM marketplace_reports
               WHERE tenant=? AND until<=? AND
               ((provider='wb' AND account=?) OR (provider='ozon' AND account=?))
               GROUP BY since, until
               ORDER BY until DESC, COUNT(DISTINCT provider) DESC, since DESC LIMIT 1''',
            (tenant, str(today()), account_id('wb'), account_id('ozon'))).fetchone()
        return {'since': row[0], 'until': row[1]} if row else None
    finally:
        db.close()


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
