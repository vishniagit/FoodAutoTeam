"""Workspace directory routes for products, suppliers and team."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from fastapi import Depends, Query
from pydantic import BaseModel, Field
from ..security import db_session, require, permissions
from ..services import workspace_v2 as read
from ..services.audit import log
from ..workspace_v2_schemas import ProductPage
from ..services.processes_v2 import ProcessInput,ProcessEdit,RunInput,RunCancel
from .workspace_v2_router import router


def days_word(n):
    """«1 день», «3 дня», «30 дней» — the setting may now change the window."""
    tail = n % 100
    word = 'дней' if 11 <= tail <= 14 else {1: 'день', 2: 'дня', 3: 'дня', 4: 'дня'}.get(n % 10, 'дней')
    return f'{n} {word}'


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
