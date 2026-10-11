"""Manual-source role digest sections. No external delivery, price history or AI."""
from collections import defaultdict
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import load_only

from ..analytics_models import DataSourceFreshness
from ..models import SKU
from ..security import PERMISSIONS, permissions
from ..workspace_models import IntegrationAccount, ProductPolicy, Review, SalesDay
from .pagination import utc

SOURCES = {'prices': 'catalog+product_policies', 'advertising': 'sales_history+product_policies',
           'stock': 'catalog+sales_history+product_policies', 'reviews': 'reviews:registered_at'}
REQUIRED = {'prices': {'catalog.read', 'finance.read'}, 'advertising': {'sales.read', 'finance.read'},
            'stock': {'catalog.read'}, 'reviews': {'reviews.read'}}


def number(value):
    return str(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def clipped(value, maximum=200):
    return str(value)[:maximum]


def blank(kind, reason=None):
    return {'source': SOURCES[kind], 'updated_at': None, 'source_freshness': {'state': 'unavailable', 'declared_as_of': None},
            'state': 'unavailable' if reason else 'no_data', 'missing_reason': reason or 'no_source_records',
            'counts': {}, 'items': [], 'items_total': 0, 'items_limit': 0, 'truncated': False,
            'basis': {}, 'limitations': []}


def freshness(db, tenant, key, at):
    row = db.scalar(select(DataSourceFreshness).where(DataSourceFreshness.tenant_id == tenant,
        DataSourceFreshness.source_key == key))
    if row is None or row.declared_as_of is None:
        return {'state': 'unavailable', 'declared_as_of': None}
    declared = utc(row.declared_as_of)
    age = (at-declared).total_seconds()
    state = 'future_declaration' if age < 0 else ('stale' if row.expected_interval_hours is not None and age > row.expected_interval_hours*3600 else 'manual_declaration')
    return {'state': state, 'declared_as_of': declared.isoformat(), 'expected_interval_hours': row.expected_interval_hours,
            'version': row.version}


def stamp(rows):
    return max((utc(row.updated_at).isoformat() for row in rows), default=None)


def finish(section, items, counts, limit, updated_at, *, observed):
    section.update(state='observed' if observed else 'no_data', missing_reason=None if observed else 'no_source_records',
                   counts=counts, items=items[:limit], items_total=len(items), items_limit=limit,
                   truncated=len(items)>limit, updated_at=updated_at)
    return section


def build_sections(db, tenant, role, start, end, as_of, timezone, *, item_limit=8, row_limit=10000):
    """Half-open UTC review window and local sales dates; bounded complete-or-missing input.

    SalesDay is an upserted unique SKU/channel/account/day observation, not an event log.
    account is a manual label, never a foreign key or external credential.
    """
    if role not in PERMISSIONS or not tenant:
        raise ValueError('Unknown role or tenant')
    if type(item_limit) is not int or not 1 <= item_limit <= 25 or type(row_limit) is not int or not 1 <= row_limit <= 10000:
        raise ValueError('Invalid digest section limits')
    start, end, at = utc(start), utc(end), utc(as_of)
    if start >= end or end > at or end-start > timedelta(days=31):
        raise ValueError('Invalid completed digest window')
    zone = ZoneInfo(timezone)
    first, last = start.astimezone(zone).date(), end.astimezone(zone).date()
    if start.astimezone(zone).timetz().replace(tzinfo=None).isoformat() != '00:00:00' or end.astimezone(zone).timetz().replace(tzinfo=None).isoformat() != '00:00:00':
        raise ValueError('Digest boundaries must be local midnight')
    allowed = PERMISSIONS[role]
    result = {kind: blank(kind, 'permission_required') if not grants <= allowed else blank(kind) for kind, grants in REQUIRED.items()}
    can_price = REQUIRED['prices'] <= allowed
    can_ad = REQUIRED['advertising'] <= allowed
    can_cover = 'sales.read' in allowed or 'procurement.read' in allowed
    columns = [SKU.id, SKU.code, SKU.name, SKU.stock, SKU.updated_at]
    if can_price:
        columns.append(SKU.price)
    skus = db.scalars(select(SKU).options(load_only(*columns, raiseload=True)).where(SKU.tenant_id == tenant,
        SKU.status != 'archived').order_by(SKU.id).limit(row_limit+1)).all() if 'catalog.read' in allowed else []
    overflow = len(skus)>row_limit
    policy_columns=[ProductPolicy.id,ProductPolicy.sku_id,ProductPolicy.lead_days,ProductPolicy.updated_at]
    if can_price:
        policy_columns.extend([ProductPolicy.price_floor,ProductPolicy.price_ceiling])
    if can_ad:
        policy_columns.append(ProductPolicy.max_drr_pct)
    policies = db.scalars(select(ProductPolicy).options(load_only(*policy_columns,raiseload=True)).join(SKU, SKU.id == ProductPolicy.sku_id).where(
        ProductPolicy.tenant_id == tenant, SKU.tenant_id == tenant, SKU.status != 'archived')
        .order_by(ProductPolicy.id).limit(row_limit+1)).all() if (can_price or can_ad or can_cover) else []
    policy_overflow = len(policies)>row_limit
    policy_by_id = {row.sku_id: row for row in policies} if not policy_overflow else {}
    identity = lambda row: {'sku_id': clipped(row.id, 100), 'code': clipped(row.code, 100), 'name': clipped(row.name)}

    if can_price:
        section = result['prices']
        section['basis'] = {'comparison': 'current_registered_price_vs_current_policy', 'historical_price_changes': False}
        section['source_freshness'] = freshness(db, tenant, 'catalog', at)
        if overflow or policy_overflow:
            section['missing_reason'] = 'row_limit_exceeded'; section['state'] = 'unavailable'
        else:
            items=[]
            for sku in skus:
                policy=policy_by_id.get(sku.id)
                if policy and (sku.price < policy.price_floor or sku.price > policy.price_ceiling):
                    items.append({**identity(sku), 'price': str(sku.price), 'floor': str(policy.price_floor),
                        'ceiling': str(policy.price_ceiling), 'direction': 'below' if sku.price < policy.price_floor else 'above'})
            finish(section, items, {'registered_skus': len(skus), 'policy_skus': len(policy_by_id),
                'outside_corridor': len(items), 'without_policy': sum(sku.id not in policy_by_id for sku in skus)},
                item_limit, stamp([*skus,*policies]), observed=bool(skus))
            if skus and not policy_by_id:
                section.update(state='undefined', missing_reason='no_price_policies')

    coverage_first = last-timedelta(days=14)
    sales=[]
    if can_ad or can_cover:
        sales_columns=[SalesDay.id,SalesDay.sku_id,SalesDay.channel,SalesDay.account,SalesDay.day,SalesDay.units,SalesDay.updated_at]
        if can_ad:
            sales_columns.extend([SalesDay.revenue,SalesDay.ad_spend])
        sales=db.scalars(select(SalesDay).options(load_only(*sales_columns,raiseload=True)).join(SKU,SKU.id == SalesDay.sku_id)
            .where(SalesDay.tenant_id == tenant, SKU.tenant_id == tenant, SKU.status != 'archived',
                SalesDay.day >= min(first,coverage_first), SalesDay.day < last)
            .order_by(SalesDay.day,SalesDay.id).limit(row_limit+1)).all()
    sales_overflow=len(sales)>row_limit

    if can_ad:
        section=result['advertising']
        section['basis']={'first_local_day': first.isoformat(), 'last_local_day_exclusive': last.isoformat(),
            'formula': 'sum(ad_spend)/sum(revenue)*100', 'revenue_basis': 'manual_sales_history_not_finance_ledger',
            'upsert_key': 'tenant_sku_channel_account_day'}
        section['source_freshness']=freshness(db,tenant,'sales_history',at)
        if sales_overflow or policy_overflow:
            section.update(state='unavailable',missing_reason='row_limit_exceeded')
        else:
            period=[row for row in sales if first <= row.day < last]
            # No join by another tenant's account name; unknown manual labels remain explicit.
            accounts=db.execute(select(IntegrationAccount.system,IntegrationAccount.name).where(
                IntegrationAccount.tenant_id == tenant).order_by(IntegrationAccount.id).limit(row_limit+1)).all()
            account_overflow=len(accounts)>row_limit
            registered=set(accounts[:row_limit]);groups=defaultdict(list)
            for row in period:
                groups[(row.sku_id,row.channel,row.account)].append(row)
            items=[]
            for (sku_id,channel,account),rows in sorted(groups.items()):
                revenue=sum((row.revenue for row in rows),Decimal(0));spend=sum((row.ad_spend for row in rows),Decimal(0))
                ratio=spend/revenue*100 if revenue>0 else None
                policy=policy_by_id.get(sku_id)
                items.append({'sku_id': clipped(sku_id,100), 'channel': clipped(channel,20), 'account': clipped(account,100),
                    'account_link': 'registered_tenant_account' if (channel.lower(),account) in registered else ('lookup_limit_exceeded' if account_overflow else 'unregistered_manual_label'),
                    'revenue': str(revenue), 'ad_spend': str(spend), 'drr_pct': number(ratio) if ratio is not None else None,
                    'drr_state': 'observed' if ratio is not None else 'undefined_zero_revenue',
                    'max_drr_pct': str(policy.max_drr_pct) if policy else None,
                    'exceeded': ratio>policy.max_drr_pct if ratio is not None and policy else None,
                    'observed_days': len({row.day for row in rows})})
            finish(section,items,{'observations':len(period),'groups':len(groups),
                'exceeded_groups':sum(row['exceeded'] is True for row in items),
                'undefined_groups':sum(row['drr_pct'] is None for row in items)},item_limit,stamp(period),observed=bool(period))
            section['limitations']=['Manual observations do not prove complete days or all marketplace accounts']

    if REQUIRED['stock'] <= allowed:
        section=result['stock'];section['source_freshness']=freshness(db,tenant,'catalog',at)
        section['basis']={'stock': 'current_registered_sku_stock_not_available_physical_inventory',
            'coverage_start': coverage_first.isoformat(),'coverage_end_exclusive':last.isoformat(),
            'coverage_formula':'stock/(sum(units)/observed_distinct_days)', 'coverage_access':can_cover}
        if overflow or (can_cover and (sales_overflow or policy_overflow)):
            section.update(state='unavailable',missing_reason='row_limit_exceeded')
        else:
            grouped=defaultdict(list)
            for row in sales:
                if coverage_first <= row.day < last:
                    grouped[row.sku_id].append(row)
            items=[]
            for sku in skus:
                rows=grouped[sku.id];days=len({row.day for row in rows});units=sum(row.units for row in rows)
                avg=Decimal(units)/days if days else None
                cover=Decimal(sku.stock)/avg if avg is not None and avg>0 else None
                policy=policy_by_id.get(sku.id)
                risk=sku.stock<=0 or bool(cover is not None and policy and cover<policy.lead_days)
                if risk:
                    items.append({**identity(sku),'registered_stock':sku.stock,'observed_days':days if can_cover else None,
                        'average_daily_units':number(avg) if avg is not None else None,'cover_days':number(cover) if cover is not None else None,
                        'coverage_state': 'permission_required' if not can_cover else ('no_data' if not rows else ('undefined_zero_sales' if not units else 'observed')),
                        'lead_days':policy.lead_days if policy and can_cover else None,
                        'risk_basis':'registered_stock_nonpositive' if sku.stock<=0 else 'coverage_below_lead_days'})
            finish(section,items,{'registered_skus':len(skus),'nonpositive_stock':sum(row.stock<=0 for row in skus),
                'risk_skus':len(items)},item_limit,stamp([*skus,*sales,*policies]),observed=bool(skus))
            section['limitations']=['No reservation, quarantine or real warehouse availability inference',
                'Coverage uses observed days; missing calendar days are not fabricated zero sales']

    if REQUIRED['reviews'] <= allowed:
        section=result['reviews']
        predicate=(Review.tenant_id == tenant, SKU.tenant_id == tenant,
            Review.created_at >= start,Review.created_at < end)
        total,negative,safety,unresolved,latest=db.execute(select(func.count(Review.id),
            func.count(Review.id).filter(Review.rating<=2),func.count(Review.id).filter(Review.safety_flag.is_(True)),
            func.count(Review.id).filter(or_(Review.rating<=2,Review.safety_flag.is_(True)),Review.status.not_in(['sent','closed'])),
            func.max(Review.updated_at)).join(SKU,SKU.id == Review.sku_id).where(*predicate)).one()
        count=db.scalar(select(func.count(Review.id)).join(SKU,SKU.id == Review.sku_id).where(*predicate,or_(Review.rating<=2,Review.safety_flag.is_(True))))
        rows=db.execute(select(Review.id,Review.sku_id,Review.channel,Review.rating,Review.safety_flag,Review.status)
            .join(SKU,SKU.id == Review.sku_id).where(*predicate,or_(Review.rating<=2,Review.safety_flag.is_(True)))
            .order_by(Review.safety_flag.desc(),Review.created_at.desc(),Review.id).limit(item_limit)).all()
        items=[{'review_id':clipped(row.id,100),'sku_id':clipped(row.sku_id,100),'channel':clipped(row.channel,20),
            'rating':row.rating,'safety_flag':row.safety_flag,'status':clipped(row.status,30)} for row in rows]
        finish(section,items,{'registered_in_period':total,'negative':negative,'safety_flagged':safety,
            'unresolved_signals_in_period':unresolved},item_limit,utc(latest).isoformat() if latest else None,observed=bool(total))
        section.update(items_total=count,truncated=count>item_limit)
        section['basis']={'window':'registered_at_half_open_utc_not_marketplace_publication_date','negative':'rating<=2',
            'unresolved':'status_not_sent_or_closed','raw_text_included':False}
        section['limitations']=['Imported time is not original review time; no reply latency or sentiment model inferred']
    return result


def redact_sections(snapshot, user, role):
    """Re-check effective permissions of BOTH reader and target role for persisted data."""
    allowed=permissions(user)&PERMISSIONS.get(role,set())
    result={kind: deepcopy(snapshot.get(kind,blank(kind))) if grants<=allowed else blank(kind,'permission_required')
            for kind,grants in REQUIRED.items()}
    if REQUIRED['stock']<=allowed and not ({'sales.read','procurement.read'} & allowed):
        stock=result['stock']
        stock['items']=[row for row in stock['items'] if row.get('risk_basis')=='registered_stock_nonpositive']
        for row in stock['items']:
            row.update(observed_days=None,average_daily_units=None,cover_days=None,lead_days=None,coverage_state='permission_required')
        stock['basis']['coverage_access']=False
        stock['counts']['risk_skus']=None
        stock.update(items_total=None,truncated=False)
        # Mixed-source freshness must not reveal observations from a revoked source.
        stock['updated_at']=None
    return result
