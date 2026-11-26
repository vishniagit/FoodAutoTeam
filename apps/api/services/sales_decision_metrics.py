"""Offer/account-specific observations for commercial decisions.

Operational sales, attributed advertising orders and financial accruals remain
separate measures. Financial profit uses the existing ledger exactly once.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException
from . import product_names
from sqlalchemy import func, select

from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceOffer as Offer
from ..models import SKU
from ..security import permissions
from ..workspace_models import ProductPolicy
from ..workspace_v2_models import WorkspaceSignalRule
from . import money_v2
from .marketplace_data_policy import STOCK_FRESH_MINUTES
from .marketplace_reports import today
from .marketplace_work import coverage, instant
from .replenishment import digest
from ..models import now

ZERO = Decimal(0)
KINDS = {'price': 'Проверить цену и расходы', 'ads': 'Проверить рекламу', 'supply': 'Согласовать пополнение'}


def window(since=None, until=None):
    end = until or today()-timedelta(days=1)
    start = since or end-timedelta(days=6)
    if start > end or (end-start).days > 30 or start.year < 2000 or end >= today():
        raise HTTPException(422, 'Выберите от 1 до 31 завершённого дня')
    return start, end


def decimal_money(value):
    return str(Decimal(value).quantize(Decimal('.01'))) if value is not None else None


def financial_view(row, provider, report, *, factor_confirmed):
    complete = bool(row and provider and provider['complete'] and not provider['estimate'] and not provider['unknown']
        and row['fees_complete'] and row['payout_known'] and row['unit_basis_known'] and row['profit'] is not None
        and factor_confirmed and report['total']['ads_source'] == 'marketplace')
    return {'complete': complete, 'revenue': decimal_money(row['revenue']) if row else None,
        'profit': decimal_money(row['profit']) if complete else None,
        'margin': row['margin'] if complete else None, 'cogs': decimal_money(row['cogs']) if row and factor_confirmed else None,
        'expenses': row.get('expense_groups', {}) if row else {},
        'reason': None if complete else 'Подтвердите комплектацию предложения' if not factor_confirmed else
            'Банковская реклама не распределена по предложениям; прибыль предложения пока неизвестна' if report['total']['ads_source']=='bank' else
            'Нужны полный финансовый отчёт, себестоимость, комплектация и источник рекламы',
        'basis': 'marketplace_ledger_before_company_opex_and_taxes'}


def observations(db, user, since, until, provider='all', offer_id=None):
    tenant = user['tenant_id']
    accounts = {a.id:a for a in db.scalars(select(Account).where(Account.tenant_id == tenant)) if provider == 'all' or a.provider == provider}
    query = select(Offer).where(Offer.tenant_id == tenant, Offer.account_id.in_(accounts))
    if offer_id:
        query = query.where(Offer.id == offer_id)
    offers = list(db.scalars(query.order_by(Offer.id).limit(10001)))
    if len(offers) > 10000:
        raise HTTPException(409, 'Слишком много предложений; выберите площадку')
    if offer_id and not offers:
        raise HTTPException(404, 'Предложение недоступно')
    skus = {s.id:s for s in db.execute(select(SKU.id, SKU.name, SKU.code, SKU.version, SKU.status)
        .where(SKU.tenant_id == tenant, SKU.id.in_({o.sku_id for o in offers if o.sku_id})))}
    mine = {(o.account_id, o.external_sku): o for o in offers}
    jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id.in_(accounts), Job.kind.in_(['sales','ads','finance']),
        Job.status == 'done', Job.since <= until, Job.until >= since)))
    covered = {(a, k):coverage([j for j in jobs if j.account_id == a and j.kind == k], since, until) for a in accounts for k in ('sales','ads')}
    aggregates = defaultdict(lambda: {'revenue': ZERO, 'returns_amount': ZERO, 'units': 0, 'returns': 0, 'ad_spend': ZERO, 'ad_orders': 0})
    refs, campaigns = defaultdict(list), defaultdict(set)
    statement = select(Fact.id, Fact.account_id, Fact.external_sku, Fact.kind, Fact.category, Fact.amount, Fact.quantity, Fact.revision, Fact.payload_hash, Fact.job_id).where(
        Fact.tenant_id == tenant, Fact.account_id.in_(accounts), Fact.day >= since, Fact.day <= until, Fact.kind.in_(['sales','ads']))
    if offer_id:
        statement = statement.where(Fact.account_id == offers[0].account_id, Fact.external_sku == offers[0].external_sku)
    facts = list(db.execute(statement.order_by(Fact.id).limit(100001)))
    if len(facts) > 100000:
        raise HTTPException(409, 'Слишком много наблюдений; сократите период')
    for fact in facts:
        key = (fact.account_id, fact.external_sku)
        if key not in mine:
            continue
        ref = [fact.id, fact.revision, fact.payload_hash, fact.job_id, str(fact.amount), fact.quantity]
        refs[key].append(ref)
        item = aggregates[key]
        if fact.kind == 'ads':
            if fact.category: campaigns[key].add(fact.category)
            item['ad_spend'] += abs(fact.amount or ZERO)
            item['ad_orders'] += fact.quantity or 0
        elif fact.category == 'return':
            item['returns_amount'] += abs(fact.amount or ZERO)
            item['returns'] += abs(fact.quantity or 0)
        else:
            item['revenue'] += abs(fact.amount or ZERO)
            item['units'] += abs(fact.quantity or 0)
    stocks = {}
    stock_query = select(Fact.account_id, Fact.external_sku, func.sum(Fact.quantity), func.min(Fact.updated_at)).where(
        Fact.tenant_id == tenant, Fact.account_id.in_(accounts), Fact.kind == 'stocks', Fact.category.in_(['quantity','available_stock_count']))
    if offer_id:
        stock_query = stock_query.where(Fact.account_id == offers[0].account_id, Fact.external_sku == offers[0].external_sku)
    for a, external, quantity, updated in db.execute(stock_query.group_by(Fact.account_id, Fact.external_sku)):
        if (a, external) in mine:
            stocks[a, external] = {'quantity': quantity, 'fresh': bool(updated and instant(updated) >= now()-timedelta(minutes=STOCK_FRESH_MINUTES))}
    price_rows = select(Fact.account_id, Fact.external_sku, Fact.amount, Fact.day, Fact.id, Fact.revision).where(
        Fact.tenant_id == tenant, Fact.account_id.in_(accounts), Fact.kind == 'prices').order_by(Fact.day, Fact.updated_at, Fact.id)
    if offer_id:
        price_rows = price_rows.where(Fact.account_id == offers[0].account_id, Fact.external_sku == offers[0].external_sku)
    prices = {(r.account_id,r.external_sku):{'amount':decimal_money(r.amount), 'day':str(r.day), 'id':r.id, 'revision':r.revision,
        'fresh':today()-timedelta(days=2)<=r.day<=today()} for r in db.execute(price_rows) if (r.account_id,r.external_sku) in mine}
    policies = {p.sku_id:p for p in db.scalars(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant, ProductPolicy.sku_id.in_(skus)))}
    rule = db.scalar(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id == tenant, WorkspaceSignalRule.code == 'S5'))
    config = rule.config if rule else {}
    financial = 'finance.read' in permissions(user)
    report = money_v2.finance(db, user, since, until, provider=provider, by_offer=True) if financial else None
    finance_rows = {p['offer_id']:p for p in report['products'] if p.get('offer_id')} if report else {}
    finance_accounts = {p['account_id']:p for p in report['providers']} if report else {}
    result = []
    for key, offer in mine.items():
        account, sku = accounts[offer.account_id], skus.get(offer.sku_id)
        if sku and sku.status == 'archived':
            continue
        values = aggregates[key]
        net = values['revenue']-values['returns_amount']
        sales_complete = covered[offer.account_id, 'sales']
        ads_complete = covered[offer.account_id, 'ads'] if account.provider == 'wb' else False
        stock = stocks.get(key)
        policy = policies.get(offer.sku_id)
        drr_limit = Decimal(str(policy.max_drr_pct if policy else config.get('drr', 15)))
        minimum = Decimal(str(config.get('min_spend', 1000)))
        drr = values['ad_spend']*100/net if net > 0 and sales_complete and ads_complete else None
        gaps = []
        if not sku: gaps.append('Сопоставьте предложение с товаром')
        if not sales_complete: gaps.append('Продажи периода загружены не полностью')
        if not ads_complete: gaps.append('Статистика рекламы периода недоступна или неполна')
        if not stock or not stock['fresh']: gaps.append('Нужен свежий остаток предложения')
        observation = {k:decimal_money(v) if isinstance(v, Decimal) else v for k,v in values.items()}
        observation.update(net_revenue=decimal_money(net), net_units=values['units']-values['returns'],
            average_sale_price=decimal_money(values['revenue']/values['units']) if values['units'] else None,
            drr=str(drr.quantize(Decimal('.1'))) if drr is not None else None,
            sales_complete=sales_complete, ads_complete=ads_complete)
        item = {'offer_id': offer.id, 'sku_id': sku.id if sku else None, 'code': sku.code if sku else offer.article,
            'name': product_names.display(sku.name if sku else None, offer.name, offer.external_sku), 'provider': account.provider,
            'account_id': account.id, 'account': account.label, 'external_sku': offer.external_sku,
            'factor': offer.unit_factor, 'observation': observation, 'stock': stock['quantity'] if stock else None,
            'stock_fresh': bool(stock and stock['fresh']), 'gaps': gaps, 'drr_limit': str(drr_limit), 'suggestions': [],
            'price':prices.get(key), 'campaign_ids':sorted(campaigns[key]),
            'sources':{'fact_count':len(refs[key]), 'facts_hash':digest(refs[key]),
                'jobs':[{'id':j.id,'kind':j.kind,'since':str(j.since),'until':str(j.until)} for j in jobs if j.account_id==account.id]}}
        if financial:
            item['financial'] = financial_view(finance_rows.get(offer.id), finance_accounts.get(account.id), report,
                factor_confirmed=bool(sku and offer.unit_factor and offer.unit_factor>0 and offer.confirmed_by))
            if item['financial']['complete'] and Decimal(item['financial']['profit']) < 0:
                item['suggestions'].append({'kind':'price','label':KINDS['price'],'reason':'Убыток по финансовому отчёту', 'priority':0})
        if sales_complete and stock and stock['fresh'] and stock['quantity'] == 0 and values['units'] > 0:
            item['suggestions'].append({'kind':'supply','label':KINDS['supply'],'reason':'Есть продажи, доступный остаток равен нулю', 'priority':1})
        if ads_complete and sales_complete and values['ad_spend'] >= minimum and (not values['ad_orders'] or net <= 0 or drr >= drr_limit):
            item['suggestions'].append({'kind':'ads','label':KINDS['ads'],'reason':'Нет рекламных заказов' if not values['ad_orders'] else 'Расход рекламы превышает допустимую долю выручки', 'priority':2})
        item['source_hash'] = digest({'offer': [offer.id, offer.version, offer.sku_id, offer.unit_factor, offer.confirmed_by],
            'sku': [sku.id, sku.version] if sku else None, 'since': str(since), 'until': str(until), 'observation': observation,
            'facts': refs[key], 'jobs': sorted((j.id,j.kind,str(j.since),str(j.until)) for j in jobs if j.account_id == account.id),
            'stock':stock, 'price':prices.get(key), 'drr_limit':str(drr_limit), 'minimum':str(minimum), 'financial':item.get('financial')})
        item['can_create'] = bool(sku and sales_complete and 'sales.write' in permissions(user))
        result.append(item)
    result.sort(key=lambda i:(min((s['priority'] for s in i['suggestions']), default=3), -Decimal(i['observation']['ad_spend']), i['name'], i['offer_id']))
    return {'since': str(since), 'until': str(until), 'items': result, 'as_of': now().isoformat(),
        'can_finance': financial, 'currency':'RUB', 'external_writes':0}
