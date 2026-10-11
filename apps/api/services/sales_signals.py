from .task_transitions import change_status
"""Local recorded observations; no campaign inference or external changes."""
from datetime import date, timedelta
from decimal import Decimal, localcontext
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import load_only
from ..calendar_models import BusinessCalendar
from ..models import SKU, Task, now
from ..signal_models import SalesSignalPolicy, SalesSignalEvaluation
from ..workspace_models import ProductPolicy, SalesDay
from ..security import permissions
from .audit import log
from .operations import exception_task, emit, claim
from .pagination import utc
from .sku_matrix import digest

KINDS=('advertising_drr','stock_coverage','stock_overstock')
LIMIT=5000
ROLES={'advertising_drr':'marketplace_manager','stock_coverage':'buyer','stock_overstock':'marketplace_manager'}
DEFAULTS={'version':0,'enabled':False,'min_clicks_per_day':30,'max_observation_age_days':3,'min_sales_observed_days':14,'overstock_days':None,'source_note':''}


def policy_data(row):return {key:getattr(row,key) for key in DEFAULTS} if row else dict(DEFAULTS)


def policy_query(tenant,sku):return select(SalesSignalPolicy).where(SalesSignalPolicy.tenant_id==tenant,SalesSignalPolicy.sku_id==sku)


def ratio(a,b):
    with localcontext() as context:
        context.prec=50
        return str((Decimal(a)/Decimal(b)).quantize(Decimal('0.000001')))


def evaluate(db,user,sku_id,instant=None,lock=False,policy=None):
    instant=utc(instant or now());tenant=user['tenant_id']
    if policy is None:policy=db.scalar(policy_query(tenant,sku_id).with_for_update() if lock else policy_query(tenant,sku_id))
    config=policy_data(policy)
    query=select(SKU).options(load_only(SKU.id,SKU.code,SKU.name,SKU.stock,SKU.status,SKU.version,SKU.updated_at,raiseload=True)).where(SKU.tenant_id==tenant,SKU.id==sku_id).execution_options(populate_existing=True)
    sku=db.scalar(query.with_for_update() if lock else query)
    if sku is None:raise HTTPException(404,'Товар не найден в вашей организации')
    cq=select(BusinessCalendar.timezone).where(BusinessCalendar.tenant_id==tenant)
    calendar=db.scalar(cq.with_for_update() if lock else cq)
    timezone=calendar or 'Europe/Moscow'
    try:day=instant.astimezone(ZoneInfo(timezone)).date()
    except ZoneInfoNotFoundError:raise HTTPException(422,'Проверьте часовой пояс рабочего календаря') from None
    anchor=day-timedelta(days=1);start=anchor-timedelta(days=13)
    pq=select(ProductPolicy).where(ProductPolicy.tenant_id==tenant,ProductPolicy.sku_id==sku_id).execution_options(populate_existing=True)
    product=db.scalar(pq.with_for_update() if lock else pq)
    sq=select(SalesDay).options(load_only(SalesDay.id,SalesDay.day,SalesDay.channel,SalesDay.account,SalesDay.units,SalesDay.stock,SalesDay.revenue,SalesDay.ad_spend,SalesDay.clicks,SalesDay.updated_at,raiseload=True)).where(SalesDay.tenant_id==tenant,SalesDay.sku_id==sku_id,SalesDay.day>=start,SalesDay.day<=anchor).order_by(SalesDay.id).limit(LIMIT+1).execution_options(populate_existing=True)
    observations=db.scalars(sq.with_for_update() if lock else sq).all()
    bounded=len(observations)>LIMIT
    observations=observations[:LIMIT]
    # One row per tenant/SKU/channel/account/date is enforced by source model.
    accounts=sorted({(row.channel,row.account) for row in observations})
    dates=sorted({row.day for row in observations});latest=max(dates,default=None)
    recent={anchor-timedelta(days=i) for i in range(3)}
    daily={date:{'revenue':Decimal(0),'spend':Decimal(0),'clicks':0,'accounts':set()} for date in recent}
    for row in observations:
        if row.day in daily:
            daily[row.day]['revenue']+=row.revenue;daily[row.day]['spend']+=row.ad_spend;daily[row.day]['clicks']+=row.clicks
            daily[row.day]['accounts'].add((row.channel,row.account))
    fresh=bool(latest and (day-latest).days<=config['max_observation_age_days'])
    common={'sku_id':sku.id,'sku_code':sku.code,'sku_name':sku.name,'business_date':day.isoformat(),
        'window':{'start':start.isoformat(),'end':anchor.isoformat(),'timezone':timezone,'completed_days_only':True},
        'freshness':{'latest_observation_date':latest.isoformat() if latest else None,'age_days':(day-latest).days if latest else None,'fresh':fresh,'max_age_days':config['max_observation_age_days'],'external_verified':False},
        'observed_days':len(dates),'account_count':len(accounts),'account_basis':'manually_recorded_channel_account_labels_not_verified_cabinets',
        'stock_basis':'registered_SKU_stock_not_physical_marketplace_or_available_stock','registered_stock':sku.stock,
        'source_basis':'manual_sales_day_upsert_per_tenant_sku_channel_account_date','source_limit':LIMIT,'source_truncated':bounded,
        'policy':config,'source_updated_at':max((utc(row.updated_at) for row in observations),default=None).isoformat() if observations else None}
    missing='source_limit_exceeded' if bounded else ('no_observations' if not observations else ('stale_source' if not fresh else None))
    signals=[]
    def result(kind,state,reason,**facts):signals.append({'kind':kind,'state':state,'reason':reason,**facts})
    if missing:result('advertising_drr','insufficient_data',missing)
    elif product is None:result('advertising_drr','insufficient_data','missing_product_thresholds')
    elif any(daily[d]['accounts']!=set(accounts) for d in recent):result('advertising_drr','insufficient_data','incomplete_three_days_or_account_coverage')
    elif any(daily[d]['revenue']<=0 for d in recent):result('advertising_drr','undefined','zero_revenue_in_three_days')
    elif any(daily[d]['clicks']<config['min_clicks_per_day'] for d in recent):result('advertising_drr','insufficient_data','below_minimum_clicks')
    else:
        exceeded=all(daily[d]['spend']*100>daily[d]['revenue']*product.max_drr_pct for d in recent)
        result('advertising_drr','risk' if exceeded else 'clear','three_complete_days_above_sku_limit' if exceeded else 'sku_drr_not_exceeded_three_days',
            min_clicks_per_day=config['min_clicks_per_day'],max_drr_pct=str(product.max_drr_pct),
            days=[{'day':d.isoformat(),'clicks':daily[d]['clicks'],'revenue':str(daily[d]['revenue']),'ad_spend':str(daily[d]['spend']),'drr_pct':ratio(daily[d]['spend']*100,daily[d]['revenue'])} for d in sorted(recent)])
    units=sum(row.units for row in observations)
    coverage_state='insufficient_data' if missing or len(dates)<config['min_sales_observed_days'] else None
    coverage_reason=missing or 'below_minimum_observed_sales_days'
    if coverage_state:
        for kind in KINDS[1:]:result(kind,coverage_state,coverage_reason)
    elif units==0:
        for kind in KINDS[1:]:result(kind,'undefined','zero_observed_sales')
    else:
        # Do not round before comparison, nor impute absent dates as zero.
        cover_numerator=Decimal(sku.stock)*len(dates)
        facts={'observed_units':units,'average_daily_units':ratio(units,len(dates)),
            'cover_days':ratio(cover_numerator,units),'denominator_basis':'number_of_observed_business_dates_missing_days_not_zero_imputed'}
        if product is None:result('stock_coverage','insufficient_data','missing_product_thresholds',**facts)
        else:
            risk=cover_numerator<Decimal(units)*product.lead_days
            result('stock_coverage','risk' if risk else 'clear','registered_coverage_below_lead_days' if risk else 'registered_coverage_at_least_lead_days',lead_days=product.lead_days,**facts)
        if config['overstock_days'] is None:result('stock_overstock','disabled','overstock_threshold_not_configured',**facts)
        else:
            risk=cover_numerator>Decimal(units)*config['overstock_days']
            result('stock_overstock','risk' if risk else 'clear','registered_coverage_above_overstock_days' if risk else 'registered_coverage_within_overstock_days',overstock_days=config['overstock_days'],paid_storage_verified=False,**facts)
    if sku.status!='active':
        signals=[{'kind':kind,'state':'disabled','reason':'sku_not_active'} for kind in KINDS]
    source={'common':common,'signals':signals,'sku_version':sku.version,'sku_updated_at':utc(sku.updated_at).isoformat(),
        'product_policy':{'max_drr_pct':str(product.max_drr_pct),'lead_days':product.lead_days,'updated_at':utc(product.updated_at).isoformat()} if product else None,
        'observations':[{'id':r.id,'day':r.day.isoformat(),'channel':r.channel,'account':r.account,'units':r.units,'stock':r.stock,'revenue':str(r.revenue),'ad_spend':str(r.ad_spend),'clicks':r.clicks,'updated_at':utc(r.updated_at).isoformat()} for r in observations]}
    return {**common,'signals':signals,'preview_hash':digest(source),'source_hash':digest(source),'external_writes':0,'campaign_basis':'not_available_sku_aggregation_only'}


def redact(snapshot,user):
    if 'finance.read' in permissions(user):return snapshot
    copy={**snapshot,'signals':[{k:v for k,v in row.items() if k not in {'days','max_drr_pct','drr_pct','revenue','ad_spend'}} for row in snapshot['signals']]}
    return copy


def record(db,user,sku_id,instant=None,expected_version=None,expected_hash=None):
    if db.get_bind().dialect.name=='sqlite':db.execute(text('UPDATE sales_signal_policies SET id=id WHERE 0=1'))
    policy=db.scalar(policy_query(user['tenant_id'],sku_id).with_for_update().execution_options(populate_existing=True))
    if not policy or not policy.enabled:raise HTTPException(409,'Сначала явно включите внутренние сигналы SKU')
    snapshot=evaluate(db,user,sku_id,instant,True,policy);rows=[];created=0
    if (expected_version is not None and policy.version!=expected_version) or (expected_hash is not None and snapshot['source_hash']!=expected_hash):
        raise HTTPException(409,'Настройка или источники изменились; повторите предпросмотр')
    business_date=date.fromisoformat(snapshot['business_date'])
    for signal in snapshot['signals']:
        existing=db.scalar(select(SalesSignalEvaluation).where(SalesSignalEvaluation.tenant_id==user['tenant_id'],SalesSignalEvaluation.sku_id==sku_id,
            SalesSignalEvaluation.kind==signal['kind'],SalesSignalEvaluation.policy_version==policy.version,
            SalesSignalEvaluation.business_date==business_date,SalesSignalEvaluation.source_hash==snapshot['source_hash']))
        if existing:rows.append(existing);continue
        source='sales_signal_'+signal['kind'];task=None;closed_task_ids=[]
        if signal['state']=='risk':
            task=exception_task(db,user['tenant_id'],source,sku_id,{'advertising_drr':'Проверить превышение ДРР по SKU','stock_coverage':'Проверить покрытие зарегистрированного запаса SKU','stock_overstock':'Проверить избыточное покрытие зарегистрированного запаса SKU'}[signal['kind']],ROLES[signal['kind']]);db.flush()
        elif signal['state']=='clear':
            for active in db.scalars(select(Task).where(Task.tenant_id==user['tenant_id'],Task.source==source,Task.object_ref==sku_id,Task.status.not_in(['done','cancelled'])).with_for_update().execution_options(populate_existing=True)):
                change_status(db,active,active.version,'done',mode='domain_condition',source_kind='sales_signal.'+signal['kind'],actor=user.get('id') or None);closed_task_ids.append(active.id)
        row=SalesSignalEvaluation(id=str(uuid4()),tenant_id=user['tenant_id'],sku_id=sku_id,kind=signal['kind'],policy_version=policy.version,
            business_date=business_date,source_hash=snapshot['source_hash'],state=signal['state'],snapshot={**snapshot,'signals':[{**signal,'closed_task_ids':closed_task_ids[:1]}]},task_id=task.id if task else None,actor=user['id'])
        db.add(row);db.flush();rows.append(row);created+=1
        log(db,user,'sales_signal.evaluated',{'evaluation_id':row.id,'sku_id':sku_id,'kind':row.kind,'state':row.state,'source_hash':row.source_hash,'task_id':row.task_id,'closed_task_ids':closed_task_ids[:1]})
        if task:emit(db,user['tenant_id'],'stock.below_threshold' if row.kind=='stock_coverage' else 'sales_signal.risk_detected',{'evaluation_id':row.id,'sku_id':sku_id,'kind':row.kind})
    return {'items':[present(row,user) for row in rows],'created':created,'external_writes':0}


def present(row,user):return {'id':row.id,'created_at':row.created_at,'actor':row.actor,'task_id':row.task_id,'policy_version':row.policy_version,**redact(row.snapshot,user)}


def scan(db,instant=None,limit=100,after_id=None):
    if type(limit) is not int or not 1<=limit<=100:raise ValueError('Bounded scan requires limit 1..100')
    query=select(SalesSignalPolicy).where(SalesSignalPolicy.enabled==True)
    if after_id is not None:query=query.where(SalesSignalPolicy.id>after_id)
    policies=db.scalars(query.order_by(SalesSignalPolicy.id).limit(limit+1)).all()
    results=[]
    for policy in policies[:limit]:results.append(record(db,{'id':'system:sales-signals','tenant_id':policy.tenant_id,'roles':['head']},policy.sku_id,instant))
    return {'processed':len(results),'created':sum(r['created'] for r in results),'next_id':policies[limit-1].id if len(policies)>limit else None,'has_more':len(policies)>limit,'external_writes':0}
