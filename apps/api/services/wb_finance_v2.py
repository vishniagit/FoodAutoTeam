"""Read-only WB workspace. Financial values require complete source coverage."""
import csv
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from fastapi import HTTPException
from sqlalchemy import String, case, column, func, literal, select, true, and_
from .platform_finance_cache import finance_cached
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplacePage as Page, MarketplaceFact as Fact
from ..connectors.http import ResponseError
from . import money_v2
from .offer_units import confirmed_factor
from .marketplace_reports import today
from .marketplace_work import coverage, instant
from .wb_finance_math import GROUPS, ZERO, amount, split


def money(value):
    return str(value.quantize(Decimal('.01')))


def percentage(part, whole):
    return round(float(part*100/whole), 2) if whole > 0 else None


def blank():
    return {'revenue': ZERO, 'sales_amount': ZERO, 'returns_amount': ZERO, 'payout': ZERO,
            'sold': 0, 'returned': 0, 'operations': 0, 'cogs': ZERO, 'cost_complete': True, 'unit_basis_known': True,
            'components': {key: ZERO for key in GROUPS}}


def add(bucket, row, cost, factor):
    bucket['revenue'] += row['revenue']; bucket['payout'] += row['payout']
    bucket['sales_amount'] += row['revenue'] if row['sales'] else ZERO
    bucket['returns_amount'] -= row['revenue'] if row['returns'] else ZERO
    bucket['sold'] += row['sales']; bucket['returned'] += row['returns']; bucket['operations'] += 1
    for key, value in row['components'].items(): bucket['components'][key] += value
    if row['sales'] or row['returns']:
        if factor is None: bucket['unit_basis_known'] = False
        if cost is None: bucket['cost_complete'] = False
        else: bucket['cogs'] += cost*(row['sales']-row['returns'])*factor


def view(bucket):
    deductions = -sum((v for key, v in bucket['components'].items() if key != 'compensation'), ZERO)
    profit = bucket['payout']-bucket['cogs'] if bucket['cost_complete'] else None
    return {'revenue': money(bucket['revenue']), 'sales_amount': money(bucket['sales_amount']),
            'returns_amount': money(bucket['returns_amount']), 'payout': money(bucket['payout']),
            'deductions': money(deductions), 'deduction_pct': percentage(deductions, bucket['revenue']),
            'compensation': money(bucket['components']['compensation']),
            'sold': bucket['sold'], 'returned': bucket['returned'], 'operations': bucket['operations'],
            'cogs': money(bucket['cogs']) if bucket['cost_complete'] else None,
            'profit': money(profit) if profit is not None else None,
            'margin': percentage(profit, bucket['revenue']) if profit is not None else None,
            'cost_complete': bucket['cost_complete'], 'unit_basis_known': bucket['unit_basis_known'],
            'components': {key: money(value) for key, value in bucket['components'].items()}}


def context(db, user, since=None, until=None, report=None, currency='RUB', account_id=None):
    tenant = user['tenant_id']
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider == 'wb'))}
    if account_id:
        if account_id not in accounts: raise HTTPException(404, 'Кабинет WB не найден.')
        accounts = {account_id: accounts[account_id]}
    jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id.in_(accounts or ['']), Job.kind == 'finance').order_by(Job.created_at.desc())))
    done = [job for job in jobs if job.status == 'done' or (job.status == 'imported' and (job.result or {}).get('coverage_scope') == 'report_only')]
    closed = today()-timedelta(days=1)
    # Default to the latest completed capture, rather than an empty future range.
    end = until or (min(closed, max(job.until for job in done)) if done else closed)
    start = since or end-timedelta(days=29)
    if since is None and until is None and not report and done:
        candidates = sorted({min(closed, job.until) for job in done}, reverse=True)
        common = next((day for day in candidates if all(coverage([j for j in done if j.account_id == key], day, day) for key in accounts)), None)
        if common:
            end, start = common, common-timedelta(days=29)
            while start < end and not all(coverage([j for j in done if j.account_id == key], start, end) for key in accounts): start += timedelta(days=1)
    if start > end or (end-start).days > 365 or end > today():
        raise HTTPException(422, 'Укажите период до 366 дней без будущих дат.')
    # Reuse the exact JSON expressions: distinct bind parameters in SELECT and
    # GROUP BY are not equivalent to PostgreSQL, even with identical values.
    raw = None
    if db.get_bind().dialect.name == 'postgresql':
        raw=func.json_to_record(Fact.raw).table_valued(*(column(key,String) for key in ('reportId','dateFrom','dateTo','currency','reportType'))).render_derived(with_types=True).lateral()
    columns = (Fact.account_id, *(raw.c[key] if raw is not None else Fact.raw[key].as_string() for key in ('reportId', 'dateFrom', 'dateTo', 'currency', 'reportType')))
    query = select(*columns, func.count()).where(
                       Fact.tenant_id == tenant, Fact.kind == 'finance', Fact.account_id.in_(accounts or ['']),
                       Fact.job_id.in_([job.id for job in done] or ['']))
    if raw is not None:query=query.select_from(Fact).join(raw,true())
    if not report: query = query.where(Fact.day >= start, Fact.day <= end)
    query = query.group_by(*columns)
    headers, invalid_headers = {}, 0
    for account, identity, begin, finish, denomination, kind, count in db.execute(query):
        try:
            begin, finish, identity = date.fromisoformat(str(begin)[:10]), date.fromisoformat(str(finish)[:10]), str(identity)
            if not identity.isdecimal() or begin > finish or finish > closed: raise ValueError()
            if not isinstance(denomination, str) or len(denomination) != 3 or not denomination.isascii() or not denomination.isalpha(): raise ValueError()
            kind = int(kind) if kind is not None else 0
        except (TypeError, ValueError):
            invalid_headers += count; continue
        if not coverage([j for j in done if j.account_id == account], begin, finish, allow_report_only=True): continue
        key = account+':'+identity
        head = {'key': key, 'id': identity, 'account_id': account, 'account': accounts[account].label,
                'since': str(begin), 'until': str(finish), 'currency': denomination.upper(), 'type': kind, 'rows': count}
        if key in headers and headers[key] != head:
            invalid_headers += count; headers.pop(key); continue
        headers[key] = head
    if report:
        chosen = headers.get(report)
        if not chosen: raise HTTPException(404, 'Полностью загруженный отчёт WB не найден.')
        start, end, currency = date.fromisoformat(chosen['since']), date.fromisoformat(chosen['until']), chosen['currency']
        accounts = {chosen['account_id']: accounts[chosen['account_id']]}
    streams = list(db.scalars(select(Stream).where(Stream.tenant_id == tenant, Stream.account_id.in_(accounts or ['']), Stream.kind == 'finance')))
    current = next((job for job in jobs if job.account_id in accounts and job.status in ('queued', 'retry', 'running')), None)
    latest = current or next((job for job in jobs if job.account_id in accounts), None)
    imported = None
    if report:
        fact_jobs = set(db.scalars(select(Fact.job_id).where(Fact.tenant_id == tenant, Fact.kind == 'finance',
            Fact.account_id.in_(accounts), Fact.raw['reportId'].as_string() == chosen['id'])))
        if len(fact_jobs) == 1:
            imported = next((job for job in done if job.id in fact_jobs and
                (job.result or {}).get('coverage_scope') == 'report_only'), None)
            if imported:
                latest, current = imported, None
    saved = db.scalar(select(func.sum(func.json_array_length(Page.payload))).where(Page.tenant_id == tenant, Page.job_id == latest.id)) if latest else 0
    source = {'enabled': bool(streams) and all(s.enabled for s in streams),
              'updated_at': instant(imported.updated_at) if imported else max((instant(s.last_success_at) for s in streams if s.last_success_at), default=None),
              'origin': 'cabinet' if imported else 'api',
              'status': latest.status if latest else 'not_started', 'pages': latest.pages if latest else 0,
              'loaded_rows': saved or 0, 'next_attempt_at': instant(current.next_attempt_at) if current else None,
              'error': None if imported else current.error if current else next((s.error for s in streams if s.error), None)}
    ready = bool(accounts) and end <= closed and all(coverage([job for job in done if job.account_id == key], start, end, allow_report_only=bool(report)) for key in accounts)
    available = sorted((h for h in headers.values() if h['account_id'] in accounts and h['currency'] == currency and start <= date.fromisoformat(h['since']) and date.fromisoformat(h['until']) <= end), key=lambda h:(h['until'], h['id']), reverse=True)
    result = {'connected': bool(accounts), 'ready': ready and not invalid_headers, 'since': str(start), 'until': str(end),
              'currency': currency, 'selected_report': report, 'source': source,
              'accounts': [{'id': a.id, 'label': a.label} for a in accounts.values()],
              'currencies': sorted({h['currency'] for h in headers.values()} | {currency}),
              'reports': available, 'quality': ['В исходных отчётах есть некорректные реквизиты периода. Суммы скрыты до проверки.'] if invalid_headers else [],
              'total': None, 'daily': [], 'weeks': [], 'products': [], 'lines': [], 'shared_payout': None}
    return result, accounts, done, headers, start, end


def report_data(db, user, since=None, until=None, report=None, currency='RUB', account_id=None, *, operations=False):
    result, accounts, done, headers, start, end = context(db, user, since, until, report, currency, account_id)
    if not result['ready']: return result, []
    offers, skus, photos = money_v2.catalog(db, user['tenant_id'])
    from .product_cost_history import DatedCosts
    dated = DatedCosts(db, user['tenant_id'], skus.keys())
    total, daily, weeks, products, reports = blank(), {}, {}, {}, {}
    journal, issues, shared = [], set(), ZERO
    rows = db.execute(select(Fact.account_id, Fact.source_id, Fact.day, Fact.raw).where(
        Fact.tenant_id == user['tenant_id'], Fact.kind == 'finance', Fact.account_id.in_(accounts or ['']),
        Fact.job_id.in_([job.id for job in done] or ['']), Fact.day >= start, Fact.day <= end).order_by(Fact.day.desc(), Fact.source_id))
    for account_id, identity, day, raw in rows:
        raw = raw or {}
        key = account_id+':'+str(raw.get('reportId') or '')
        if result['selected_report'] and key != result['selected_report']: continue
        if str(raw.get('currency') or '').upper() != result['currency']: continue
        if key not in headers:
            issues.add('Не подтверждена полнота одного из отчётов.'); continue
        try:
            row = split(raw)
            # These extra charges need a verified field-level settlement rule;
            # excluding them silently would overstate the seller's proceeds.
            if any(amount(raw, field) for field in ('installmentCofinancingAmount', 'paymentSchedule')):
                issues.add('Есть операции рассрочки или изменения срока выплаты, для которых нужна проверка расчёта.'); continue
        except ResponseError:
            issues.add('Одна из строк содержит некорректную сумму или количество.'); continue
        external = row['external_sku']
        offer = offers.get((account_id, external))
        sku = skus.get(offer.sku_id) if offer else None
        factor = confirmed_factor(offer)
        cost = dated.value(sku, day, returned=bool(row['returns'])) if result['currency'] == 'RUB' and factor is not None else None
        product_key = money_v2.row_key(offers, skus, accounts[account_id], external) if external else 'shared:'+account_id
        if external and product_key not in products:
            products[product_key] = {'key': product_key, **money_v2.row_head(product_key, offers, skus, photos, accounts[account_id], external), **blank()}
        monday = day-timedelta(days=day.weekday())
        for bucket in (total, daily.setdefault(day, blank()), weeks.setdefault(monday, blank()), reports.setdefault(key, blank())):
            add(bucket, row, cost, factor)
        if external: add(products[product_key], row, cost, factor)
        else: shared += row['payout']
        if operations:
            head = products.get(product_key, {})
            journal.append({'key': account_id+':'+identity, 'id': identity, 'day': str(day),
                            'report_key': key, 'report_id': headers[key]['id'], 'account': accounts[account_id].label,
                            'sku_id': head.get('id'), 'code': head.get('code', ''), 'name': head.get('name', 'Общая операция кабинета'),
                            'external_sku': external, 'operation': str(raw.get('sellerOperName') or 'Не указано'),
                            'document': str(raw.get('docTypeName') or ''),
                            'quantity': row['sales']-row['returns'], 'revenue': money(row['revenue']),
                            'payout': money(row['payout']), 'components': {k:money(v) for k,v in row['components'].items()},
                            'transport_reference': money(row['transport_reference'])})
    if issues:
        result['ready'], result['quality'] = False, sorted(issues)
        return result, []
    result['total'], result['shared_payout'] = view(total), money(shared)
    if not total['unit_basis_known']:result['quality'].append('Комплектация предложений не подтверждена: себестоимость и валовая прибыль неизвестны.')
    result['lines'] = [{'key': key, 'label': label, 'amount': money(total['components'][key]),
                        'share': percentage(-total['components'][key], total['revenue'])} for key,label in GROUPS.items()]
    result['daily'] = [{'day': str(start+timedelta(days=i)), **view(daily.get(start+timedelta(days=i), blank()))} for i in range((end-start).days+1)]
    result['weeks'] = [{'since': str(max(start, day)), 'until': str(min(end, day+timedelta(days=6))), **view(bucket)} for day,bucket in sorted(weeks.items())]
    result['products'] = sorted(({**{k:v for k,v in p.items() if k not in blank()}, **view(p)} for p in products.values()), key=lambda p:(-Decimal(p['revenue']),p['name']))
    result['reports'] = [{**head, 'total': view(reports.get(head['key'], blank()))} for head in result['reports']]
    return result, journal


def overview(db, user, **kwargs):
    return finance_cached(db,user,'f2-wb-overview',lambda: report_data(db,user,**kwargs)[0],tuple(sorted(kwargs.items())))


def journal(db, user, *, q='', category='', offset=0, limit=50, **kwargs):
    return finance_cached(db,user,'f2-wb-journal',lambda: _journal(db,user,q=q,category=category,offset=offset,limit=limit,**kwargs),
                          q,category,offset,limit,tuple(sorted(kwargs.items())))


def _journal(db,user,*,q='',category='',offset=0,limit=50,**kwargs):
    from ..models import SKU
    from ..marketplace_work_models import MarketplaceOffer as Offer
    from .search import contains_text
    data = overview(db,user,**kwargs)
    empty={'ready':data['ready'],'currency':data['currency'],'total':0,'offset':offset,'limit':limit,'items':[],'has_more':False}
    if not data['ready']:return empty
    if category and category not in GROUPS:raise HTTPException(422,'Неизвестный вид операции WB')
    account_ids=[a['id'] for a in data['accounts']]
    raw=None
    from .wb_finance_math import MONEY_FIELDS
    fields=('reportId','currency','sellerOperName','docTypeName','bonusTypeName','nmId','quantity',*MONEY_FIELDS)
    if db.get_bind().dialect.name=='postgresql':
        raw=func.json_to_record(Fact.raw).table_valued(*(column(k,String) for k in fields)).render_derived(with_types=True).lateral()
    def field(k):return raw.c[k] if raw is not None else Fact.raw[k].as_string()
    base=select(Fact).where(Fact.tenant_id==user['tenant_id'],Fact.kind=='finance',Fact.account_id.in_(account_ids),
        Fact.day>=date.fromisoformat(data['since']),Fact.day<=date.fromisoformat(data['until']),func.upper(field('currency'))==data['currency'])
    if raw is not None:base=base.select_from(Fact).join(raw,true())
    base=base.outerjoin(Offer,and_(Offer.tenant_id==Fact.tenant_id,Offer.account_id==Fact.account_id,Offer.external_sku==Fact.external_sku)).outerjoin(SKU,and_(SKU.tenant_id==Fact.tenant_id,SKU.id==Offer.sku_id))
    if data['selected_report']:base=base.where(field('reportId')==data['selected_report'].split(':')[-1])
    jobs=select(Job.id).where(Job.tenant_id==user['tenant_id'],(Job.status=='done') | ((Job.status=='imported') & (Job.result['coverage_scope'].as_string()=='report_only')))
    base=base.where(Fact.job_id.in_(jobs))
    if q.strip():
        external=case((field('nmId').in_(('0','')),literal('')),else_=func.coalesce(field('nmId'),''))
        code=case((external=='',literal('')),else_=func.coalesce(SKU.code,func.nullif(Offer.article,''),external))
        name=case((external=='',literal('Общая операция кабинета')),else_=func.coalesce(
            SKU.name,func.nullif(Offer.name,''),func.nullif(Offer.article,''),literal('Товар ')+external))
        fields=(Fact.source_id,field('reportId'),name,code,field('sellerOperName'),external)
        combined=func.coalesce(fields[0],'')
        for part in fields[1:]:combined=combined+literal(' ')+func.coalesce(part,'')
        base=base.where(contains_text(db,[combined],q.strip()))
    from .wb_finance_math import sql_split
    components=sql_split(field,lambda value,term:contains_text(db,[value],term))['components']
    if category:base=base.where(components[category]!=0)
    count=db.scalar(select(func.count()).select_from(base.subquery()))
    facts=list(db.scalars(base.order_by(Fact.day.desc(),Fact.source_id,Fact.id).offset(offset).limit(limit)))
    accounts={a.id:a for a in db.scalars(select(Account).where(Account.tenant_id==user['tenant_id'],Account.id.in_(account_ids)))}
    offers,skus,photos=money_v2.catalog(db,user['tenant_id'])
    rows=[]
    for fact in facts:
        raw=fact.raw or {};row=split(raw);external=row['external_sku']
        product_key=money_v2.row_key(offers,skus,accounts[fact.account_id],external) if external else 'shared:'+fact.account_id
        head=money_v2.row_head(product_key,offers,skus,photos,accounts[fact.account_id],external) if external else {}
        rows.append({'key':fact.account_id+':'+fact.source_id,'id':fact.source_id,'day':str(fact.day),
            'report_key':fact.account_id+':'+str(raw['reportId']),'report_id':str(raw['reportId']),'account':accounts[fact.account_id].label,
            'sku_id':head.get('id'),'code':head.get('code',''),'name':head.get('name','Общая операция кабинета'),
            'external_sku':external,'operation':str(raw.get('sellerOperName') or 'Не указано'),'document':str(raw.get('docTypeName') or ''),
            'quantity':row['sales']-row['returns'],'revenue':money(row['revenue']),'payout':money(row['payout']),
            'components':{k:money(v) for k,v in row['components'].items()},'transport_reference':money(row['transport_reference'])})
    return {**empty,'total':count,'items':rows,'has_more':offset+limit<count}


def csv_export(db, user, *, kind='products', q='', category='', **kwargs):
    data, operations = report_data(db, user, operations=True, **kwargs)
    if not data['ready']: raise HTTPException(409, 'Сначала дождитесь полной загрузки и проверки выбранного периода WB.')
    output = StringIO(newline=''); output.write('\ufeff'); writer = csv.writer(output, delimiter=';')
    def text(value):
        value = str(value or '')
        return "'"+value if value.startswith(('=', '+', '-', '@', '\t', '\r')) else value
    number = lambda value: '' if value is None else str(value).replace('.', ',')
    if kind == 'operations':
        writer.writerow(['Дата','Отчёт WB','ID операции','Артикул','Товар','Операция','Количество','Выручка','Начислено к выплате','Валюта'])
        query = q.strip().casefold()
        for row in operations:
            if query and query not in ' '.join(str(row.get(k) or '') for k in ('id','report_id','name','code','operation','external_sku')).casefold(): continue
            if category and Decimal(row['components'].get(category, '0')) == 0: continue
            writer.writerow([row['day'],text(row['report_id']),text(row['id']),text(row['code']),text(row['name']),text(row['operation']),row['quantity'],number(row['revenue']),number(row['payout']),data['currency']])
    elif kind == 'reports':
        writer.writerow(['Отчёт WB','С','По','Кабинет','Операций','Выручка','Удержания','Начислено к выплате','Валюта'])
        for row in data['reports']:
            if q.strip() and q.strip().casefold() not in (row['id']+' '+row['account']).casefold(): continue
            t = row['total']; writer.writerow([text(row['id']),row['since'],row['until'],text(row['account']),t['operations'],number(t['revenue']),number(t['deductions']),number(t['payout']),data['currency']])
    else:
        writer.writerow(['Артикул','Товар','Продано','Возвращено','Выручка','Удержания','Начислено к выплате','Себестоимость','Валовая прибыль','Маржа, %','Валюта'])
        for row in data['products']:
            if q and q.casefold() not in (row['name']+' '+row['code']).casefold(): continue
            writer.writerow([text(row['code']),text(row['name']),row['sold'],row['returned'],number(row['revenue']),number(row['deductions']),number(row['payout']),number(row['cogs']),number(row['profit']),number(row['margin']),data['currency']])
    return output.getvalue()
