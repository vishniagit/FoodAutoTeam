"""Sales reports and queue-only synchronization. No marketplace execution."""
from typing import Literal
from uuid import NAMESPACE_URL, uuid5
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from ...security import actor, db_session, require
from ...services import platform_core as core, platform_sales_reports as service, sales_decisions, competition
from ...services.platform_snapshots import PREPARING_RESPONSE
from .. import marketplace_reports as legacy, sales_decisions as decisions
from . import export_schemas as s
from .sales import options, sales_user

def no_store(response: Response):
    response.headers['Cache-Control'] = 'no-store'


router = APIRouter(prefix='/sales', tags=['platform-sales-reports'], dependencies=[Depends(no_store)])


@router.get('/marketplaces', response_model=s.MarketplaceReport)
def marketplaces(breakdown: Literal['sku', 'category', 'day'] = 'sku', opts=Depends(options),
                 q: str = Query('', max_length=120), sort: s.MarketplaceSort = 'source',
                 compare: Literal['previous_period', 'previous_year', 'none'] = 'none',
                 user=Depends(require('marketplace_reports.read')), db=Depends(db_session)):
    return service.marketplaces(db, user, **opts, breakdown=breakdown, q=q, sort=sort, compare=compare)


@router.post('/marketplaces/sync', response_model=s.SyncJob, status_code=202)
def sync(body: legacy.SyncRequest, user=Depends(require('marketplace_reports.sync')), db=Depends(db_session)):
    return legacy.sync(body, user, db)


@router.get('/marketplaces/jobs/{job_id}', response_model=s.SyncJob)
def job(job_id: str, user=Depends(require('marketplace_reports.read')), db=Depends(db_session)):
    return legacy.job_status(job_id, user, db)


@router.get('/signals', response_model=s.Signals, responses=PREPARING_RESPONSE)
def signals(period: str = Query('7d', max_length=32), provider: s.Provider = 'all',
            user=Depends(sales_user), db=Depends(db_session)):
    return service.signals(db, user, core.period(period, db, user), provider)


@router.get('/signals/{offer_id}', response_model=s.Observation)
def signal_detail(offer_id: str, period: str = Query('7d', max_length=32), user=Depends(sales_user), db=Depends(db_session)):
    window = core.period(period, db, user)
    start, end = service.sales_decision_metrics.window(window.since, window.until)
    items = service.sales_decision_metrics.observations(db, user, start, end, offer_id=offer_id)['items']
    if not items:
        raise HTTPException(404, 'Предложение недоступно')
    return items[0]


@router.get('/focus', response_model=s.SalesFocus, responses=PREPARING_RESPONSE)
def focus(user=Depends(sales_user), db=Depends(db_session)):
    from ...services.platform_sales_focus import overview
    from ...services import platform_snapshots
    return platform_snapshots.read(db, user, 'sales_focus', {}, lambda: overview(db, user))


@router.get('/decisions', response_model=s.SalesDecisions)
def listing(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=100000),
            user=Depends(sales_user), db=Depends(db_session)):
    return {**sales_decisions.listing(db, user, limit, offset), 'offset': offset}


@router.get('/decisions/{identity}', response_model=s.SalesDecision)
def detail(identity: str, user=Depends(sales_user), db=Depends(db_session)):
    return sales_decisions.present(db, user, sales_decisions.root(db, user, identity), with_assessment=True)


@router.post('/decisions', response_model=s.SalesDecision, status_code=201)
def create(body: sales_decisions.CreateInput, user=Depends(require('sales.write')), db=Depends(db_session)):
    return decisions.commit(db, lambda: sales_decisions.create(db, user, body))


@router.post('/decisions/reject', response_model=s.SalesDecision, status_code=201)
def reject(body: sales_decisions.CreateInput, user=Depends(require('sales.write')), db=Depends(db_session)):
    def save():
        created = sales_decisions.create(db, user, body)
        return sales_decisions.transition(db, user, created['id'], sales_decisions.EventInput(
            request_key=uuid5(NAMESPACE_URL, 'sales-reject:'+str(body.request_key)), revision=1,
            action='cancel', note=body.note, source_ref='sales-signal:'+body.source_hash))
    return decisions.commit(db, save)


@router.post('/decisions/{identity}/events', response_model=s.SalesDecision)
def event(identity: str, body: sales_decisions.EventInput, user=Depends(require('sales.write')), db=Depends(db_session)):
    return decisions.commit(db, lambda: sales_decisions.transition(db, user, identity, body))


@router.get('/competition', response_model=s.Competition)
def competitors(provider: s.Provider = 'all', user=Depends(sales_user), db=Depends(db_session)):
    data = competition.overview(db, user)
    data['items'] = [r for r in data['items'] if provider == 'all' or r['provider'] == provider]
    return data


@router.get('/competition/{identity}/history')
def history(identity: str, limit: int = Query(50, ge=1, le=200), user=Depends(sales_user), db=Depends(db_session)):
    from ..competition import history as old_history
    return old_history(identity, Response(), limit, user, db)


@router.post('/export', response_model=s.Workbook)
def export(body: s.SalesExport, user=Depends(actor), db=Depends(db_session)):
    from ...services.platform_exports import sales_export
    return sales_export(db, user, body).json()
