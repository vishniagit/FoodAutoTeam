"""Report marketplace capture status, stock and profitability."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import func, or_, select
from ..models import SKU, now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceExpenseImport as ExpenseImport
from ..connectors.marketplace_sales import configured
from . import marketplace_reports as legacy
from .marketplace_work_common import account_key, digest, instant, coverage


EXPENSES = {'cost': 'Себестоимость периода', 'commission': 'Комиссии', 'logistics': 'Логистика',
    'storage': 'Хранение', 'ads': 'Реклама', 'other': 'Прочие расходы товара',
    'overhead': 'Общие расходы', 'tax': 'Налоги'}


def stock_indicators(db, tenant, account_ids):
    """Observed-sales coverage estimate, never a forecast of unconstrained demand.

    Source stock statuses overlap: only the provider's available field counts.
    Lack of source/period coverage and stale snapshots explicitly block a risk.
    """
    end = legacy.today()-timedelta(days=1); start = end-timedelta(days=27)
    stock = db.execute(select(Fact.account_id, Fact.external_sku, func.sum(Fact.quantity), func.min(Fact.updated_at)).where(
        Fact.tenant_id == tenant, Fact.account_id.in_(account_ids), Fact.kind == 'stocks',
        Fact.category.in_(('quantity', 'available_stock_count'))).group_by(Fact.account_id, Fact.external_sku)).all()
    jobs = db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id.in_(account_ids), Job.kind == 'sales',
        Job.status == 'done', Job.since <= end, Job.until >= start)).all()
    complete = {account: coverage([job for job in jobs if job.account_id == account], start, end) for account in account_ids}
    sales = {(account, sku): units for account, sku, units in db.execute(select(Fact.account_id, Fact.external_sku, func.sum(Fact.quantity)).where(
        Fact.tenant_id == tenant, Fact.account_id.in_(account_ids), Fact.kind == 'sales', Fact.category == 'sale',
        Fact.day >= start, Fact.day <= end).group_by(Fact.account_id, Fact.external_sku))}
    output = {}
    for account, sku, available, observed_at in stock:
        fresh = (now()-instant(observed_at)).total_seconds() <= 7200
        units = sales.get((account, sku), 0)
        daily = Decimal(units)/28 if complete.get(account) else None
        days = Decimal(available)/daily if daily and daily > 0 and fresh else None
        limitation = 'Недостаточно полных исходных продаж за последние 28 закрытых дней.' if daily is None else 'Снимок запасов старше двух часов.' if not fresh else 'Продаж за период нет; покрытие не определяется.' if not units else 'Оценка по фактическим продажам; дни дефицита и срок поставки не подтверждены.'
        output[(account, sku)] = {'available': available, 'daily_sales': format(daily, '.2f') if daily is not None else None,
            'coverage_days': format(days, '.1f') if days is not None else None, 'since': str(start), 'until': str(end),
            'risk': 'depleted' if fresh and daily and daily > 0 and available == 0 else 'unknown',
            'status': 'estimate' if days is not None else 'unavailable', 'limitation': limitation}
    return output


def stock_report(db, tenant, account_id=None, q='', offset=0, limit=25, status='available'):
    query = select(Fact, Offer, Account).join(Account, (Account.id == Fact.account_id)&(Account.tenant_id == Fact.tenant_id)).outerjoin(
        Offer, (Offer.account_id == Fact.account_id)&(Offer.tenant_id == Fact.tenant_id)&(Offer.external_sku == Fact.external_sku)).where(Fact.tenant_id == tenant, Fact.kind == 'stocks')
    if account_id: query = query.where(Fact.account_id == account_id)
    if status == 'available': query = query.where(Fact.category.in_(('quantity', 'available_stock_count')))
    elif status != 'all': query = query.where(Fact.category == status)
    if q: query = query.where(or_(Offer.name.ilike('%'+q+'%'), Offer.article.ilike('%'+q+'%'), Fact.external_sku.ilike('%'+q+'%')))
    rows = db.execute(query.order_by(Account.provider, Fact.external_sku, Fact.warehouse, Fact.category).offset(offset).limit(limit+1)).all()
    indicators = stock_indicators(db, tenant, {account.id for _, _, account in rows})
    return {'items': [{'id': fact.id, 'provider': account.provider, 'account': account.label, 'external_sku': fact.external_sku,
        'name': offer.name if offer else '', 'sku_id': offer.sku_id if offer else None, 'warehouse': fact.warehouse, 'status': fact.category,
        'quantity': fact.quantity, 'observed_at': fact.updated_at, 'source_id': fact.source_id, 'job_id': fact.job_id,
        'lot_id': None, 'expiry': None, 'coverage': indicators.get((account.id, fact.external_sku))} for fact, offer, account in rows[:limit]], 'has_more': len(rows)>limit,
        'batch_attribution': 'Связь с партиями и сроки годности источник не подтверждает.'}


def profit_report(db, tenant, since, until, account_id=None):
    accounts = db.scalars(select(Account).where(Account.tenant_id == tenant, *([Account.id == account_id] if account_id else []))).all()
    account_ids = {account.id for account in accounts}
    facts = db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.kind == 'sales', Fact.day >= since, Fact.day <= until, Fact.account_id.in_(account_ids))).all()
    jobs = db.scalars(select(Job).where(Job.tenant_id == tenant, Job.kind == 'sales', Job.status == 'done', Job.account_id.in_(account_ids), Job.since <= until, Job.until >= since)).all()
    offers = { (row.account_id, row.external_sku): row for row in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.account_id.in_(account_ids))) }
    products = {row.id: row for row in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    from .offer_units import confirmed_factor, add_known
    items = {}; revenue = Decimal(0); gaps = []
    for fact in facts:
        offer = offers.get((fact.account_id, fact.external_sku))
        sku_id = offer.sku_id if offer else None
        key = sku_id or fact.account_id+':'+fact.external_sku
        item = items.setdefault(key, {'key': key, 'sku_id': sku_id, 'name': products[sku_id].name if sku_id in products else offer.name if offer else fact.external_sku,
            'revenue': Decimal(0), 'expenses': Decimal(0), 'units': 0, 'offer_units': 0,
            'units_basis': 'internal_product_units' if sku_id else 'marketplace_offer_units', 'mapping_confirmed': bool(sku_id)})
        item['revenue'] += fact.amount; revenue += fact.amount
        factor = confirmed_factor(offer)
        item['offer_units'] = add_known(item['offer_units'], fact.quantity)
        item['units'] = add_known(item['units'], fact.quantity*factor if sku_id and factor is not None and fact.quantity is not None else None if sku_id else fact.quantity)
        item['unit_basis_known'] = item.get('unit_basis_known', True) and (not sku_id or factor is not None)
    for account in accounts:
        if not coverage([job for job in jobs if job.account_id == account.id], since, until):
            gaps.append({'kind': 'sales', 'account': account.label, 'message': 'Продажи не покрывают весь выбранный период.'})
    if not accounts: gaps.append({'kind': 'accounts', 'message': 'Кабинеты ещё не подключены.'})
    if any(not item['mapping_confirmed'] for item in items.values()): gaps.append({'kind': 'mapping', 'message': 'Часть предложений не связана с внутренними товарами.'})
    imports = db.scalars(select(ExpenseImport).where(ExpenseImport.tenant_id == tenant, ExpenseImport.status == 'confirmed', ExpenseImport.since <= until, ExpenseImport.until >= since)).all()
    amounts = defaultdict(lambda: Decimal(0)); evidence = []; unallocated = Decimal(0)
    components = {account.id: set() for account in accounts}; organizational = set()
    for batch in imports:
        payload = batch.payload
        evidence.append({'id': batch.id, 'source': batch.source_note, 'confirmed_by': batch.confirmed_by, 'confirmed_at': batch.confirmed_at, 'version': batch.version})
        if batch.since <= since and batch.until >= until:
            target = components.get(payload.get('account_id')) if payload.get('account_id') else organizational
            if target is not None: target.update(payload.get('complete_components', []))
        for row in payload['rows']:
            if not str(since) <= row['day'] <= str(until): continue
            if account_id and payload.get('account_id') != account_id: continue
            if payload.get('account_id') and payload['account_id'] not in account_ids: continue
            amount = Decimal(row['amount']); amounts[row['category']] += amount
            sku_id = row.get('sku_id')
            if sku_id:
                item = items.setdefault(sku_id, {'key': sku_id, 'sku_id': sku_id, 'name': products[sku_id].name,
                    'revenue': Decimal(0), 'expenses': Decimal(0), 'units': 0, 'mapping_confirmed': True})
                item['expenses'] += amount
            elif row['category'] not in ('overhead', 'tax'): unallocated += amount
    for account in accounts:
        reconciled = False
        relevant = sorted((fact for fact in facts if fact.account_id == account.id), key=lambda fact: fact.id)
        fingerprint = digest([[fact.id, fact.payload_hash] for fact in relevant])
        for batch in imports:
            if batch.payload.get('account_id') == account.id and batch.since == since and batch.until == until and batch.payload.get('sales_fingerprint') == fingerprint:
                reconciled = True
        if not reconciled: gaps.append({'kind': 'reconciliation', 'account': account.label, 'message': 'Выручка периода не сверена финансистом с исходными документами.'})
    required = set(EXPENSES)-{'overhead','tax'}
    for account in accounts:
        missing = required-components[account.id]
        if missing: gaps.append({'kind': 'costs', 'account': account.label, 'message': 'Не подтверждена полнота: '+', '.join(EXPENSES[k] for k in sorted(missing))})
    if not account_id:
        for component in {'overhead', 'tax'}-organizational: gaps.append({'kind': component, 'message': 'Не подтверждены '+EXPENSES[component].lower()+'.'})
    if unallocated: gaps.append({'kind': 'allocation', 'message': 'Есть нераспределённые расходы; прибыль отдельных SKU неполна.'})
    if until == legacy.today(): gaps.append({'kind': 'open_period', 'message': 'Сегодняшний день ещё не закрыт.'})
    blocking_gaps = [gap for gap in gaps if gap['kind'] != 'allocation']
    expenses = sum(amounts.values(), Decimal(0))
    for item in items.values():
        item['known_result'] = format(item['revenue']-item['expenses'], '.2f')
        item['profit'] = item['known_result'] if not gaps else None
        item['revenue'], item['expenses'] = format(item['revenue'], '.2f'), format(item['expenses'], '.2f')
    return {'since': str(since), 'until': str(until), 'methodology': 'management-v1', 'revenue': format(revenue, '.2f'),
        'expenses': format(expenses, '.2f'), 'known_result': format(revenue-expenses, '.2f'),
        'profit': format(revenue-expenses, '.2f') if not blocking_gaps else None, 'status': 'confirmed' if not blocking_gaps else 'incomplete',
        'components': [{'category': key, 'label': value, 'amount': format(amounts[key], '.2f')} for key, value in EXPENSES.items()],
        'unallocated': format(unallocated, '.2f'), 'gaps': gaps, 'products': list(items.values()), 'sources': evidence,
        'sales_sources': [{'job_id': job.id, 'since': str(job.since), 'until': str(job.until), 'loaded_at': job.updated_at} for job in jobs],
        'revenue_basis': 'WB: цена продавца из статистики; Ozon: дата товарного начисления. Сверка с финансовыми документами обязательна.'}


def read_reports(db, tenant, since, until):
    result = legacy.read_reports(tenant, since, until)
    if configured('ym') or db.scalar(select(Account.id).where(Account.tenant_id == tenant, Account.provider == 'ym').limit(1)):
        result['sources'].append({'provider': 'ym', 'configured': configured('ym'), 'report': None, 'next_retry_at': None})
    from ..workspace_models import ImportBatch
    for source in result['sources']:
        account = db.scalar(select(Account).where(Account.tenant_id == tenant, Account.provider == source['provider'], Account.account_key == account_key(source['provider'])))
        if not account: continue
        stream = db.scalar(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id == account.id, Stream.kind == 'sales'))
        if source['provider'] == 'ym': source['error'] = stream.error if stream else None
        deadlines = [instant(value) for value in (account.next_request_at, stream.next_request_at if stream else None) if value]
        source['next_retry_at'] = max(deadlines).isoformat() if deadlines and max(deadlines)>now() else None
        jobs = db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id, Job.kind == 'sales', Job.status == 'done', Job.since <= until, Job.until >= since)).all()
        complete = coverage(jobs, since, until)
        partial = source['provider'] == 'ym' and any(job.result.get('available_reports', 0) > 0 for job in jobs)
        if not complete and not partial:
            saved = db.scalar(select(ImportBatch).where(ImportBatch.tenant_id == tenant, ImportBatch.stream == 'marketplace-history:'+account.id, ImportBatch.source_key == str(since)+':'+str(until)))
            if saved: source['report'] = saved.payload
            continue
        facts = db.scalars(select(Fact).where(Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == 'sales', Fact.day >= since, Fact.day <= until)).all()
        offers = {offer.external_sku: offer for offer in db.scalars(select(Offer).where(Offer.tenant_id == tenant, Offer.account_id == account.id))}
        totals, daily, products = legacy.empty_totals(), {}, {}
        for fact in facts:
            offer = offers.get(fact.external_sku)
            record = {'day': str(fact.day), 'kind': fact.category, 'quantity': abs(fact.quantity), 'amount': abs(fact.amount)}
            legacy.add(totals, record); legacy.add(daily.setdefault(record['day'], legacy.empty_totals()), record)
            bucket = products.setdefault(fact.external_sku, {**legacy.empty_totals(), 'sku': fact.external_sku,
                'name': offer.name if offer else '', 'article': offer.article if offer else ''})
            legacy.add(bucket, record)
        source['report'] = {'provider': source['provider'], 'since': str(since), 'until': str(until),
            'complete': complete,
            'updated_at': max(instant(job.updated_at) for job in jobs).isoformat(), 'notes': legacy.NOTES[source['provider']],
            'totals': legacy.serialize(totals), 'operation_count': len(facts),
            'daily': [{'day': day, **legacy.serialize(values)} for day, values in sorted(daily.items())],
            'products': [legacy.serialize(values) for values in sorted(products.values(), key=lambda row: row['sales_amount']-row['returns_amount'], reverse=True)]}
    return result


def latest_period(db, tenant):
    row = db.scalar(select(Job).where(Job.tenant_id == tenant, Job.kind == 'sales', Job.status == 'done').order_by(Job.until.desc(), Job.created_at.desc()).limit(1))
    return {'since': str(row.since), 'until': str(row.until)} if row else legacy.latest_report_period(tenant)
