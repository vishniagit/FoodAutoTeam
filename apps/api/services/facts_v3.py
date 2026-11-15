"""Atomic monthly-basis projection of money_v2. No connectors or allocations."""
import calendar
import os
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4
from sqlalchemy import BigInteger, bindparam, delete, func, select
from sqlalchemy.orm import Session
from ..models import now, Audit, SKU
from ..report_models import FactSKUDay as Fact, FACT_METRICS, BITS
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceJob as Job
from . import money_v2
from .audit import log


def lock(db, tenant):
    if db.bind.dialect.name == 'postgresql':
        key = int.from_bytes(sha256(('facts-v3:'+tenant).encode()).digest()[:8], 'big', signed=True)
        db.execute(select(func.pg_advisory_xact_lock(bindparam('facts_lock',key,type_=BigInteger))))


def months(since, until):
    cursor = since.replace(day=1)
    while cursor <= until:
        end = cursor.replace(day=calendar.monthrange(cursor.year,cursor.month)[1])
        yield cursor, end
        cursor = end + timedelta(days=1)


def rebuild(db, tenant, since, until):
    if since > until or (until-since).days > 732: raise ValueError('Период от 1 до 733 дней')
    # Serialize competing replacements; caller owns commit and rollback.
    lock(db, tenant)
    user = {'id':'system:facts-v3','tenant_id':tenant,'roles':['admin'],'demo':False}
    accounts = {a.id:a for a in db.scalars(select(Account).where(Account.tenant_id == tenant, Account.provider.in_(money_v2.PROVIDERS)))}
    offers = {(o.account_id,o.external_sku):o for o in db.scalars(select(Offer).where(Offer.tenant_id == tenant))}
    sku_ids = set(db.scalars(select(SKU.id).where(SKU.tenant_id == tenant)))
    from .price_effect_v2 import raw_sales_days
    price_days = raw_sales_days(db, tenant, since, until, by_offer=True)
    output = []
    for start, end in months(since,until):
        # Keep a calendar-month source choice, including when replacing a slice
        # of a month. WB can use finance for a closed month and sales for the
        # next one: comparing a mixed window to one finance() call switches its
        # source and is not a rounding comparison. Preserve source Decimals;
        # never round each day/offer to cents or distribute a residual to SKUs.
        finance = money_v2.finance(db,user,start,end,include_daily=True,by_offer=True)
        sales = money_v2.sales(db,user,start,end,include_daily=True,by_offer=True)
        financial = {p['account_id']:p for p in finance['providers']}
        order_days = {(p['day'],p['account_id']):p for p in sales['order_daily']}
        financial_days = {}; sales_days = {}
        for account_id in accounts:
            kind = 'finance' if financial[account_id]['source'] in ('начисления по операциям','финансовый отчёт WB') else 'sales'
            financial_days[account_id] = money_v2.complete_days(db,tenant,account_id,kind,start,end)
            sales_days[account_id] = money_v2.complete_days(db,tenant,account_id,'sales',start,end)
        rows = {}
        def row(day, account_id, external):
            key = (day,account_id,external)
            if key not in rows:
                account = accounts[account_id]; fp = financial[account_id]
                offer = offers.get((account_id,external)); unknown = {u['key'] for u in fp['unknown']}
                values = {k:Decimal(0) for k in FACT_METRICS}
                flags = {k: financial_days[account_id][day] for k in FACT_METRICS}
                for k in ('units','returns','returns_amount','revenue_operational'):
                    flags[k] = sales_days[account_id][day]
                orders = order_days[day,account_id]
                flags['orders'] = orders['complete']; flags['orders_units'] = orders['units_complete']
                for k in ('commission','logistics','storage','acquiring','ads'):
                    flags[k] &= k not in unknown and not (k == 'commission' and fp['estimate'])
                flags['other_mp_costs'] &= not bool(unknown & {'other','services','penalties','compensation','wb_estimate'}) and not fp['estimate']
                flags['profit_known'] &= fp['payout_known'] and not unknown and not fp['estimate']
                rows[key] = dict(id=str(uuid4()),tenant_id=tenant,day=day,account_id=account_id,provider=account.provider,
                    sku_id=offer.sku_id if offer and offer.sku_id in sku_ids else None,offer=external,grain='offer' if external else 'provider',
                    source={'finance':fp['source'],'basis':'calendar_month','month':str(start),
                            'finance_window': {'since': str(start), 'until': str(end)},
                            'revenue_operational': 'money_v2.sales: net_after_returns',
                            'units':'money_v2.sales: sold_marketplace_units_before_returns'},
                    completeness=flags,**values,created_at=now(),updated_at=now())
            return rows[key]
        for entry in finance['fact_rows']:
            target = row(entry['day'],entry['account_id'],entry['external_sku'])
            for k in ('revenue','cogs','profit_known'): target[k] += entry[k]
            target['completeness']['cogs'] &= entry['cost_complete']
            target['completeness']['profit_known'] &= entry['cost_complete']
            for k,value in entry['expense_groups'].items():
                target[k if k in ('commission','logistics','storage','acquiring','ads') else 'other_mp_costs'] += value
        for entry in sales['fact_rows']:
            target = row(entry['day'],entry['account_id'],entry['external_sku'])
            for k in ('units','returns','returns_amount','revenue_operational','orders_units'): target[k] += entry[k]
        for entry in sales['order_daily']:
            row(entry['day'],entry['account_id'],'')['orders'] = Decimal(entry['orders'])
        # Coverage rows preserve missing/empty days, even with no transactions.
        cursor = max(start,since)
        while cursor <= min(end,until):
            for account_id in accounts: row(cursor,account_id,'')
            cursor += timedelta(days=1)
        for target in rows.values():
            units, seller, buyer = price_days.get((target['account_id'], target['offer']), {}).get(target['day'], (0, Decimal(0), Decimal(0)))
            target.update(seller_units=units, seller_amount=seller, buyer_amount=buyer)
            if since <= target['day'] <= until:
                target['complete_mask'] = sum(BITS[k] for k,ok in target['completeness'].items() if ok)
                output.append(target)
    db.execute(delete(Fact).where(Fact.tenant_id == tenant,Fact.day >= since,Fact.day <= until))
    if output: db.execute(Fact.__table__.insert(),output)
    log(db,user,'reports.facts_rebuilt',{'since':str(since),'until':str(until),'rows':len(output),'basis':'calendar_month'})
    db.flush()
    return {'since':str(since),'until':str(until),'rows':len(output)}


def tick(engine, *, at=None):
    if os.getenv('PLATFORM_FACTS_ENABLED','false').lower() != 'true': return {'status':'disabled','rebuilt':0}
    from zoneinfo import ZoneInfo
    at = at or now(); today = at.astimezone(ZoneInfo('Europe/Moscow')).date()
    rebuilt = 0
    with Session(engine) as db:
        tenants = list(db.scalars(select(Account.tenant_id).distinct()))
    for tenant in tenants:
        with Session(engine) as db:
            lock(db,tenant)
            last = db.scalar(select(Audit).where(Audit.tenant_id == tenant,Audit.action == 'reports.facts_worker').order_by(Audit.created_at.desc()).limit(1))
            marker = last.detail if last else {}
            newest = db.scalar(select(func.max(Job.updated_at)).where(Job.tenant_id == tenant,Job.status == 'done'))
            nightly = at.astimezone(ZoneInfo('Europe/Moscow')).hour < 6 and marker.get('night') != str(today)
            if not nightly and (not newest or marker.get('sync') == newest.isoformat()): continue
            rebuild(db,tenant,today-timedelta(days=119 if nightly else 44),today)
            log(db,{'id':'system:facts-v3','tenant_id':tenant},'reports.facts_worker',
                {'sync':newest.isoformat() if newest else None,'night':str(today) if nightly else marker.get('night')})
            db.commit(); rebuilt += 1
    return {'rebuilt':rebuilt,'status':'complete'}
