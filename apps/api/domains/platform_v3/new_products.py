"""Product ideas, research and launch over existing audited domain operations."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from ...security import require, db_session, permissions
from ...services import platform_new_products as view, ai_jobs, sku_launch
from ...services.audit import log
from ...services import sku_unit_calculator as calc
from ...domains import growth, development, samples, rfq, supply
from ...domains.sku_launch import commit
from ...services.operations import owned
from ...workspace_models import Idea
from . import new_products_schemas as s
from .ops_common import private_response, whole_assortment

router = APIRouter(prefix='/new-products', tags=['platform-new-products'], dependencies=[Depends(private_response), Depends(whole_assortment), Depends(require('ideas.read'))])

@router.get('', response_model=s.NewProductPage)
def listing(q: str = Query('', max_length=200), stage: str | None = Query(None, max_length=30),
            limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
            user=Depends(require('ideas.read')), db=Depends(db_session)):
    return view.listing(db, user, q, stage, limit, offset)

@router.get('/options', response_model=s.NewProductRecord)
def options(q: str = Query('', max_length=120), user=Depends(require('ideas.read')), db=Depends(db_session)):
    from sqlalchemy import select
    from ...models import SKU
    from ...workspace_models import Supplier
    from ...domains.catalog import product_dict
    from ...services.search import contains_text
    products = []
    if 'catalog.read' in permissions(user):
        query = select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.status != 'archived')
        if q: query = query.where(contains_text(db, [SKU.name, SKU.code], q))
        products = [product_dict(r, user) for r in db.scalars(query.order_by(SKU.name, SKU.id).limit(100))]
    suppliers = []
    if 'suppliers.read' in permissions(user):
        suppliers = [{k: getattr(r, k) for k in ('id', 'name', 'version')} for r in db.scalars(select(Supplier).where(Supplier.tenant_id == user['tenant_id'], Supplier.status != 'blocked').order_by(Supplier.name, Supplier.id).limit(100))]
    from ...workspace_models import PurchaseOrder
    orders = [{k: getattr(r, k) for k in ('id', 'sku_id', 'supplier_id', 'quantity', 'status')} for r in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == user['tenant_id'], PurchaseOrder.status != 'cancelled').order_by(PurchaseOrder.created_at.desc()).limit(100))] if 'procurement.read' in permissions(user) else []
    return {'data': {'products': products, 'suppliers': suppliers, 'orders': orders}}

@router.post('/quotes', response_model=s.NewProductRecord, status_code=201)
def create_quote(body: supply.QuoteInput, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'suppliers.write')
    return {'data': supply.quote_create(body, user, db)}

@router.get('/workbench', response_model=s.NewProductRecord)
def workbench(resource: Literal['samples', 'rfqs', 'quotes', 'suppliers', 'readiness'], limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100000), user=Depends(require('ideas.read')), db=Depends(db_session)):
    return view.workbench(db, user, resource, limit, offset)

@router.post('/dossiers/{identity}/production-basis', response_model=s.NewProductRecord)
def production_basis(identity: str, body: development.ProductionBasis, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'development.read')
    return {'data': development.record_production_basis(identity, body, user, db)}

@router.post('/dossiers/{identity}/milestones', response_model=s.NewProductRecord)
def milestone(identity: str, body: development.Milestone, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'development.read')
    return {'data': development.milestone(identity, body, user, db)}

@router.get('/research', response_model=s.NewProductResearch)
def research(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=100000), user=Depends(require('ideas.read')), db=Depends(db_session)):
    return view.research(db, user, limit, offset)

@router.get('/research/jobs/{identity}', response_model=s.NewProductResearchJob)
def research_job(identity: str, user=Depends(require('ideas.read')), db=Depends(db_session)):
    job = ai_jobs.visible(db, user, identity)
    if job.task_code != 'idea_research': raise HTTPException(404, 'Исследование не найдено')
    return ai_jobs.present(job)

@router.post('/ideas/{identity}/research', response_model=s.NewProductResearchJob, status_code=202)
def enqueue_research(identity: str, body: s.NewProductResearchRequest, user=Depends(require('ideas.read')), db=Depends(db_session)):
    idea = owned(db, Idea, identity, user['tenant_id'])
    job = ai_jobs.enqueue(db, user, 'idea_research', idea.id + ':' + str(idea.version), 'idea:' + ai_jobs.user_key(user['id']) + ':' + str(body.request_key))
    log(db, user, 'idea.research_requested', {'id': idea.id, 'job_id': job.id})
    commit(db)
    return ai_jobs.present(job)

@router.get('/market-research', response_model=s.MarketOverview)
def market_overview(user=Depends(require('ideas.read')), db=Depends(db_session)):
    from ...services import idea_market_research as market
    view.authorize(user)
    return market.overview(db, user)

@router.get('/market-research/{identity}', response_model=s.MarketRun)
def market_run(identity: str, user=Depends(require('ideas.read')), db=Depends(db_session)):
    from ...services import idea_market_research as market
    view.authorize(user)
    return market.run_detail(db, user, identity)

@router.get('/ideas/{identity}/market-research', response_model=s.MarketIdeaResearch)
def idea_market_research(identity: str, run: str | None = Query(None, max_length=64), user=Depends(require('ideas.read')), db=Depends(db_session)):
    from ...services import idea_market_research as market
    view.authorize(user)
    return market.runs_for(db, user, identity, run)

@router.post('/ideas/{identity}/market-research', response_model=s.MarketRun, status_code=202)
def start_market_research(identity: str, body: s.MarketResearchRequest, user=Depends(require('ideas.read')), db=Depends(db_session)):
    from ...services import idea_market_research as market
    view.authorize(user, 'ideas.write')
    run, job = market.start(db, user, identity, body.request_key)
    commit(db)
    return market.present(db, user, run, job)

@router.post('/ideas', response_model=s.NewProductRecord, status_code=201)
def create_idea(body: growth.IdeaInput, user=Depends(require('ideas.write')), db=Depends(db_session)):
    return {'data': growth.idea_create(body, user, db)}

@router.patch('/ideas/{identity}', response_model=s.NewProductRecord)
def idea_action(identity: str, body: growth.IdeaAction, user=Depends(require('ideas.write')), db=Depends(db_session)):
    return {'data': growth.idea_action(identity, body, user, db)}

@router.post('/dossiers', response_model=s.NewProductRecord, status_code=201)
def create_dossier(body: development.Create, user=Depends(require('ideas.write')), db=Depends(db_session)):
    return {'data': development.create(body, user, db)}

@router.put('/dossiers/{identity}', response_model=s.NewProductRecord)
def edit_dossier(identity: str, body: development.Edit, user=Depends(require('ideas.write')), db=Depends(db_session)):
    return {'data': development.edit(identity, body, user, db)}

@router.post('/dossiers/{identity}/actions', response_model=s.NewProductRecord)
def dossier_action(identity: str, body: development.Action, user=Depends(require('ideas.write')), db=Depends(db_session)):
    return {'data': development.action(identity, body, user, db)}

@router.post('/samples', response_model=s.NewProductRecord, status_code=201)
def create_sample(body: samples.SampleInput, response: Response, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'samples.write')
    return {'data': samples.create_sample(body, response, user, db)}

@router.patch('/samples/{identity}/progress', response_model=s.NewProductRecord)
def sample_progress(identity: str, body: samples.Progress, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'samples.write')
    return {'data': samples.progress(identity, body, user, db)}

@router.post('/samples/{identity}/evaluation', response_model=s.NewProductRecord)
def sample_evaluation(identity: str, body: samples.Evaluation, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'samples.write')
    return {'data': samples.evaluate(identity, body, user, db)}

@router.post('/samples/{identity}/decision', response_model=s.NewProductRecord)
def sample_decision(identity: str, body: samples.Decision, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'samples.write')
    return {'data': samples.decide(identity, body, user, db)}

@router.post('/rfqs', response_model=s.NewProductRecord, status_code=201)
def create_rfq(body: rfq.Draft, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'suppliers.write')
    return {'data': rfq.create(body, user, db)}

@router.post('/rfqs/{identity}/events', response_model=s.NewProductRecord)
def rfq_event(identity: str, body: rfq.Evidence, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'suppliers.write')
    return {'data': rfq.record(identity, body, user, db)}

@router.post('/launches', response_model=s.NewProductRecord, status_code=201)
def create_launch(body: sku_launch.Create, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'catalog.write')
    try:
        result = sku_launch.create(db, user, body); commit(db)
    except Exception:
        db.rollback(); raise
    return {'data': result}

@router.post('/launches/{identity}/actions', response_model=s.NewProductRecord)
def launch_action(identity: str, body: sku_launch.Action, user=Depends(require('ideas.read')), db=Depends(db_session)):
    view.authorize(user, 'catalog.write')
    try:
        result = sku_launch.action(db, user, identity, body); commit(db)
    except Exception:
        db.rollback(); raise
    return {'data': result}


@router.get('/unit-calculator/defaults', response_model=calc.CalculatorDefaults)
def calculator_defaults(category: str = Query('', max_length=100), provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all',
                        idea_id: str | None = Query(None, max_length=64),
                        user=Depends(require('finance.read')), db=Depends(db_session)):
    idea = calc.get_idea(db, user, idea_id) if idea_id else None
    return calc.assumptions(db, user, category.strip(), provider, idea)


@router.post('/unit-calculator', response_model=calc.CalculatorResult)
def calculator_preview(body: calc.CalculatorInput, idea_id: str | None = Query(None, max_length=64),
                       user=Depends(require('finance.read')), db=Depends(db_session)):
    idea = calc.get_idea(db, user, idea_id) if idea_id else None
    return calc.calculate(body, idea=idea, rates=calc.tax_rates(db, user['tenant_id']))


@router.get('/ideas/{identity}/unit-calculations', response_model=list[calc.CalculatorHistoryItem])
def calculator_history(identity: str, offset: int = Query(0, ge=0, le=100000),
                       user=Depends(require('finance.read')), db=Depends(db_session)):
    return calc.history(db, user, calc.get_idea(db, user, identity), offset)


@router.post('/ideas/{identity}/unit-calculations', response_model=calc.CalculatorHistoryItem, status_code=201,
             dependencies=[Depends(require('ideas.write'))])
def calculator_save(identity: str, body: calc.CalculatorSave, user=Depends(require('finance.read')), db=Depends(db_session)):
    return calc.save(db, user, calc.get_idea(db, user, identity), body)


@router.get('/{kind}/{identity}', response_model=s.NewProductDetail)
def detail(kind: s.Kind, identity: str, user=Depends(require('ideas.read')), db=Depends(db_session)):
    return view.detail(db, user, kind, identity)
