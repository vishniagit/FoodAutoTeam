from ...services.platform_read_session import read_session
"""H13 insights: queued snapshots, personal AI explanations, no external I/O."""
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, Query, Response
from ...security import db_session, require
from ...services import insights_v3 as service, insights_explain as explain, reports_v3_features
from . import insights_schemas as s
from ...services import attention_rules
from ...services import platform_snapshots
from ...services.platform_snapshots import PREPARING_RESPONSE
from ...services.explain.insight_signals import annotate

router = APIRouter(tags=['platform-insights'])


@router.get('/insights/anomalies', response_model=s.Anomalies, responses={
    **PREPARING_RESPONSE,
    200: {'headers': {'X-Snapshot-Refreshing': {'schema': {'type': 'boolean'},
                                              'description': 'Показывается предыдущая сводка, пока готовится свежая.'}}},
})
def anomalies(response: Response, days: int = Query(28, ge=1, le=28),
              user=Depends(require('reports.read')), db=Depends(read_session)):
    data = platform_snapshots.read(db, user, 'anomalies', {'days': days})
    if data['refreshing']:
        response.headers['X-Snapshot-Refreshing'] = 'true'
    return {'items': data['items'], 'reason': data['reason']}


@router.get('/insights/analyses', response_model=s.Analyses, responses=PREPARING_RESPONSE)
def analyses(since: date | None = None, until: date | None = None,
             relative: str = Query('30d', max_length=32), provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all',
             threshold: int = Query(90, ge=1, le=730),
             user=Depends(require('reports.read')), db=Depends(read_session)):
    from ...services import insight_analyses
    return insight_analyses.read(db, user, since, until, relative, provider, threshold)


def options(since: date | None = None, until: date | None = None, relative: str = Query('30d', max_length=32),
            compare: Literal['previous_period', 'previous_year'] = 'previous_period',
            provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all', category: str | None = Query(None, max_length=200)):
    return dict(since=since, until=until, relative=relative, compare=compare, provider=provider, category=category)


@router.get('/insights', response_model=s.Insights, responses=PREPARING_RESPONSE)
def overview(opts=Depends(options), user=Depends(require('reports.read')), db=Depends(read_session)):
    return annotate(service.read(db, user, **opts), attention_rules.read(db, user), opts["provider"], opts["category"])


@router.get('/insights/sku/{sku_id}', response_model=s.Insights, responses=PREPARING_RESPONSE)
def sku(sku_id: str, opts=Depends(options), user=Depends(require('reports.read')), db=Depends(read_session)):
    return annotate(service.read(db, user, **opts, sku_id=sku_id), attention_rules.read(db, user), opts["provider"], opts["category"])


@router.get('/insights/explain/estimate', response_model=s.ExplainEstimate)
def estimate(user=Depends(require('reports.read')), db=Depends(db_session)):
    service.reports.authorize(user)
    return reports_v3_features.estimate(db, user, 'change_explain')


@router.post('/insights/explain', response_model=s.ExplainResult, status_code=202)
def create_explanation(body: s.ExplainRequest, user=Depends(require('reports.read')), db=Depends(db_session)):
    return explain.request(db, user, body)


@router.get('/insights/explain/history/{sku_id}', response_model=s.ExplainHistory)
def explanations(sku_id: str, opts=Depends(options), user=Depends(require('reports.read')), db=Depends(db_session)):
    return explain.history(db, user, **opts, sku_id=sku_id)


@router.get('/insights/explain/{job_id}', response_model=s.ExplainResult)
def explanation(job_id: str, user=Depends(require('reports.read')), db=Depends(db_session)):
    return explain.status(db, user, job_id)
