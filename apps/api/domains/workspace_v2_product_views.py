"""Workspace product readouts, catalog maintenance and linked work."""
from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select, func, case
from ..security import db_session, require, permissions
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact
from ..models import SKU, Task
from ..workspace_models import Supplier, PurchaseOrder
from ..services import workspace_v2 as read
from ..services.offer_units import add_known
from ..services.assortment import suggestions
from ..services.operations import claim, resolve_task
from ..services.audit import log
from ..services.task_visibility import query_visible_tasks
from ..services.task_presenter import task_dict
from ..services.access_scope_guard import sku_predicates,context_for_actor
from ..workspace_v2_schemas import ProductView
from .workspace_v2_router import router


@router.get('/products/documents')
def product_documents_registry(user=Depends(require('compliance.read')),db=Depends(db_session)):
    """Quality documents by product: valid, soon, expired or missing."""
    from ..services import quality_docs_v2
    return quality_docs_v2.listing(db,user)


@router.get('/products/specs')
def product_specs(user=Depends(require('catalog.read')),db=Depends(db_session)):
    """Food information by product and what is missing."""
    from ..services import specs_v2
    return specs_v2.listing(db,user)


@router.get('/products/attributes')
def product_attributes(user=Depends(require('catalog.read')),db=Depends(db_session)):
    """Handling notes by product with owner roles and sources."""
    from ..services import attributes_v2
    return attributes_v2.listing(db,user)


@router.get('/products/readiness')
def product_readiness(user=Depends(require('catalog.read')),db=Depends(db_session)):
    """Each product's readiness: food info, documents, suppliers, lots."""
    from ..services import readiness_v2
    return readiness_v2.listing(db,user)


@router.get('/products/fill')
def products_fill(user=Depends(require('catalog.read')),db=Depends(db_session)):
    """Products missing a barcode, category or brand, with suggestions."""
    from ..services import fill_v2
    return fill_v2.listing(db,user)


class FillInput(BaseModel):
    version:int=Field(ge=1)
    ean:str=Field('',max_length=13)
    category:str=Field('',max_length=100)
    brand:str=Field('',max_length=120)


class FillManyInput(BaseModel):
    sku_ids:list[str]=Field(min_length=1,max_length=200)
    category:str=Field('',max_length=100)
    brand:str=Field('',max_length=120)


@router.post('/products/fill')
def products_fill_many(body:FillManyInput,user=Depends(require('catalog.write')),db=Depends(db_session)):
    """One category or brand for the products ticked in the registry."""
    from ..services import fill_v2
    result=fill_v2.fill_many(db,user,list(dict.fromkeys(body.sku_ids)),{'category':body.category,'brand':body.brand})
    db.commit()
    return result


class ArchiveInput(BaseModel):
    # Keep the existing OpenAPI component name when Pydantic qualifies it.
    __module__ = 'apps.api.domains.workspace_v2'

    sku_ids:list[str]=Field(min_length=1,max_length=200)
    restore:bool=False


@router.post('/products/archive')
def products_archive(body:ArchiveInput,user=Depends(require('catalog.write')),db=Depends(db_session)):
    """Ticked products into the archive, or back from it as drafts."""
    from ..services import fill_v2
    result=fill_v2.archive_many(db,user,list(dict.fromkeys(body.sku_ids)),body.restore)
    db.commit()
    return result


@router.patch('/products/{sku_id}/fill')
def product_fill(sku_id:str,body:FillInput,user=Depends(require('catalog.write')),db=Depends(db_session)):
    from ..services import fill_v2
    result=fill_v2.fill(db,user,sku_id,body.version,body.model_dump(exclude={'version'}))
    db.commit()
    return result


@router.get('/products/attention')
def products_attention(status:Literal['active','draft','paused','archived','']='active',user=Depends(require('catalog.read')),db=Depends(db_session)):
    """How many products of the status have each kind of flag."""
    from ..services import attention_v2
    return attention_v2.counts(db,user,status)


@router.get('/products/unmatched')
def unmatched(offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100),user=Depends(require('catalog.read')),db=Depends(db_session)):
    rows=db.execute(select(Offer,Account.provider).join(Account,and_(Account.id==Offer.account_id,Account.tenant_id==Offer.tenant_id)).where(Offer.tenant_id==user['tenant_id'],Offer.sku_id.is_(None)).order_by(Offer.id).offset(offset).limit(limit+1)).all()
    skus=list(db.scalars(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.status!='archived')))
    return {'items':[{'id':o.id,'provider':provider,'article':o.article,'name':o.name,'external_sku':o.external_sku,'barcodes':o.barcodes,'version':o.version,'suggestions':suggestions(o,skus)} for o,provider in rows[:limit]],'has_more':len(rows)>limit}


class LinkOffer(BaseModel):
    sku_id:str
    version:int=Field(ge=1)
    unit_factor:int=Field(ge=1,le=10000)
    packaging:Literal['single','pack','bundle']='single'


@router.patch('/products/unmatched/{offer_id}')
def link(offer_id:str,body:LinkOffer,user=Depends(require('catalog.write')),db=Depends(db_session)):
    offer=db.scalar(select(Offer).where(Offer.tenant_id==user['tenant_id'],Offer.id==offer_id).with_for_update())
    sku=db.scalar(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==body.sku_id,SKU.status!='archived'))
    if not offer or not sku:raise HTTPException(404,'Товар или предложение не найдено')
    if offer.version!=body.version:raise HTTPException(409,'Связь уже изменена. Обновите страницу')
    claim(db,offer,body.version)
    offer.sku_id=sku.id;offer.unit_factor=body.unit_factor;offer.packaging=body.packaging;offer.confirmed_by=user['id']
    resolve_task(db,user['tenant_id'],'marketplace_mapping',offer.id)
    log(db,user,'assortment.offer_confirmed',{'offer_id':offer.id,'sku_id':sku.id,'unit_factor':body.unit_factor})
    db.commit()
    return {'ok':True,'version':offer.version}


@router.get('/products/content-audit')
def content_audit(user=Depends(require('content.read')),db=Depends(db_session)):
    from ..services import content_v2
    return content_v2.audit(db,user)


@router.get('/products/{sku_id}/content')
def product_content(sku_id:str,user=Depends(require('content.read')),db=Depends(db_session)):
    from ..services import content_v2
    return content_v2.product(db,user,sku_id)


@router.get('/products/{sku_id}/documents')
def product_documents(sku_id:str,user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import content_v2
    return content_v2.documents(db,user,sku_id)


class ContentTask(BaseModel):
    ref:str=Field(min_length=3,max_length=200)
    role:Literal['designer','product_manager']='designer'
    note:str=Field(default='',max_length=300)


@router.post('/products/content/task')
def product_content_task(body:ContentTask,user=Depends(require('content.write')),db=Depends(db_session)):
    """The site never edits marketplace cards: it hands the fix to a person."""
    from ..services import content_v2
    from ..domains.growth import scrub
    task=content_v2.content_task(db,user,body.ref,body.role,scrub(body.note.strip()))
    db.commit()
    return {'task_id':task.id,'title':task.title,'role':task.role,'external_writes':0}


@router.get('/products/{sku_id}/summary',response_model=ProductView,response_model_exclude_unset=True)
def summary(sku_id:str,since:date|None=None,until:date|None=None,user=Depends(require('catalog.read')),db=Depends(db_session)):
    start,end=read.period(since,until);item=read.product(db,user,sku_id,start,end)
    offers=db.execute(select(Offer,Account.provider).join(Account,and_(Account.id==Offer.account_id,Account.tenant_id==Offer.tenant_id)).where(Offer.tenant_id==user['tenant_id'],Offer.sku_id==sku_id)).all()
    item['offers']=[{'id':o.id,'provider':p,'external_sku':o.external_sku,'article':o.article,'barcodes':o.barcodes,'unit_factor':o.unit_factor,'packaging':o.packaging,'confirmed_by':o.confirmed_by,'version':o.version} for o,p in offers]
    item['tasks']=[task_dict(t,db,user) for t in db.scalars(query_visible_tasks(user).where(or_(Task.object_ref==sku_id,Task.object_ref.startswith(sku_id+':',autoescape=True)),Task.status.not_in(('done','cancelled'))))] if 'tasks.read' in permissions(user) else []
    from ..services.attention_v2 import flags as attention_flags
    item['attention']=attention_flags(db,user).get(sku_id,[])
    return item


@router.get('/products/{sku_id}/tasks')
def product_tasks(sku_id:str,user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Open tasks about the product and those closed in the last 90 days."""
    from ..services import tasks_v2
    if not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id)):raise HTTPException(404,'Товар не найден')
    return tasks_v2.for_product(db,user,sku_id)


class ProductTaskInput(BaseModel):
    title:str=Field(min_length=3,max_length=200)
    role:str
    priority:Literal['normal','high']='normal'
    due_days:int=Field(default=2,ge=1,le=365)


class ProductTasksInput(ProductTaskInput):
    sku_ids:list[str]=Field(min_length=1,max_length=100)


@router.post('/products/tasks',status_code=201)
def create_product_tasks(body:ProductTasksInput,user=Depends(require('tasks.write')),db=Depends(db_session)):
    """The same task for several products from the registry: one per product."""
    from ..services import tasks_v2
    ids=list(dict.fromkeys(body.sku_ids))
    skus={s.id:s for s in db.scalars(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id.in_(ids)))}
    if len(skus)!=len(ids):raise HTTPException(404,'Часть товаров не найдена')
    if len(body.title.strip())<3:raise HTTPException(422,'Введите название задачи')
    tasks=[tasks_v2.create_for_product(db,user,skus[i],body.title.strip(),body.role,body.priority,body.due_days) for i in ids]
    db.commit()
    return {'created':len(tasks),'ids':[t.id for t in tasks]}


@router.post('/products/{sku_id}/tasks',status_code=201)
def create_product_task(sku_id:str,body:ProductTaskInput,user=Depends(require('tasks.write')),db=Depends(db_session)):
    from ..services import tasks_v2
    sku=db.scalar(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id))
    if not sku:raise HTTPException(404,'Товар не найден')
    if len(body.title.strip())<3:raise HTTPException(422,'Введите название задачи')
    task=tasks_v2.create_for_product(db,user,sku,body.title.strip(),body.role,body.priority,body.due_days)
    db.commit()
    return {'id':task.id,'title':task.title,'role':task.role}


@router.get('/products/{sku_id}/supply')
def product_supply(sku_id:str,user=Depends(require('procurement.read')),db=Depends(db_session)):
    """The order recommendation for one product, computed as in the order list."""
    from .workspace_v2_buying import supply_period, supply_basis, supply_line

    start,end=supply_period(db,user);catalog=read.products(db,user,start,end,status='',limit=1000)
    p=next((x for x in catalog['items'] if x['id']==sku_id),None)
    if p is None:raise HTTPException(404,'Товар не найден')
    return {**supply_line(p,supply_basis(db,user)),'status':p['status']}


@router.get('/products/{sku_id}/orders')
def product_orders(sku_id:str,user=Depends(require('procurement.read')),db=Depends(db_session)):
    """Supplier orders for the product: those still coming with the expected date, and lately received."""
    from datetime import timedelta
    from ..models import now
    from ..services import procurement_reads
    from ..services.tasks_v2 import ZONE
    if not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id)):raise HTTPException(404,'Товар не найден')
    names={'draft':'Черновик','approved':'Согласован','ordered':'Заказан','in_transit':'В пути','received':'Получен','cancelled':'Отменён'}
    today=now().astimezone(ZONE).date()
    rows=list(db.scalars(procurement_reads.order_query(user).where(PurchaseOrder.sku_id==sku_id,PurchaseOrder.status!='cancelled').order_by(PurchaseOrder.expected_on)))
    suppliers=dict(db.execute(select(Supplier.id,Supplier.name).where(Supplier.tenant_id==user['tenant_id'],Supplier.id.in_({r.supplier_id for r in rows}))).all()) if rows else {}
    view=lambda r:{'id':r.id,'status':r.status,'status_name':names.get(r.status,r.status),'quantity':r.quantity,'expected_on':r.expected_on.isoformat(),
                   'supplier':suppliers.get(r.supplier_id,''),'late':r.status!='received' and r.expected_on<today,'href':'/supply/orders/'+r.id}
    coming=[view(r) for r in rows if r.status!='received']
    received=[view(r) for r in sorted(rows,key=lambda r:r.expected_on,reverse=True) if r.status=='received' and r.expected_on>=today-timedelta(days=90)][:5]
    return {'coming':coming,'coming_units':sum(o['quantity'] for o in coming if o['status']!='draft'),'received':received}


@router.get('/products/{sku_id}/changes')
def product_changes(sku_id:str,user=Depends(require('catalog.read')),db=Depends(db_session)):
    """What happened to the product and who did it, newest first."""
    from ..services import product_log_v2
    if not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id)):raise HTTPException(404,'Товар не найден')
    return product_log_v2.changes(db,user,sku_id)


@router.get('/products/{sku_id}/duplicates')
def product_duplicates(sku_id:str,user=Depends(require('catalog.read')),db=Depends(db_session)):
    """Products this one probably duplicates, and which of the pair stays."""
    from ..services import duplicates_v2
    return {'items':[p for p in duplicates_v2.candidates(db,user) if sku_id in (p['target']['id'],p['source']['id'])]}


class MergeInput(BaseModel):
    source_id:str
    target_id:str
    source_version:int
    target_version:int


@router.post('/products/merge')
def merge_products(body:MergeInput,user=Depends(require('catalog.write')),db=Depends(db_session)):
    """Move the copy's marketplace offers to the working product and archive the copy."""
    from ..services import duplicates_v2
    result=duplicates_v2.merge(db,user,body.source_id,body.target_id,body.source_version,body.target_version)
    db.commit()
    return result


@router.get('/products/{sku_id}/{tab}')
def product_tab(sku_id:str,tab:Literal['data','channels','sales','stock','history','reviews'],since:date|None=None,until:date|None=None,user=Depends(require('catalog.read')),db=Depends(db_session)):
    start,end=read.period(since,until);item=read.product(db,user,sku_id,start,end)
    if tab=='reviews':
        if 'reviews.read' not in permissions(user):raise HTTPException(403,'Нет права просматривать отзывы')
        return product_reviews(db,user,sku_id)
    if tab=='data':
        from ..core_field_provenance_models import CoreFieldProvenance
        from ..workspace_models import BundleComponent
        components=[{'component_id':c.component_id,'name':name,'quantity':c.quantity} for c,name in db.execute(select(BundleComponent,SKU.name).join(SKU,and_(SKU.id==BundleComponent.component_id,SKU.tenant_id==BundleComponent.tenant_id)).where(BundleComponent.tenant_id==user['tenant_id'],BundleComponent.bundle_id==sku_id,*sku_predicates(db,context_for_actor(user))))]
        return {'product':item,'components':components,'provenance':[{'field':p.field_key,'source':p.source_system,'updated_at':p.updated_at,'current':p.sku_version==item['version']} for p in db.scalars(select(CoreFieldProvenance).where(CoreFieldProvenance.tenant_id==user['tenant_id'],CoreFieldProvenance.sku_id==sku_id))]}
    if tab=='channels':return summary(sku_id,since,until,user,db)['offers']
    if tab=='history':
        if 'audit.read' not in permissions(user):raise HTTPException(403,'Нет права просматривать историю изменений')
        from ..core_field_provenance_models import CoreFieldHistory
        return [{'id':r.id,'field':r.field_key,'version':r.version,'created_at':r.created_at,'source':r.source_system} for r in db.scalars(select(CoreFieldHistory).where(CoreFieldHistory.tenant_id==user['tenant_id'],CoreFieldHistory.sku_id==sku_id).order_by(CoreFieldHistory.created_at.desc()).limit(100))]
    query=select(Fact,Account.provider).join(Offer,and_(Offer.tenant_id==Fact.tenant_id,Offer.account_id==Fact.account_id,Offer.external_sku==Fact.external_sku)).join(Account,and_(Account.id==Fact.account_id,Account.tenant_id==Fact.tenant_id)).where(Fact.tenant_id==user['tenant_id'],Offer.sku_id==sku_id,Fact.kind==('stocks' if tab=='stock' else 'sales'))
    if tab=='sales':query=query.where(Fact.day>=start,Fact.day<=end)
    daily=[]
    if tab=='sales':
        sums=query.with_only_columns(Fact.day,Account.provider,func.sum(Fact.quantity*Offer.unit_factor),func.min(case((and_(Offer.unit_factor>0,Offer.confirmed_by.is_not(None),Offer.confirmed_by!=''),1),else_=0))).where(Fact.category=='sale').group_by(Fact.day,Account.provider).order_by(Fact.day)
        daily=[{'day':str(day),'provider':provider,'units':(units or 0) if known else None} for day,provider,units,known in db.execute(sums)]
    if tab=='sales':
        from ..services.funnel_v2 import by_product
        return {'daily':daily,**weekly(db,user,sku_id),'funnel':by_product(db,user['tenant_id']).get(sku_id)}
    if tab=='stock':return stock_view(db,user,sku_id)
    rows=db.execute(query.order_by(Fact.day.desc(),Fact.id).limit(500)).all()
    return {'daily':daily,'items':[{'id':f.id,'provider':p,'day':f.day,'category':f.category,'quantity':f.quantity,'warehouse':f.warehouse,'updated_at':f.updated_at,**({'amount':str(f.amount) if f.amount is not None else None} if 'finance.read' in permissions(user) else {})} for f,p in rows],'limit':500}


def weekly(db,user,sku_id):
    """Eight complete weeks ending yesterday, per marketplace."""
    from datetime import timedelta
    from ..models import now
    from zoneinfo import ZoneInfo
    end=now().astimezone(ZoneInfo('Europe/Moscow')).date()-timedelta(days=1);start=end-timedelta(days=55)
    linked=and_(Offer.tenant_id==Fact.tenant_id,Offer.account_id==Fact.account_id,Offer.external_sku==Fact.external_sku)
    rows=db.execute(select(Fact.day,Account.provider,Fact.category,func.sum(Fact.quantity*Offer.unit_factor),func.min(case((and_(Offer.unit_factor>0,Offer.confirmed_by.is_not(None),Offer.confirmed_by!=''),1),else_=0)),func.sum(Fact.amount)).join(Offer,linked).join(Account,and_(Account.id==Fact.account_id,Account.tenant_id==Fact.tenant_id)).where(
        Fact.tenant_id==user['tenant_id'],Offer.sku_id==sku_id,Fact.kind=='sales',Fact.day>=start,Fact.day<=end).group_by(Fact.day,Account.provider,Fact.category)).all()
    finance='finance.read' in permissions(user)
    weeks=[{'since':str(start+timedelta(days=7*i)),'until':str(start+timedelta(days=7*i+6)),'channels':{}} for i in range(8)]
    for day,provider,category,units,known,amount in rows:
        week=weeks[(day-start).days//7]['channels'].setdefault(provider,{'units':0,'returns':0,**({'revenue':Decimal(0)} if finance else {})})
        key='returns' if category=='return' else 'units'
        week[key]=add_known(week[key],abs(units or 0) if known else None)
        if finance:week['revenue']+=(-abs(amount or 0) if category=='return' else abs(amount or 0))
    for week in weeks:
        for channel in week['channels'].values():
            if finance:channel['revenue']=str(channel['revenue'])
    return {'weeks':weeks,'complete_until':str(end)}


def product_reviews(db,user,sku_id):
    """Rating of one product for 30 days and its latest reviews."""
    from datetime import timedelta
    from ..workspace_models import Review
    from ..services.marketplace_reports import today
    facts={(f.source_id):(f.day,f.raw) for f in db.scalars(select(Fact).where(Fact.tenant_id==user['tenant_id'],Fact.kind=='reviews',Fact.source_id.in_(
        select(Review.source_id).where(Review.tenant_id==user['tenant_id'],Review.sku_id==sku_id))))}
    since=today()-timedelta(days=30);rows=[]
    for r in db.scalars(select(Review).where(Review.tenant_id==user['tenant_id'],Review.sku_id==sku_id)):
        day,raw=facts.get(r.source_id,(r.created_at.date(),{}))
        rows.append({'id':r.id,'channel':r.channel,'rating':r.rating,'text':r.text,'status':r.status,'safety_flag':r.safety_flag,'day':str(day),'answer':((raw or {}).get('answer') or {}).get('text') or None})
    recent=[x for x in rows if x['day']>=str(since)]
    rows.sort(key=lambda x:x['day'],reverse=True)
    return {'average':str((Decimal(sum(x['rating'] for x in recent))/len(recent)).quantize(Decimal('.01'))) if recent else None,'count':len(recent),
            'distribution':{str(n):sum(1 for x in recent if x['rating']==n) for n in range(1,6)},
            'waiting':sum(1 for x in rows if x['status'] in ('new','draft','escalated')),
            'latest':[x for x in rows if x['rating']<=3][:3]+[x for x in rows if x['rating']>3 and x['text']!='Без текста'][:2]}


def stock_view(db,user,sku_id):
    """Available stock per marketplace and warehouse from the current snapshot."""
    linked=and_(Offer.tenant_id==Fact.tenant_id,Offer.account_id==Fact.account_id,Offer.external_sku==Fact.external_sku)
    rows=db.execute(select(Account.provider,Fact.warehouse,func.sum(Fact.quantity*Offer.unit_factor),func.min(case((and_(Offer.unit_factor>0,Offer.confirmed_by.is_not(None),Offer.confirmed_by!=''),1),else_=0)),func.max(Fact.updated_at)).join(Offer,linked).join(Account,and_(Account.id==Fact.account_id,Account.tenant_id==Fact.tenant_id)).where(
        Fact.tenant_id==user['tenant_id'],Offer.sku_id==sku_id,Fact.kind=='stocks',Fact.category.in_(('quantity','available_stock_count'))).group_by(Account.provider,Fact.warehouse)).all()
    providers={}
    for provider,warehouse,units,known,updated in rows:
        if not known:units=None
        item=providers.setdefault(provider,{'provider':provider,'total':0,'warehouses':[],'empty':0,'updated_at':None})
        item['total']=add_known(item['total'],units);item['updated_at']=max(item['updated_at'],updated) if item['updated_at'] else updated
        if units is None or units:item['warehouses'].append({'name':warehouse or 'Без названия','units':units})
        else:item['empty']+=1
    for item in providers.values():item['warehouses'].sort(key=lambda w:-(w['units'] or 0))
    linked_providers=sorted({a for a, in db.execute(select(Account.provider).join(Offer,and_(Offer.account_id==Account.id,Offer.tenant_id==Account.tenant_id)).where(Offer.tenant_id==user['tenant_id'],Offer.sku_id==sku_id))})
    return {'providers':[providers[p] for p in sorted(providers)],'missing':[p for p in linked_providers if p not in providers]}
