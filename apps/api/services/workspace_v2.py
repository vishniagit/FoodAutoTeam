"""Tenant-scoped read models. Missing sources stay unknown rather than zero."""
from datetime import date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from sqlalchemy import select, func, and_, or_, String, case
from ..models import SKU, Task, now
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplaceStream as Stream
from ..security import permissions
from .access_scope_guard import sku_predicates, context_for_actor
from .task_visibility import query_visible_tasks
from .task_presenter import task_dict
from .marketplace_work import coverage
from .marketplace_data_policy import STOCK_FRESH_MINUTES
from .offer_units import confirmed_factor


def period(since=None, until=None):
    from fastapi import HTTPException
    end = until or now().astimezone(ZoneInfo('Europe/Moscow')).date()
    start = since or end-timedelta(days=29)
    if start > end or (end-start).days > 365: raise HTTPException(422,'Выберите период до 366 дней с корректными датами')
    return start,end


def source_status(db, tenant):
    # A stream with no verified source contract (Ozon reviews, questions and
    # ads; the WB-only funnel) can never load and is not shown as pending.
    from ..connectors.marketplace_work import CONTRACTS
    from ..connectors.ads_search import search_stream_error
    rows = db.execute(select(Stream,Account).join(Account,and_(Account.id == Stream.account_id,Account.tenant_id == Stream.tenant_id)).where(Stream.tenant_id == tenant).order_by(Account.provider,Stream.kind)).all()
    from .marketplace_work import instant, ACTIVE
    at = now()
    latest = {}
    ranked = select(Job.id, func.row_number().over(partition_by=Job.stream_id,
        order_by=(Job.created_at.desc(), Job.id.desc())).label('position')).where(
        Job.tenant_id == tenant, Job.stream_id.in_([stream.id for stream, _ in rows])).subquery()
    for job in db.scalars(select(Job).join(ranked, ranked.c.id == Job.id).where(
            Job.tenant_id == tenant, ranked.c.position == 1)):
        latest[job.stream_id] = job
    result = []
    for stream, account in rows:
        if (account.provider, stream.kind) not in CONTRACTS or (stream.kind == 'search_queries' and not stream.enabled):
            continue
        job = latest.get(stream.id)
        retry = instant(job.next_attempt_at) if job and job.status in (*ACTIVE, 'scheduled') else None
        queued_behind = False
        if job and job.status == 'scheduled' and retry and retry <= at:
            # A scheduled job whose time has passed waits for an earlier job of the stream
            # (e.g. a rate-limited WB report): show when that one is retried instead.
            ahead = [instant(value) for value in db.scalars(select(Job.next_attempt_at).where(Job.tenant_id == tenant, Job.stream_id == stream.id,
                Job.status.in_((*ACTIVE, 'scheduled')), Job.next_attempt_at.is_not(None)))]
            retry, queued_behind = min((value for value in ahead if value > at), default=None), True
        message=search_stream_error(stream.kind, job.error if job else stream.error) or ''
        quota=message.startswith('Площадка ограничила')
        waiting = bool(job and job.status == 'scheduled' or stream.enabled and retry and retry > at and (quota or not message))
        denied = bool((job.error if job else stream.error) and any(key in (job.error if job else stream.error).lower() for key in ('доступ', 'ключ', '401', '403')))
        status = 'off' if not stream.enabled else 'waiting' if waiting else 'denied' if denied else 'error' if stream.error else 'ready' if stream.last_success_at else 'pending'
        result.append({'id':stream.id, 'provider':account.provider, 'account':account.label, 'kind':stream.kind,
            'enabled':stream.enabled, 'last_success_at':stream.last_success_at, 'status':status,
            'has_error':bool(stream.error), 'status_detail':None if waiting else message or None, 'next_attempt_at':retry, 'error':job.error if job else stream.error,
            'owner_role':'admin', 'action_href':'/tools/marketplace-sources',
            'next_step':'Проверьте доступ ключа и возможности кабинета.' if denied else 'Включите поток после проверки доступа.' if not stream.enabled else
                'В очереди за предыдущей загрузкой этого потока; начнётся после неё.' if queued_behind else
                'Дождитесь запланированного времени; прогресс не сбрасывается.' if waiting else 'Откройте подробности загрузки.' if stream.error else None})
    return result



def metrics(db, tenant, ids, since, until, *, stock_only=False):
    if not ids: return {}
    # Offers uniquely identify each provider's fact. Every join includes tenant.
    linked = and_(Offer.tenant_id == Fact.tenant_id,Offer.account_id == Fact.account_id,Offer.external_sku == Fact.external_sku)
    base = select(Offer.sku_id,Fact.account_id,Fact.kind,Fact.category,func.sum(case((and_(Offer.unit_factor > 0, Offer.confirmed_by.is_not(None), Offer.confirmed_by != ''), Fact.quantity * Offer.unit_factor), else_=0)),func.sum(Fact.amount),func.max(Fact.updated_at),func.min(Fact.updated_at)).join(Offer,linked).where(
        Fact.tenant_id == tenant,Offer.sku_id.in_(ids),or_(and_(not stock_only,Fact.kind == 'sales',Fact.day >= since,Fact.day <= until),and_(Fact.kind == 'stocks',Fact.category.in_(('quantity','available_stock_count'))))).group_by(Offer.sku_id,Fact.account_id,Fact.kind,Fact.category)
    offers = list(db.scalars(select(Offer).where(Offer.tenant_id == tenant,Offer.sku_id.in_(ids))))
    accounts = {a.id:a for a in db.scalars(select(Account).where(Account.tenant_id == tenant))}
    jobs = [] if stock_only else list(db.scalars(select(Job).where(Job.tenant_id == tenant,Job.kind == 'sales',Job.status == 'done',Job.since <= until,Job.until >= since)))
    complete = {a:coverage([j for j in jobs if j.account_id == a],since,until) for a in accounts}
    result = {id:{'units':0,'returns':0,'revenue':Decimal(0),'stock':None,'days_stock':None,'sales_complete':True,'channels':{},'account_channels':{},'updated_at':None,'unit_factor_confirmed':True,'stock_complete':False,'_stock_accounts':set(),'_linked_accounts':set()} for id in ids}
    for offer in offers:
        if offer.account_id not in accounts: continue
        m = result[offer.sku_id]; m['_linked_accounts'].add(offer.account_id); provider = accounts[offer.account_id].provider
        if confirmed_factor(offer) is None: m['unit_factor_confirmed'] = False
        m['sales_complete'] &= complete.get(offer.account_id,False)
        m['channels'].setdefault(provider,{'units':0,'returns':0,'revenue':Decimal(0),'stock':None,'sales_complete':complete.get(offer.account_id,False),'unit_factor_confirmed':True})
        m['account_channels'].setdefault(offer.account_id,{'account_id':offer.account_id,'account':accounts[offer.account_id].label,
            'provider':provider,'units':0,'returns':0,'stock':None,'sales_complete':complete.get(offer.account_id,False),'stock_fresh':False,'unit_factor_confirmed':True})
        m['channels'][provider]['sales_complete'] &= complete.get(offer.account_id,False)
        m['channels'][provider]['unit_factor_confirmed'] &= confirmed_factor(offer) is not None
        m['account_channels'][offer.account_id]['unit_factor_confirmed'] &= confirmed_factor(offer) is not None
    for id,account,kind,category,units,amount,updated,oldest in db.execute(base):
        if account not in accounts: continue
        m = result[id]; channel = m['channels'].get(accounts[account].provider)
        if not channel: continue
        account_channel=m['account_channels'][account]
        if kind == 'stocks':
            from .sla import utc
            fresh=utc(oldest) >= now()-timedelta(minutes=STOCK_FRESH_MINUTES)
            account_channel['stock_fresh']=fresh if account_channel['stock'] is None else account_channel['stock_fresh'] and fresh
            if fresh: m['_stock_accounts'].add(account); channel['_fresh'] = True
            m['stock'] = (m['stock'] or 0)+(units or 0)
            channel['stock'] = (channel['stock'] or 0)+(units or 0)
            account_channel['stock']=(account_channel['stock'] or 0)+(units or 0)
        else:
            key = 'returns' if category == 'return' else 'units'
            m[key] += abs(units or 0); channel[key] += abs(units or 0)
            account_channel[key] += abs(units or 0)
            m['revenue'] += amount or Decimal(0); channel['revenue'] += amount or Decimal(0)
        m['updated_at'] = max(m['updated_at'],updated) if m['updated_at'] else updated
    days = (until-since).days+1
    for m in result.values():
        # No loaded source = unknown. Coverage and factor caveats are explicit.
        if not m['channels']: m['sales_complete'] = False
        m['stock_complete'] = bool(m['account_channels']) and all(c['stock_fresh'] and c['unit_factor_confirmed'] for c in m['account_channels'].values())
        del m['_linked_accounts']; del m['_stock_accounts']
        # Stock cover is known for marketplaces with complete sales and fresh
        # stock; the rest are listed in days_basis so the gap stays visible.
        usable = [c for c in m['channels'].values() if c['sales_complete'] and c['unit_factor_confirmed'] and c['stock'] is not None and c.get('_fresh')]
        m['days_basis'] = sorted(p for p,c in m['channels'].items() if c in usable)
        units = sum(c['units'] for c in usable)
        if usable and units > 0:
            m['days_stock'] = str((Decimal(sum(c['stock'] for c in usable))*days/Decimal(units)).quantize(Decimal('.1')))
        for provider,channel in m['channels'].items():
            channel.pop('_fresh', None)
            channel['stock_fresh']=all(c['stock_fresh'] for c in m['account_channels'].values() if c['provider']==provider)
        for c in [*m['channels'].values(), *m['account_channels'].values()]:
            if not c['unit_factor_confirmed']:c['units']=c['returns']=c['stock']=None
        if not m['unit_factor_confirmed']:
            m['units']=m['returns']=m['stock']=m['days_stock']=None
        m['revenue'] = str(m['revenue'])
        for channel in m['channels'].values(): channel['revenue'] = str(channel['revenue'])
    return result


def products(db,user,since,until,*,q='',status='active',offset=0,limit=100,attention=False,problem=''):
    """attention: each product carries its flags (rule problems, duplicates, missing data); problem narrows to products with one ('any' — any but missing data)."""
    query = select(SKU).where(*sku_predicates(db,context_for_actor(user)))
    flags = {}
    if attention or problem:
        from .attention_v2 import flags as attention_flags, GAPS
        flags = attention_flags(db,user)
    if problem: query = query.where(SKU.id.in_([k for k,v in flags.items() if any((x['key'] not in GAPS) if problem=='any' else x['key']==problem for x in v)]))
    if user['tenant_id'] != 'demo': query = query.where(SKU.code.not_in([f'ST-{i:03d}' for i in range(1,7)]))
    if status: query = query.where(SKU.status == status)
    if q:
        escaped = q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
        pattern = '%'+escaped+'%'
        offer_ids = select(Offer.sku_id).where(Offer.tenant_id == user['tenant_id'],or_(Offer.external_sku.ilike(pattern,escape='\\'),Offer.article.ilike(pattern,escape='\\'),func.cast(Offer.barcodes, String).ilike(pattern,escape='\\')))
        query = query.where(or_(SKU.name.ilike(pattern,escape='\\'),SKU.code.ilike(pattern,escape='\\'),SKU.ean.ilike(pattern,escape='\\'),SKU.id.in_(offer_ids)))
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = list(db.scalars(query.order_by(SKU.name,SKU.id).offset(offset).limit(limit)))
    values = metrics(db,user['tenant_id'],[s.id for s in rows],since,until)
    can_finance = 'finance.read' in permissions(user)
    from ..workspace_v2_models import WorkspaceProductDetail
    details={d.sku_id:d for d in db.scalars(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id==user['tenant_id'],WorkspaceProductDetail.sku_id.in_([s.id for s in rows])))}
    items = []
    for s in rows:
        item = {k:getattr(s,k) for k in ('id','code','name','category','brand','ean','status','version')}
        detail=details.get(s.id)
        item.update(photo_url=detail.photo_url if detail else None,is_bundle=detail.is_bundle if detail else False)
        item.update(values[s.id])
        if attention: item['attention']=flags.get(s.id,[])
        if can_finance:
            item.update(cost=str(s.cost) if s.cost else None,price=str(s.price) if s.price else None,margin=str(((s.price-s.cost)*100/s.price).quantize(Decimal('.1'))) if s.price and s.cost else None)
        else:
            item.pop('revenue',None)
            for channel in item['channels'].values(): channel.pop('revenue',None)
        items.append(item)
    return {'items':items,'total':count,'offset':offset,'limit':limit,'since':str(since),'until':str(until)}


def product(db,user,id,since,until):
    from fastapi import HTTPException
    sku = db.scalar(select(SKU).where(*sku_predicates(db,context_for_actor(user)),SKU.id == id))
    if not sku: raise HTTPException(404,'Товар не найден')
    item = {k:getattr(sku,k) for k in ('id','code','name','category','brand','ean','status','version')}
    from ..workspace_v2_models import WorkspaceProductDetail
    detail=db.scalar(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id==user['tenant_id'],WorkspaceProductDetail.sku_id==sku.id))
    item.update(photo_url=detail.photo_url if detail else None,is_bundle=detail.is_bundle if detail else False)
    item.update(metrics(db,user['tenant_id'],[sku.id],since,until)[sku.id])
    if 'finance.read' in permissions(user):
        item.update(cost=str(sku.cost) if sku.cost else None,price=str(sku.price) if sku.price else None,margin=str(((sku.price-sku.cost)*100/sku.price).quantize(Decimal('.1'))) if sku.price and sku.cost else None)
    else:
        item.pop('revenue',None)
        for channel in item['channels'].values(): channel.pop('revenue',None)
    return item


def day(db,user):
    since,until = period()
    tasks = list(db.scalars(query_visible_tasks(user).where(Task.status.not_in(('done','cancelled'))).order_by(Task.due_at,Task.id).limit(100)))
    items = [task_dict(t,db,user) for t in tasks]
    result = {'roles':user['roles'],'tasks':items,'signals':[t for t in items if t['source'] != 'manual'],
              'decisions':[t for t in items if t['status'] == 'waiting' and t['can_update'] and 'tasks.approve' in permissions(user)],
              'integrations':source_status(db,user['tenant_id']),'kpis':[],'generated_at':now()}
    if 'team.write' in permissions(user):
        from .team_assignment import eligible
        from ..workspace_models import Employee
        result['team_setup'] = {'eligible_people': len(eligible(db, user['tenant_id'])),
            'unassigned': db.scalar(select(func.count(Task.id)).where(Task.tenant_id == user['tenant_id'],
                Task.assignee_id.is_(None), Task.status.not_in(('done', 'cancelled')))),
            'has_profile': bool(db.scalar(select(Employee.id).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id'])))}
    if 'approvals.read' in permissions(user):
        from ..domains.approvals import approvals
        result['approvals'] = [a for a in approvals(user,db) if a.get('can_decide')]
    else: result['approvals'] = []
    if 'catalog.read' in permissions(user):
        catalog = products(db,user,since,until,limit=1000)
        result['kpis'].append({'label':'Товаров в работе','value':str(catalog['total']),'href':'/products'})
        low = sum(1 for p in catalog['items'] if p['days_stock'] is not None and Decimal(p['days_stock']) < 21)
        result['kpis'].append({'label':'Заканчиваются','value':str(low),'href':'/supply'})
        if 'finance.read' in permissions(user):
            revenue = sum((Decimal(p['revenue']) for p in catalog['items']),Decimal(0))
            result['kpis'].append({'label':'Выручка за 30 дней','value':str(revenue),'format':'money','href':'/sales','complete':all(p['sales_complete'] for p in catalog['items'])})
    return result
