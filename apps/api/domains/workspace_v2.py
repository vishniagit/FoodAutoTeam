"""New workspace API, preserving existing domain write contracts."""
from ..security import effective_roles
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select, update, func, case
from sqlalchemy.exc import IntegrityError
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


def days_word(n):
    """«1 день», «3 дня», «30 дней» — the setting may now change the window."""
    tail = n % 100
    word = 'дней' if 11 <= tail <= 14 else {1: 'день', 2: 'дня', 3: 'дня', 4: 'дня'}.get(n % 10, 'дней')
    return f'{n} {word}'
from ..workspace_v2_schemas import ProductPage,ProductView

from ..services.report_cache import cached
from .workspace_finance import router as workspace_finance_router
router = APIRouter(prefix='/v2',tags=['workspace-v2'])

@router.get('/products',response_model=ProductPage,response_model_exclude_unset=True)
def products(q:str=Query('',max_length=120),status:Literal['active','draft','paused','archived','']='active',problem:Literal['','any','stock','sales','rating','review','card','ads','price','duplicate','data','cost']='',offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=1000),since:date|None=None,until:date|None=None,user=Depends(require('catalog.read')),db=Depends(db_session)):
    start,end=read.period(since,until)
    return read.products(db,user,start,end,q=q,status=status,offset=offset,limit=limit,attention=True,problem=problem)

@router.get('/products/export')
def products_export(q:str=Query('',max_length=120),status:Literal['active','draft','paused','archived','']='active',problem:Literal['','any','stock','sales','rating','review','card','ads','price','duplicate','data','cost']='',since:date|None=None,until:date|None=None,user=Depends(require('catalog.read')),db=Depends(db_session)):
    """The registry as on screen (search, status, problem, period), all pages, for Excel."""
    import csv,io
    from fastapi import Response
    start,end=read.period(since,until)
    page=read.products(db,user,start,end,q=q,status=status,offset=0,limit=1000,attention=True,problem=problem)
    finance='finance.read' in permissions(user)
    safe=lambda value:"'"+str(value) if str(value).lstrip().startswith(('=','+','-','@')) else str(value)  # Labels must not become formulas.
    number=lambda value:'' if value is None else str(value).replace('.',',')
    output=io.StringIO();writer=csv.writer(output,delimiter=';')
    writer.writerow(['Артикул','Товар','Категория','Бренд','Площадки','Продано, шт.','Возвраты, шт.',*(['Выручка, руб.'] if finance else []),'Запас, шт.','Дней запаса','Требует внимания','Период с','Период по'])
    for p in page['items']:
        writer.writerow([safe(p['code']),safe(p['name']),safe(p['category']),safe(p['brand'] or ''),', '.join('WB' if k=='wb' else 'Ozon' for k in p['channels']),
            number(p['units']),number(p['returns']),*([number(p.get('revenue'))] if finance else []),number(p['stock']),number(p['days_stock']),
            ', '.join(a['label']+(f' ({a["count"]})' if a['count']>1 else '') for a in p['attention']),str(start),str(end)])
    log(db,user,'products.exported',{'count':len(page['items']),'status':status,'problem':problem})
    db.commit()
    return Response(('\ufeff'+output.getvalue()).encode('utf-8'),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="products-{start}-{end}.csv"'})


@router.get('/products/pipeline')
def products_pipeline(user=Depends(require('ideas.read')),db=Depends(db_session)):
    """New products by stage, from idea to launch, with the next step for each."""
    from ..services import pipeline_v2
    return pipeline_v2.listing(db,user)

@router.get('/products/ideas')
def products_ideas(user=Depends(require('ideas.read')),db=Depends(db_session)):
    """Every idea with its score by factor, economics and the committee decision."""
    from ..services import ideas_v2
    return ideas_v2.listing(db,user)

class IdeaEdit(BaseModel):
    version:int=Field(ge=1)
    title:str=Field(min_length=3,max_length=200)
    concept:str=Field(min_length=3,max_length=4000)
    price:Decimal=Field(gt=0,max_digits=18,decimal_places=2)
    cost:Decimal=Field(ge=0,max_digits=18,decimal_places=2)
    fees_pct:Decimal=Field(ge=0,le=100,max_digits=8,decimal_places=2)
    min_margin_pct:Decimal=Field(ge=0,le=100,max_digits=8,decimal_places=2)
    components:dict[Literal['demand_growth','competition','margin','fit','social','season_risk'],Annotated[Decimal,Field(ge=0,le=1,max_digits=3,decimal_places=2)]]

@router.put('/products/ideas/{idea_id}')
def products_idea_edit(idea_id:str,body:IdeaEdit,user=Depends(require('ideas.write')),db=Depends(db_session)):
    """Recalculate a draft idea: price, cost, fees and the factor scores."""
    from ..services import ideas_v2
    result=ideas_v2.edit(db,user,idea_id,body)
    db.commit()
    return result

@router.get('/products/samples')
def products_samples(sku_id:str|None=Query(None,max_length=64),user=Depends(require('samples.read')),db=Depends(db_session)):
    """Supplier samples by stage with the next step; optionally for one product."""
    from ..services import samples_v2
    return samples_v2.listing(db,user,sku_id)

@router.get('/supply/suppliers')
def supply_suppliers(user=Depends(require('suppliers.read')),db=Depends(db_session)):
    """Suppliers by funnel stage with terms, quotes, samples, orders and contract."""
    from ..services import suppliers_v2
    return suppliers_v2.listing(db,user)

class SupplierTerms(BaseModel):
    version:int=Field(ge=1)
    country:str=Field(min_length=2,max_length=100)
    language:str=Field(min_length=2,max_length=60)
    lead_days:int=Field(ge=1,le=365)
    moq:int=Field(ge=1,le=1000000)
    pack_size:int=Field(ge=1,le=1000000)

@router.put('/supply/suppliers/{supplier_id}')
def supply_supplier_terms(supplier_id:str,body:SupplierTerms,user=Depends(require('suppliers.write')),db=Depends(db_session)):
    """Edit a supplier's terms: country, language, lead time, MOQ and pack size."""
    from ..services import suppliers_v2
    result=suppliers_v2.terms(db,user,supplier_id,body)
    db.commit()
    return result

@router.get('/supply/rfq')
def supply_rfq(user=Depends(require('suppliers.read')),db=Depends(db_session)):
    """Requests for quotes with stage, deadline, text to send and history."""
    from ..services import rfq_v2
    return rfq_v2.listing(db,user)

@router.get('/supply/orders')
def supply_orders(supplier:str|None=None,sku:str|None=None,user=Depends(require('procurement.read')),db=Depends(db_session)):
    """Orders to suppliers: stage, money, receipts, tasks and the next step."""
    from ..services import purchase_orders_v2
    return purchase_orders_v2.listing(db,user,supplier,sku)

@router.get('/supply/lots')
def supply_lots(user=Depends(require('procurement.read')),db=Depends(db_session)):
    """Lots on the own warehouse by shelf life, quarantine and write-offs."""
    from ..services import lots_v2
    return lots_v2.listing(db,user)

@router.get('/supply/sourcing')
def supply_sourcing(user=Depends(require('catalog.read')),db=Depends(db_session)):
    """Primary and reserve suppliers of each product with their terms."""
    from ..services import sourcing_v2
    return sourcing_v2.listing(db,user)

@router.get('/supply/shipments')
def supply_shipments(user=Depends(require('procurement.read')),db=Depends(db_session)):
    """Shipments to marketplace warehouses: planned, sent, accepted and the next step."""
    from ..services import shipment_plans,shipment_plans_v2
    shipment_plans.authorize(user)
    return shipment_plans_v2.listing(db,user)

@router.get('/team/people')
def team_people(user=Depends(require('team.read')),db=Depends(db_session)):
    """Team members with roles, sign-in, open work, and what each role may change."""
    from ..services import people_v2
    return people_v2.listing(db,user)

@router.get('/team/knowledge')
def team_knowledge(user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Knowledge base documents with current text, review date and history."""
    from ..services import knowledge_v2
    return knowledge_v2.listing(db,user)

from ..services.processes_v2 import ProcessInput,ProcessEdit,RunInput,RunCancel

@router.get('/team/processes')
def team_processes(user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Team processes: steps with responsible roles and how each launch goes."""
    from ..services import processes_v2
    return processes_v2.listing(db,user)

@router.post('/team/processes',status_code=201)
def team_process_create(body:ProcessInput,user=Depends(require('team.write')),db=Depends(db_session)):
    from ..services import processes_v2
    row=processes_v2.create(db,user,body);db.commit()
    return {'id':row.id,'version':row.version}

@router.put('/team/processes/{process_id}')
def team_process_edit(process_id:str,body:ProcessEdit,user=Depends(require('team.write')),db=Depends(db_session)):
    from ..services import processes_v2
    row=processes_v2.edit(db,user,process_id,body);db.commit()
    return {'id':row.id,'version':row.version}

@router.post('/team/processes/{process_id}/runs',status_code=201)
def team_process_launch(process_id:str,body:RunInput,user=Depends(require('tasks.write')),db=Depends(db_session)):
    """Launch: one task per step, deadlines one after another."""
    from ..services import processes_v2
    run=processes_v2.launch(db,user,process_id,body);db.commit()
    return {'id':run.id,'tasks':[s['task_id'] for s in run.steps]}

@router.post('/team/process-runs/{run_id}/cancel')
def team_process_cancel(run_id:str,body:RunCancel,user=Depends(require('tasks.write')),db=Depends(db_session)):
    """Stop a launch: its open tasks are cancelled."""
    from ..services import processes_v2
    run=processes_v2.cancel(db,user,run_id,body);db.commit()
    return {'id':run.id,'version':run.version}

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

@router.get('/me/day')
def day(user=Depends(require('tasks.read')),db=Depends(db_session)):
    return read.day(db,user)

@router.get('/me/metrics')
def today_metrics(until:date|None=None,user=Depends(require('tasks.read')),db=Depends(db_session)):
    from datetime import timedelta
    from ..services.marketplace_reports import today
    from ..services import today_metrics as metrics
    end=until or today()-timedelta(days=1)
    if end>=today() or end<date.min+timedelta(days=89):raise HTTPException(422,'Выберите завершённый день с доступным предыдущим периодом')
    from ..services.report_cache import cached
    # Two finance passes take ~2 s; the home page asks every 5 minutes.
    return cached(db,user,'me-metrics',lambda:metrics.report(db,user,end),str(end))

@router.get('/integrations/status')
def integrations(user=Depends(require('integrations.read')),db=Depends(db_session)):
    return {'items':read.source_status(db,user['tenant_id'])}

@router.get('/tasks')
def task_queue(closed:bool=False,scope:Literal['mine','team']='team',limit:int=Query(300,ge=1,le=10000),q:str=Query('',max_length=120),role:str=Query('',max_length=40),source:str=Query('',max_length=60),status:str=Query('',max_length=20),view:str=Query('',max_length=20),sort:Literal['due','priority','newest']='due',user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Open tasks by due date, or those closed in the last 30 days."""
    from ..services import tasks_v2
    return tasks_v2.queue(db,user,closed=closed,scope=scope,limit=limit,q=q,role=role,source=source,status=status,view=view,sort=sort)

class StepInput(BaseModel):
    key:str|None=Field(None,max_length=40)
    label:str=Field(min_length=1,max_length=200)
    done:bool=False

class ChecklistInput(BaseModel):
    version:int=Field(ge=1)
    items:list[StepInput]=Field(max_length=30)

@router.put('/tasks/{task_id}/checklist')
def task_checklist(task_id:str,body:ChecklistInput,user=Depends(require('tasks.write')),db=Depends(db_session)):
    """The task's steps, as the person ticks, adds and removes them."""
    from ..services import tasks_v2
    row=db.scalar(query_visible_tasks(user).where(Task.id==task_id).with_for_update())
    if not row:raise HTTPException(404,'Задача не найдена')
    tasks_v2.set_checklist(db,user,row,body.items,body.version)
    db.commit()
    return {**task_dict(row,db,user),**tasks_v2.detail(db,user,row)}

class ScheduleInput(BaseModel):
    title:str=Field(min_length=3,max_length=200)
    role:str=Field(max_length=40)
    priority:Literal['normal','high']='normal'
    every:Literal['day','week','month','workday','interval']
    weekday:int|None=Field(None,ge=0,le=6)
    monthday:int|None=Field(None,ge=-1,le=31)
    weekdays:list[Annotated[int,Field(ge=0,le=6)]]=Field(default_factory=list,max_length=7)
    interval_days:int=Field(1,ge=1,le=365)
    anchor_on:date|None=None
    assignee_id:str|None=Field(None,max_length=100)
    move_to_workday:bool=False
    due_days:int=Field(0,ge=0,le=30)
    sku_id:str|None=None
    active:bool=True
    steps:list[Annotated[str,Field(max_length=200)]]=Field(default_factory=list,max_length=30)

class ScheduleEdit(ScheduleInput):
    version:int=Field(ge=1)

@router.get('/tasks/schedules')
def task_schedules(sku_id:str|None=Query(None,max_length=64),user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Recurring tasks: what repeats, when next, the task now open; or those about one product."""
    from ..services import recurring_v2
    return recurring_v2.listing(db,user,sku_id)

@router.post('/tasks/schedules',status_code=201)
def task_schedule_create(body:ScheduleInput,user=Depends(require('tasks.write')),db=Depends(db_session)):
    from ..services import recurring_v2
    if len(body.title.strip())<3:raise HTTPException(422,'Введите название задачи')
    row=recurring_v2.create(db,user,body);db.commit()
    return {'id':row.id,'next_on':row.next_on.isoformat(),'described':recurring_v2.described(row)}

@router.put('/tasks/schedules/{schedule_id}')
def task_schedule_edit(schedule_id:str,body:ScheduleEdit,user=Depends(require('tasks.write')),db=Depends(db_session)):
    from ..services import recurring_v2
    if len(body.title.strip())<3:raise HTTPException(422,'Введите название задачи')
    row=recurring_v2.edit(db,user,schedule_id,body);db.commit()
    return {'id':row.id,'version':row.version,'next_on':row.next_on.isoformat() if row.active else None,'described':recurring_v2.described(row)}

@router.get('/tasks/export')
def task_export(scope:Literal['mine','team']='team',closed:bool=False,view:str=Query('',max_length=20),role:str=Query('',max_length=40),source:str=Query('',max_length=60),
                status:str=Query('',max_length=20),q:str=Query('',max_length=120),user=Depends(require('tasks.read')),db=Depends(db_session)):
    """The task queue as filtered on screen, for Excel."""
    import csv,io
    from datetime import datetime
    from fastapi import Response
    from ..services import tasks_v2
    data=tasks_v2.queue(db,user,closed=closed,scope=scope,limit=10000)
    words=q.lower().split()
    items=[t for t in data['items'] if (closed or view in ('','open') or t['bucket']==view) and (not role or t['role']==role) and (not source or t['source']==source)
           and (not status or t['status']==status) and all(w in (t['title']+' '+(t['product']['name'] if t['product'] else '')+' '+(t['assignee_name'] or '')).lower() for w in words)]
    safe=lambda value:"'"+str(value) if str(value).lstrip().startswith(('=','+','-','@')) else str(value)  # Labels must not become formulas.
    when=lambda iso:datetime.fromisoformat(iso).astimezone(tasks_v2.ZONE).strftime('%d.%m.%Y %H:%M') if iso else ''
    output=io.StringIO();writer=csv.writer(output,delimiter=';')
    writer.writerow(['Задача','Статус','Роль','Исполнитель','Откуда','Товар','Артикул','Срок','Просрочена, дн.','Создана',*(['Закрыта','Как закрыта'] if closed else []),'Ссылка'])
    for t in items:
        writer.writerow([safe(t['title']),t['status_name'],t['role_name'],safe(t['assignee_name'] or ''),safe(t['source_name']),safe(t['product']['name'] if t['product'] else ''),
            safe(t['product']['code'] if t['product'] else ''),when(t['due_at']),t['overdue_days'] or '',when(t['created_at']),
            *([when(t.get('closed_at')),t.get('closed_how') or ''] if closed else []),'/tasks/'+t['id']])
    log(db,user,'tasks.exported',{'count':len(items),'closed':closed,'view':view,'role':role,'source':source})
    db.commit()
    name='tasks-closed' if closed else 'tasks'
    return Response(('\ufeff'+output.getvalue()).encode('utf-8'),media_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="{name}.csv"'})

@router.get('/tasks/time')
def tasks_time(days:int=Query(30,ge=7,le=92),user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Where the team's hours went: by person, by kind of work, longest tasks."""
    from ..services import task_time_v2
    return task_time_v2.report(db,user,days)

@router.get('/tasks/{task_id}/time')
def task_time(task_id:str,user=Depends(require('tasks.read')),db=Depends(db_session)):
    """Time recorded on one task."""
    from ..services import task_time_v2
    row=db.scalar(query_visible_tasks(user).where(Task.id==task_id))
    if not row:raise HTTPException(404,'Задача не найдена')
    return task_time_v2.for_task(db,user,row)

@router.get('/tasks/{task_id}')
def task(task_id:str,user=Depends(require('tasks.read')),db=Depends(db_session)):
    from ..services import tasks_v2
    row=db.scalar(query_visible_tasks(user).where(Task.id==task_id))
    if not row:raise HTTPException(404,'Задача не найдена')
    return {**task_dict(row,db,user),**tasks_v2.detail(db,user,row)}

class DueInput(BaseModel):
    due_on:date
    version:int=Field(ge=1)

@router.put('/tasks/{task_id}/due')
def task_due(task_id:str,body:DueInput,user=Depends(require('tasks.write')),db=Depends(db_session)):
    """Move a task's due date."""
    from ..services import tasks_v2
    row=db.scalar(query_visible_tasks(user).where(Task.id==task_id).with_for_update())
    if not row:raise HTTPException(404,'Задача не найдена')
    tasks_v2.reschedule(db,user,row,body.due_on,body.version)
    db.commit()
    return {**task_dict(row,db,user),**tasks_v2.detail(db,user,row)}

@router.get('/search')
def search(q:str=Query(min_length=1,max_length=120),user=Depends(require('catalog.read')),db=Depends(db_session)):
    start,end=read.period();items=[]
    for p in read.products(db,user,start,end,q=q,status='',limit=10)['items']:
        items.append({'kind':'Товары','id':p['id'],'title':p['name'],'subtitle':p['code'],'href':'/products/'+p['id']})
    pattern='%'+q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
    if 'tasks.read' in permissions(user):
        for t in db.scalars(query_visible_tasks(user).where(Task.title.ilike(pattern,escape='\\')).order_by(Task.created_at.desc()).limit(10)):
            items.append({'kind':'Задачи','id':t.id,'title':t.title,'href':'/tasks/'+t.id})
    if 'suppliers.read' in permissions(user):
        for s in db.scalars(select(Supplier).where(Supplier.tenant_id==user['tenant_id'],Supplier.name.ilike(pattern,escape='\\')).limit(5)):
            items.append({'kind':'Поставщики','id':s.id,'title':s.name,'href':'/supply/suppliers/'+s.id})
    if 'procurement.read' in permissions(user):
        for o in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id==user['tenant_id'],or_order(pattern)).limit(5)):
            items.append({'kind':'Заказы','id':o.id,'title':'Заказ '+o.id[:8],'href':'/supply/orders/'+o.id})
    return {'items':items}


def or_order(pattern):
    from sqlalchemy import or_
    return or_(PurchaseOrder.id.ilike(pattern,escape='\\'),PurchaseOrder.note.ilike(pattern,escape='\\'))

@router.get('/automation/rules')
def rules(user=Depends(require('automation.write')),db=Depends(db_session)):
    from ..services.workspace_signals import CATALOG
    from ..workspace_v2_models import WorkspaceSignalRule
    saved={r.code:r for r in db.scalars(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id==user['tenant_id']))}
    return {'items':[{'code':code,**definition,'mode':saved[code].mode if code in saved else 'disabled','version':saved[code].version if code in saved else 0,'config':{**definition['config'],**saved[code].config} if code in saved else definition['config'],'last_result':saved[code].last_result if code in saved else None} for code,definition in CATALOG.items()]}

class RuleConfig(BaseModel):
    assignee_id:str|None=Field(None,max_length=100)
    code:Literal['S1','S2','S3','S5','S6','S7','S8','S9','S13','S15','S16','S17','S18']
    version:int=Field(ge=0)
    mode:Literal['active','observe','disabled']
    config:dict[str,int]=Field(default_factory=dict)

@router.patch('/automation/rules')
def configure(body:RuleConfig,user=Depends(require('automation.write')),db=Depends(db_session)):
    from ..workspace_v2_models import WorkspaceSignalRule
    from ..services.workspace_signals import CATALOG
    from ..services.catalog_code_reservation import writer_lease
    writer_lease(db)
    definition=CATALOG[body.code]
    if body.assignee_id:
        from ..services.task_access import assignee
        assignee(db,body.assignee_id,definition['role'],user['tenant_id'])
    from ..services.workspace_signals import validated_config
    config=validated_config(body.code,body.config)
    rule=db.scalar(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id==user['tenant_id'],WorkspaceSignalRule.code==body.code).with_for_update())
    if (rule.version if rule else 0)!=body.version:raise HTTPException(409,'Правило изменено. Обновите настройки')
    if rule:claim(db,rule,body.version)
    else:rule=WorkspaceSignalRule(tenant_id=user['tenant_id'],code=body.code);db.add(rule)
    rule.mode=body.mode;rule.config=config;rule.last_run_at=None;rule.observations={}
    if 'assignee_id' in body.model_fields_set:rule.assignee_id=body.assignee_id
    log(db,user,'workspace.rule_configured',{'code':body.code,'mode':body.mode,'config':config,'assignee_id':rule.assignee_id,'version':rule.version})
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Правило уже создал другой пользователь')
    return {'version':rule.version}

@router.post('/automation/run')
def evaluate(user=Depends(require('automation.write')),db=Depends(db_session)):
    from ..workspace_v2_models import WorkspaceSignalRule
    from ..services.workspace_signals import run
    from ..services.catalog_code_reservation import writer_lease
    writer_lease(db)
    result=[{'code':r.code,**run(db,r)} for r in db.scalars(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id==user['tenant_id'],WorkspaceSignalRule.mode!='disabled').with_for_update())]
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Проверка уже выполняется')
    return {'items':result}

def supply_period(db, user):
    from ..services import calc_settings
    _, end = read.period()
    days = calc_settings.get(db, user['tenant_id'], 'supply.velocity_days')
    return end - timedelta(days=days-1), end


def supply_basis(db,user):
    """Primary supplier terms and the cover target, shared by the order list, the product card and rule S1."""
    from ..supplier_sku_models import SupplierSKUCondition
    from ..workspace_v2_models import WorkspaceSignalRule
    from ..supplier_sku_models import SKUProcurementParameter
    conditions={c.sku_id:c for c in db.scalars(select(SupplierSKUCondition).where(SupplierSKUCondition.tenant_id==user['tenant_id'],SupplierSKUCondition.assignment=='primary',SupplierSKUCondition.state=='active'))}
    suppliers={s.id:s for s in db.scalars(select(Supplier).where(Supplier.tenant_id==user['tenant_id'],Supplier.status!='blocked'))}
    # The same cover target as automation rule S1, so the task and this list agree.
    rule=db.scalar(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id==user['tenant_id'],WorkspaceSignalRule.code=='S1'))
    parameters={c.sku_id:c for c in db.scalars(select(SKUProcurementParameter).where(SKUProcurementParameter.tenant_id==user['tenant_id'],SKUProcurementParameter.effective_on<=read.period()[1]))}
    from ..services.replenishment import context
    from ..services.procurement_conditions import Context
    return conditions,suppliers,(rule.config if rule else {}).get('days',21),(rule.config if rule else {}).get('lead_days',0),parameters,context(db,user),Context(db,user['tenant_id'],read.period()[1])

def supply_cover(channels, velocity_days):
    """Days of stock in each comparable account in «Что заказать»."""
    return {key: Decimal(row['stock']) * velocity_days / Decimal(row['units'])
            for key, row in channels.items()
            if row['sales_complete'] and row['stock'] is not None and row.get('units')
            and row.get('stock_fresh', True)}


def supply_line(p,basis):
    """How much of one product to order now; 'enough' when stock covers the target on every channel."""
    from decimal import ROUND_CEILING
    conditions,suppliers,target,rule_lead=basis[:4]
    parameters=basis[4].get(p['id']) if len(basis)>4 else None
    evidence = basis[5].get(p['id'], {}) if len(basis)>5 else {}
    velocity_days = evidence.get('velocity_days', 30)
    default_safety = evidence.get('default_safety')
    if default_safety is not None:
        target = default_safety
    condition=conditions.get(p['id'])
    view=basis[6] if len(basis)>6 else None
    supplier_id=view.primary(p['id']) if view else condition.supplier_id if condition else parameters.supplier_id if parameters else None
    supplier=suppliers.get(supplier_id)
    resolved=view.resolve(p['id'],supplier_id) if view and supplier else None
    current=bool(supplier and (resolved is not None or condition and condition.sku_version==p['version'] and condition.supplier_version==supplier.version))
    if parameters and (not current or parameters.supplier_id!=supplier_id):parameters=None
    actual_lead=resolved['lead_days'] if resolved else condition.lead_days if current and condition else None
    if actual_lead is None:
        actual_lead = evidence.get('default_lead')
    actual_moq=resolved['moq'] if resolved else condition.moq if current and condition else None
    pack=resolved['pack_size'] if resolved else condition.pack_units if current and condition else None
    missing_parameters=[]
    if not current:missing_parameters.append('supplier')
    for key,value in [('lead_days',actual_lead),('moq',actual_moq),('pack_units',pack)]:
        if value is None:missing_parameters.append(key)
    if resolved and resolved['state'] in {'conflict','blocked','review'}:missing_parameters.append('conditions_review')
    if parameters:
        for key in ('shelf_life_days','safety_days'):
            if getattr(parameters,key) is None and (key != 'safety_days' or default_safety is None):missing_parameters.append(key)
        if parameters.safety_days is not None:target=parameters.safety_days
    # The S1 lead can inform stock planning without completing supplier terms.
    lead = actual_lead if actual_lead is not None else rule_lead or None
    moq=actual_moq
    threshold=target+(lead or 0)
    # Stock cannot move between marketplaces: each channel with complete
    # sales and a known stock is calculated on its own; others are named.
    planning_channels=p.get('account_channels') or p['channels']
    usable={k:c for k,c in planning_channels.items() if c['sales_complete'] and c['stock'] is not None and c.get('units') is not None and c.get('stock_fresh',True)}
    def source_label(key):
        channel=planning_channels[key];provider=channel.get('provider',key)
        multiple=sum(c.get('provider',k)==provider for k,c in planning_channels.items())>1
        return provider.upper()+(' / '+channel.get('account',key[:8]) if multiple else '')
    missing=sorted(source_label(k) for k in planning_channels if k not in usable)
    units=sum(c['units'] for c in usable.values());stock=sum(c['stock'] for c in usable.values()) if usable else None
    covers=supply_cover(usable,velocity_days).values()
    days=min(covers).quantize(Decimal('.1')) if covers else None
    enough=bool(usable) and bool(units) and not missing and all(Decimal(c['stock'])*velocity_days>=Decimal(c['units'])*threshold for c in usable.values())
    reason=None
    # Loaded sales show none and the stock reports list no rows: the marketplaces
    # list only products with stock, so this is a product that stopped, not a gap.
    idle=bool(planning_channels) and p.get('unit_factor_confirmed',False) and all(c['sales_complete'] and c.get('units') is not None and c['stock'] is not None and not c['units'] and not c['stock'] for c in planning_channels.values())
    if idle:reason=f'Не продавался {days_word(velocity_days)}, на складах площадок нет — закажите, если товар ещё нужен, или уберите в архив'
    elif not p['unit_factor_confirmed']:reason='Подтвердите единицы продажи и упаковки'
    elif not usable:reason='Обновите источник продаж и остатков: данные отсутствуют, неполны или устарели'
    elif not p['unit_factor_confirmed']:reason='Подтвердите единицы продажи и упаковки'
    elif not units:reason=f'Нет продаж за период ({velocity_days} дн.)'
    needed=None
    if not reason and not enough and not missing_parameters:
        raw=sum((max(Decimal(0),Decimal(c['units'])*threshold/velocity_days-Decimal(c['stock'])) for c in usable.values()),Decimal(0))
        needed=int((max(raw,Decimal(moq))/pack).to_integral_value(rounding=ROUND_CEILING))*pack if raw>0 else 0
    if len(basis)<6 and parameters and needed and parameters.shelf_life_days is not None and units and Decimal(stock or 0)+needed>Decimal(units)*parameters.shelf_life_days/velocity_days:
        reason='MOQ и запас превышают прогноз продаж до окончания срока годности';needed=None
    estimate=0 if enough else needed
    line={**{k:p[k] for k in ('id','code','name','version')},'stock':stock,'days_stock':str(days) if days is not None else None,
        'quantity':estimate if not missing_parameters else None,'estimate_quantity':estimate,
        'parameter_version':parameters.version if parameters else None,
        'parameters_complete':not missing_parameters,'missing_parameters':missing_parameters,
        'conditions':resolved,'conditions_fingerprint':resolved['fingerprint'] if resolved else None,
        'reason':reason or (resolved['reason'] if resolved and resolved['reason'] else 'Сверьте актуального поставщика и параметры закупки' if missing_parameters else None),
        'note':'Без учёта '+', '.join(missing)+': нет данных' if missing and usable else None,'supplier_id':supplier.id if current else None,'supplier_name':supplier.name if current else None,'supplier_version':supplier.version if current else None,'lead_days':lead,'moq':actual_moq,'pack_size':pack if current else None,
        'enough':enough and not missing_parameters,'idle':idle,'units_30':units if usable else None,'target_days':target,'primary_outdated':bool(condition and (not supplier or not current or view and view.binding_state(condition)!='current'))}
    if len(basis)>5 and p['id'] in basis[5]:
        from ..services.replenishment import project
        return project(line,p,evidence,parameters,money_visible='quotes' in evidence and evidence.get('money_visible',False))
    return line

def supply_inputs(db, user):
    start, end = supply_period(db, user)
    catalog = read.products(db, user, start, end, limit=1000)
    basis=supply_basis(db,user)
    from ..services.replenishment import explode_bundles
    return (start, end), basis, catalog['total'], explode_bundles(db, user, catalog['items'], basis[5])


@router.get('/supply/recommendations')
def recommendations(user=Depends(require('procurement.read')),db=Depends(db_session)):
    (_, end), basis, total, products = supply_inputs(db, user)
    items = [supply_line(product, basis) for product in products]
    return {'items':items,'total':total,'has_more':total>len(items),'as_of':str(end),
        'suppliers':[{'id':s.id,'name':s.name,'version':s.version,'moq':s.moq,'pack_size':s.pack_size,'lead_days':s.lead_days} for s in basis[1].values()]}


@router.get('/supply/order-conditions')
def order_conditions(sku_id:str,supplier_id:str,user=Depends(require('procurement.read')),db=Depends(db_session)):
    from ..services.procurement_conditions import Context
    return Context(db,user['tenant_id'],read.period()[1]).resolve(sku_id,supplier_id)


class OrderLine(BaseModel):
    sku_id:str
    sku_version:int=Field(ge=1)
    supplier_id:str
    supplier_version:int=Field(ge=1)
    parameter_version:int|None=Field(default=None,ge=1)
    quantity:int=Field(ge=1,le=10000000)
    unit_cost:Decimal=Field(gt=0,max_digits=18,decimal_places=2)
    expected_on:date
    recommendation_hash:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')
    conditions_fingerprint:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')

class OrderBatch(BaseModel):
    idempotency_key:UUID
    items:list[OrderLine]=Field(min_length=1,max_length=50)

@router.post('/supply/orders/preview')
def order_preview(body:OrderBatch,user=Depends(require('procurement.order.write')),db=Depends(db_session)):
    return validate_orders(body,user,db)


def validate_orders(body,user,db):
    from decimal import Decimal
    from ..supplier_sku_models import SKUProcurementParameter
    if len({(line.supplier_id,line.sku_id) for line in body.items})!=len(body.items):raise HTTPException(422,'Повтор товара у одного поставщика')
    lines=[];total=Decimal(0)
    guarded=any(line.recommendation_hash for line in body.items)
    if guarded:
        # Lock in a stable order before reading the pipeline. Another batch for
        # this SKU must observe the newly created draft after waiting here.
        list(db.scalars(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id.in_([line.sku_id for line in body.items])).order_by(SKU.id).with_for_update()))
        list(db.scalars(select(Supplier).where(Supplier.tenant_id==user['tenant_id'],Supplier.id.in_([line.supplier_id for line in body.items])).order_by(Supplier.id).with_for_update()))
        _, basis, _, products = supply_inputs(db, user)
        current={p['id']:supply_line(p,basis) for p in products}
    for line in body.items:
        sku=db.scalar(select(SKU).where(SKU.id==line.sku_id,SKU.tenant_id==user['tenant_id'],SKU.status=='active').with_for_update())
        supplier=db.scalar(select(Supplier).where(Supplier.id==line.supplier_id,Supplier.tenant_id==user['tenant_id'],Supplier.status!='blocked').with_for_update())
        if not sku or not supplier:raise HTTPException(404,'Товар или поставщик недоступен')
        if sku.version!=line.sku_version or supplier.version!=line.supplier_version:raise HTTPException(409,'Товар или условия поставщика изменились. Обновите заказ')
        from ..services.replenishment import is_kit
        if is_kit(db,user['tenant_id'],sku.id):
            raise HTTPException(422,'Наборы не закупаются: закажите составляющие')
        if line.recommendation_hash:
            recommendation=current.get(sku.id)
            if not recommendation or recommendation.get('recommendation_hash')!=line.recommendation_hash:
                raise HTTPException(409,'Запас, поставки или условия изменились. Обновите рекомендацию')
            if recommendation['quantity'] is None or recommendation['quantity']<=0:
                raise HTTPException(409,recommendation['reason'] or 'Новый заказ больше не требуется')
        from ..services import procurement_conditions as purchasing
        condition_basis=purchasing.locked(db,user['tenant_id'],sku.id,supplier.id,read.period()[1])
        purchasing.check_expected(condition_basis,line.conditions_fingerprint)
        parameter=db.scalar(select(SKUProcurementParameter).where(SKUProcurementParameter.tenant_id==user['tenant_id'],SKUProcurementParameter.sku_id==sku.id,SKUProcurementParameter.supplier_id==supplier.id,SKUProcurementParameter.effective_on<=read.period()[1]))
        if parameter and line.parameter_version!=parameter.version:raise HTTPException(409,'Параметры закупки изменились; обновите рекомендацию')
        purchasing.validate_quantity(condition_basis,line.quantity,require_complete=True)
        if line.recommendation_hash and parameter and parameter.shelf_life_days is not None:
            pipeline=current[sku.id]['pipeline'];daily=sum((Decimal(c['daily']) for c in pipeline['channels']),Decimal(0))
            if daily and Decimal(pipeline['available_for_horizon'])+pipeline['incoming']+line.quantity>daily*parameter.shelf_life_days:
                raise HTTPException(422,'Количество превышает спрос до окончания срока годности')
        if line.expected_on<read.period()[1]:raise HTTPException(422,'Дата поставки не может быть в прошлом')
        amount=line.unit_cost*line.quantity;total+=amount
        lines.append({'sku_id':sku.id,'sku':sku.name,'supplier':supplier.name,'quantity':line.quantity,'unit_cost':str(line.unit_cost),'amount':str(amount),'expected_on':str(line.expected_on),'before':None,'after':'draft','conditions_basis':condition_basis,
            **({'recommendation_hash':line.recommendation_hash,'pipeline':current[sku.id]['pipeline'],'funding_basis':current[sku.id].get('funding')} if line.recommendation_hash else {})})
    return {'items':lines,'total':str(total),'author':user['id'],'idempotency_key':str(body.idempotency_key),'requires_approval':True,'external_writes':0}

@router.post('/supply/orders',status_code=201)
def create_orders(body:OrderBatch,user=Depends(require('procurement.order.write')),db=Depends(db_session)):
    from ..workspace_v2_models import WorkspaceOrderBatch
    from ..services.core_field_provenance import digest
    from ..services.catalog_code_reservation import writer_lease
    from ..services.operations import exception_task,emit
    writer_lease(db)
    key=str(body.idempotency_key);fingerprint=digest({'author':user['id'],'body':body.model_dump(mode='json')})
    previous=db.scalar(select(WorkspaceOrderBatch).where(WorkspaceOrderBatch.tenant_id==user['tenant_id'],WorkspaceOrderBatch.idempotency_key==key))
    if previous:
        if previous.request_hash!=fingerprint:raise HTTPException(409,'Ключ уже использован для другого заказа')
        return {**previous.result,'unchanged':True}
    preview=validate_orders(body,user,db);orders=[]
    from ..services.committee_launch import plan_for_sku
    for line in sorted(body.items, key=lambda item: item.sku_id):
        plan_for_sku(db, user, line.sku_id, 'before_purchase', order=line)
    for index,line in enumerate(body.items):
        row=PurchaseOrder(conditions_basis=preview['items'][index]['conditions_basis'],tenant_id=user['tenant_id'],supplier_id=line.supplier_id,sku_id=line.sku_id,quantity=line.quantity,unit_cost=line.unit_cost,expected_on=line.expected_on,note='Пополнение по рекомендациям')
        db.add(row);db.flush()
        exception_task(db,user['tenant_id'],'purchase_order_approve',row.id,'Согласовать заказ поставщику на '+str(line.unit_cost*line.quantity)+' ₽','head')
        emit(db,user['tenant_id'],'purchase_order.created',{'order_id':row.id})
        log(db,user,'purchase.created',{'id':row.id,'batch_key':key,**line.model_dump(mode='json')})
        orders.append({'id':row.id,'supplier_id':row.supplier_id,'sku_id':row.sku_id,'status':row.status})
    result={'orders':orders,'preview':preview,'external_writes':0}
    db.add(WorkspaceOrderBatch(tenant_id=user['tenant_id'],idempotency_key=key,request_hash=fingerprint,author=user['id'],result=result))
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Заказ уже обрабатывается. Повторите с тем же ключом')
    return {**result,'unchanged':False}

class ProductEdit(BaseModel):
    version:int=Field(ge=1)
    name:str=Field(min_length=3,max_length=200)
    category:str=Field(min_length=2,max_length=100)
    brand:str=Field(default='',max_length=120)
    is_bundle:bool=False
    ean:str|None=Field(default=None,max_length=32)

@router.patch('/products/{sku_id}/data')
def edit_product(sku_id:str,body:ProductEdit,user=Depends(require('catalog.write')),db=Depends(db_session)):
    return update_product_data(sku_id, body, user, db)


def update_product_data(sku_id, body, user, db, *, commit=True, audit_context=None, matrix_edit=False):
    from .catalog import invalidate_approvals
    sku=db.scalar(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id).with_for_update())
    if not sku:raise HTTPException(404,'Товар не найден')
    if sku.version!=body.version:raise HTTPException(409,'Карточка изменилась. Обновите данные')
    from ..workspace_v2_models import WorkspaceProductDetail
    detail=db.scalar(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id==user['tenant_id'],WorkspaceProductDetail.sku_id==sku_id))
    values={'name': body.name} if matrix_edit else body.model_dump(exclude={'version','is_bundle','ean'})
    if 'ean' in body.model_fields_set:
        from .catalog import ProductFields
        try:values['ean']=ProductFields.validate_ean((body.ean or '').strip()) or None
        except ValueError as error:raise HTTPException(422,str(error)) from None
        other=values['ean'] and db.scalar(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.ean==values['ean'],SKU.id!=sku_id))
        if other:raise HTTPException(409,f'Этот штрихкод уже у товара {other.code} · {other.name}')
    for key in values.keys() & {'name', 'category', 'brand'}:
        values[key]=values[key].strip()
        if len(values[key])<{'name':3,'category':2,'brand':0}[key]:raise HTTPException(422,'Заполните обязательные поля')
    changes={k:{'before':getattr(sku,k),'after':v} for k,v in values.items() if getattr(sku,k)!=v}
    if not matrix_edit and body.is_bundle!=(detail.is_bundle if detail else False):
        from ..warehouse_stock_models import FulfillmentDecision
        if db.scalar(select(FulfillmentDecision.id).where(FulfillmentDecision.tenant_id==user['tenant_id'],
                FulfillmentDecision.kind=='kit',FulfillmentDecision.proposal['sku_id'].as_string()==sku_id)):
            raise HTTPException(409,'Измените состав на экране «Сопоставление фулфилмента»')
        changes['is_bundle']={'before':detail.is_bundle if detail else False,'after':body.is_bundle}
    if changes:
        claim(db,sku,body.version)
        if not matrix_edit:
            if detail:detail.is_bundle=body.is_bundle
            else:db.add(WorkspaceProductDetail(tenant_id=user['tenant_id'],sku_id=sku_id,is_bundle=body.is_bundle))
        for key,value in values.items():setattr(sku,key,value)
        invalidate_approvals(db,sku,user)
        log(db,user,'catalog.updated',{'id':sku.id,'changes':changes,**(audit_context or {})})
    if commit:
        db.commit()
    return {'id':sku.id,'version':sku.version}

class BundleEdit(BaseModel):
    version:int=Field(ge=1)
    components:list[dict]=Field(max_length=100)

@router.put('/products/{sku_id}/bundle')
def edit_bundle(sku_id:str,body:BundleEdit,user=Depends(require('catalog.write')),db=Depends(db_session)):
    return update_product_bundle(sku_id, body, user, db)


def update_product_bundle(sku_id, body, user, db, *, commit=True, audit_context=None):
    from .master_data import BundleInput, save_bundle
    from pydantic import ValidationError
    sku=db.scalar(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id).with_for_update())
    if not sku:raise HTTPException(404,'Товар не найден')
    if sku.version!=body.version:raise HTTPException(409,'Состав изменился. Обновите карточку')
    try:validated=BundleInput(components=body.components)
    except ValidationError:raise HTTPException(422,'Проверьте товары и количества в составе')
    from ..workspace_v2_models import WorkspaceProductDetail
    claim(db,sku,body.version)
    detail=db.scalar(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id==user['tenant_id'],WorkspaceProductDetail.sku_id==sku_id))
    if detail:detail.is_bundle=bool(body.components)
    else:db.add(WorkspaceProductDetail(tenant_id=user['tenant_id'],sku_id=sku_id,is_bundle=bool(body.components)))
    return save_bundle(sku_id, validated, user, db, commit=commit, audit_context=audit_context)


@router.get('/sales/overview')
def sales_overview(since:date|None=None,until:date|None=None,provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import money_v2
    start,end=read.period(since,until)
    return money_v2.sales(db,user,start,end,provider)

@router.get('/sales/abc')
def sales_abc(days:int=Query(90,ge=7,le=365),user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import abc_v2
    return cached(db,user,'abc',lambda:abc_v2.report(db,user,days),days)

@router.get('/sales/geo')
def sales_geo(days:int=Query(30,ge=7,le=365),sku:str|None=Query(None,max_length=128),user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import geo_v2
    return geo_v2.report(db,user,days,sku)

@router.get('/sales/month')
def sales_month(user=Depends(require('marketplace_reports.read')),db=Depends(db_session)):
    from ..services import month_v2
    return cached(db,user,'month',lambda:month_v2.report(db,user))

@router.get('/sales/funnel')
def sales_funnel(provider:Literal['wb','ozon']='wb',user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import funnel_v2
    return funnel_v2.overview(db,user,provider)

@router.get('/sales/price-effect')
def sales_price_effect(sku:str|None=Query(None,max_length=128),user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import price_effect_v2
    if sku and not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku)):raise HTTPException(404,'Товар не найден')
    return cached(db,user,'price-effect',lambda:price_effect_v2.report(db,user,sku),sku)

@router.get('/sales/trends')
def sales_trends(since:date|None=None,until:date|None=None,provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import calc_settings, trends_v2
    start,end=trends_v2.period(since,until,calc_settings.get(db,user['tenant_id'],'trends.period_days',provider))
    return cached(db,user,'trends',lambda:trends_v2.report(db,user,start,end,provider),str(start),str(end),provider)

@router.get('/sales/channels')
def sales_channels(user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import channels_v2
    return cached(db,user,'channels',lambda:channels_v2.report(db,user))

@router.get('/team/rules')
def team_rules(user=Depends(require('tasks.read')),db=Depends(db_session)):
    from ..services import task_rules_v2
    return task_rules_v2.report(db,user)

@router.get('/supply/wb')
def supply_wb(days:int|None=Query(None,ge=1,le=180),user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import calc_settings, wb_stock_v2
    default=calc_settings.get(db,user['tenant_id'],'stock.wb_ship_days','wb')
    if days is not None and days not in (*wb_stock_v2.DAYS,default):raise HTTPException(422,'Выберите доступный горизонт запаса WB')
    return cached(db,user,'supply-wb',lambda:wb_stock_v2.report(db,user,days),days)

@router.get('/supply/turnover')
def supply_turnover(user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import turnover_v2
    return cached(db,user,'turnover',lambda:turnover_v2.report(db,user))

@router.get('/supply/stuck')
def supply_stuck(user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import stuck_v2
    return cached(db,user,'stuck',lambda:stuck_v2.report(db,user))


@router.get('/supply/stock')
def supply_stock(provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import stock_v2
    return stock_v2.overview(db,user,provider)


@router.get('/supply/ozon-plan')
def supply_ozon_plan(days:int=28,user=Depends(require('catalog.read')),db=Depends(db_session)):
    from ..services import shipments_v2
    if days not in shipments_v2.DAYS:raise HTTPException(422,'Запас: 14, 28 или 42 дня')
    return shipments_v2.plan(db,user,days)


@router.get('/sales/signals')
def sales_signals(user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import signals_v2
    return signals_v2.overview(db,user)


@router.get('/sales/prices/index')
def sales_price_index(user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import prices_v2
    return prices_v2.competition(db,user)


@router.get('/sales/prices')
def sales_prices(sku_id:str|None=Query(None,max_length=100),provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import prices_v2
    result=prices_v2.overview(db,user,provider)
    if sku_id:result['items']=[i for i in result['items'] if i['id']==sku_id]
    return result


@router.get('/me/brief')
def morning_brief(user=Depends(require('tasks.read')),db=Depends(db_session)):
    from ..services import brief_v2
    return brief_v2.brief(db,user)


@router.get('/sales/reviews')
def sales_reviews(provider:Literal['all','wb','ozon','ym']='all',since:date|None=None,until:date|None=None,user=Depends(require('reviews.read')),db=Depends(db_session)):
    from ..services import reviews_v2
    if since or until: since,until=read.period(since,until)
    return reviews_v2.overview(db,user,provider,since,until)


@router.get('/sales/prices/{sku_id}/preview')
def price_preview(sku_id:str,user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import price_preview_v2
    return price_preview_v2.preview(db,user,sku_id)


class PriceChangeTask(BaseModel):
    provider:Literal['wb','ozon']
    price:int=Field(ge=1,le=1000000)
    note:str=Field(default='',max_length=300)


@router.post('/sales/prices/{sku_id}/task')
def price_change_task(sku_id:str,body:PriceChangeTask,user=Depends(require('sales.write')),db=Depends(db_session)):
    """The site never sets prices on a marketplace: it hands the change to a person."""
    from ..services import price_preview_v2
    from ..domains.growth import scrub
    task=price_preview_v2.change_task(db,user,sku_id,body.provider,body.price,scrub(body.note.strip()))
    db.commit()
    return {'task_id':task.id,'title':task.title,'external_writes':0}


@router.get('/sales/promos')
def sales_promos(provider:Literal['all','wb','ozon','ym']='all',user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import promos_v2
    return promos_v2.overview(db,user,provider)


@router.get('/sales/ads')
def sales_ads(provider:Literal['all','wb','ozon','ym']='all',since:date|None=None,until:date|None=None,user=Depends(require('sales.read')),db=Depends(db_session)):
    from ..services import ads_v2
    if since or until: since,until=read.period(since,until)
    return ads_v2.overview(db,user,provider,since,until)


@router.get('/sales/reviews/questions')
def sales_questions(provider:Literal['all','wb','ozon','ym']='all',since:date|None=None,until:date|None=None,user=Depends(require('reviews.read')),db=Depends(db_session)):
    from ..services import questions_v2
    if since or until: since,until=read.period(since,until)
    return questions_v2.overview(db,user,provider,since,until)


@router.get('/sales/reviews/insights')
def sales_review_insights(user=Depends(require('reviews.read')),db=Depends(db_session)):
    from ..services import review_insights_v2
    return review_insights_v2.overview(db,user)


def template_dict(t):
    return {'code':t.code,'title':t.title,'text':t.text,'active':t.active,'version':t.version}


@router.get('/sales/review-templates')
def review_templates(user=Depends(require('reviews.read')),db=Depends(db_session)):
    from ..services.review_replies_v2 import templates
    return {'items':[template_dict(t) for t in templates(db,user['tenant_id'])],'placeholders':['{товар}']}


class ReplyTemplateBody(BaseModel):
    version:int=Field(ge=0)
    title:str=Field(min_length=3,max_length=200)
    text:str=Field(min_length=10,max_length=4000)
    active:bool=True


@router.put('/sales/review-templates/{code}')
def save_review_template(code:str,body:ReplyTemplateBody,user=Depends(require('reviews.write')),db=Depends(db_session)):
    from ..services.review_replies_v2 import DEFAULTS
    from ..workspace_v2_models import WorkspaceReplyTemplate as Template
    from ..domains.growth import scrub
    row=db.scalar(select(Template).where(Template.tenant_id==user['tenant_id'],Template.code==code))
    if row is None:
        # A default template is stored on its first edit.
        if code not in {c for c,_,_ in DEFAULTS}:raise HTTPException(404,'Шаблон не найден')
        if body.version!=0:raise HTTPException(409,'Шаблон изменён. Обновите страницу')
        row=Template(tenant_id=user['tenant_id'],code=code,version=1);db.add(row)
    else:claim(db,row,body.version)
    row.title,row.text,row.active=body.title.strip(),scrub(body.text.strip()),body.active
    log(db,user,'review.template_saved',{'code':code,'version':row.version,'active':row.active})
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Шаблон уже сохранил другой пользователь')
    return template_dict(row)


class ReviewAnswered(BaseModel):
    version:int=Field(ge=1)
    text:str=Field(default='',max_length=4000)


@router.post('/sales/reviews/{review_id}/answered')
def review_answered(review_id:str,body:ReviewAnswered,user=Depends(require('reviews.write')),db=Depends(db_session)):
    """The manager answered in the marketplace cabinet; the site sends nothing."""
    from ..workspace_models import Review
    from ..domains.growth import scrub
    review=db.scalar(select(Review).where(Review.id==review_id,Review.tenant_id==user['tenant_id']))
    if not review:raise HTTPException(404,'Отзыв не найден')
    if review.status not in ('new','draft','escalated'):raise HTTPException(409,'На отзыв уже ответили')
    claim(db,review,body.version)
    if body.text.strip():review.draft=scrub(body.text.strip())
    review.status='answered'
    log(db,user,'review.answered_in_cabinet',{'id':review.id,'safety_flag':review.safety_flag,'external_writes':0})
    db.commit()
    return {'id':review.id,'status':review.status,'version':review.version}


@router.get('/settings/audit')
def settings_audit(people:bool=True,area:str|None=None,days:int=Query(30,ge=1,le=365),q:str|None=Query(None,max_length=120),before:str|None=Query(None,max_length=40),user=Depends(require('audit.read')),db=Depends(db_session)):
    """The action log in words: who changed what and when."""
    from ..services import audit_v2
    return audit_v2.listing(db,user,people,area,days,q,before)

@router.get('/settings/overview')
def settings_overview(user=Depends(require('integrations.read')),db=Depends(db_session)):
    from ..services import settings_v2
    return settings_v2.overview(db,user)


# Sections of the permission table as an owner reads them, in screen order.
ACCESS_AREAS=[('catalog','Товары и карточки'),('content','Контент карточек'),('design','Дизайн и упаковка'),('ideas','Идеи и новинки'),
    ('sales','Продажи, цены, реклама'),('marketing','Маркетинг'),('marketplace_reports','Отчёты маркетплейсов'),('reviews','Отзывы и вопросы'),('crm','Покупатели'),
    ('procurement','Закупки и склад'),('suppliers','Поставщики'),('samples','Образцы'),('compliance','Документы качества'),
    ('finance','Финансы'),('tasks','Задачи'),('team','Команда'),('automation','Автоматизация'),('integrations','Подключения'),('audit','Журнал изменений')]

@router.get('/settings/roles')
def settings_roles(user=Depends(require('team.write')),db=Depends(db_session)):
    """What each role sees and changes, from the permission table itself."""
    from ..security import ROLES,PERMISSIONS
    from ..workspace_models import Employee
    people=list(db.scalars(select(Employee).where(Employee.tenant_id==user['tenant_id'],Employee.active.is_(True))))
    roles=[{'role':code,'name':name,'people':sum(1 for e in people if code in (e.roles or [])),
            'areas':{key:'write' if key+'.write' in PERMISSIONS[code] else 'read' if key+'.read' in PERMISSIONS[code] else None for key,_ in ACCESS_AREAS},
            'approves':'tasks.approve' in PERMISSIONS[code] or 'approvals.decide' in PERMISSIONS[code]} for code,name in ROLES.items()]
    from ..services.access_readiness import overview as access_setup
    return {'areas':[{'key':k,'name':n} for k,n in ACCESS_AREAS],'roles':roles, 'authentication':access_setup()}

@router.get('/sales/clients')
def sales_clients(user=Depends(require('crm.read')),db=Depends(db_session)):
    """Customers and deals by stage with the history and next step."""
    from ..services import crm_v2
    return crm_v2.listing(db,user)

@router.get('/settings/digest')
def settings_digest(user=Depends(require('notifications.read')),db=Depends(db_session)):
    """Morning digest preview: every role for those who configure automation, otherwise one's own roles."""
    from ..security import ROLES,permissions
    from ..services import morning_v2
    roles=list(ROLES) if 'automation.write' in permissions(user) else [r for r in ROLES if r in effective_roles(user)]
    return morning_v2.overview(db,user,roles)

@router.get('/team/workload')
def team_workload(user=Depends(require('tasks.read')),db=Depends(db_session)):
    from ..services import workload_v2
    return workload_v2.overview(db,user)

@router.get('/team/roles')
def team_roles(user=Depends(require('team.read')),db=Depends(db_session)):
    """Open work per role queue and who covers it."""
    from ..security import ROLES
    from ..workspace_models import Employee
    from ..models import now
    from ..services.sla import utc
    tenant=user['tenant_id'];current=now()
    people=[e for e in db.scalars(select(Employee).where(Employee.tenant_id==tenant,Employee.active.is_(True)).order_by(Employee.name))]
    tasks=list(db.scalars(select(Task).where(Task.tenant_id==tenant,Task.status.not_in(('done','cancelled')))))
    rows=[]
    for code,name in ROLES.items():
        mine=[t for t in tasks if t.role==code]
        rows.append({'role':code,'name':name,'open':len(mine),'overdue':sum(1 for t in mine if t.due_at and utc(t.due_at)<current),
                     'automatic':sum(1 for t in mine if t.source!='manual'),'people':[e.name for e in people if code in (e.roles or [])]})
    rows.sort(key=lambda r:(-r['open'],r['name']))
    return {'roles':rows,'people':len(people),'can_manage':'team.write' in permissions(user)}


# Financial routes retain the parent prefix, tags and public operation IDs.
router.include_router(workspace_finance_router)


@router.get('/settings/preparation')
def deployment_preparation(user=Depends(require('automation.write'))):
    from ..services.deployment_preparation import overview
    return overview(user)
