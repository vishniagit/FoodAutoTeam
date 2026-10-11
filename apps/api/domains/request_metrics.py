from fastapi import APIRouter,Depends,HTTPException,Request,Response
from typing import TypedDict
from ..security import require
from ..services.request_metrics import RequestMetrics,MetricsSnapshot

router=APIRouter(prefix='/request-metrics',tags=['request-metrics'])


class VerifiedTenant(TypedDict):
    tenant_id:str


def get_metrics(request:Request,response:Response,user:VerifiedTenant=Depends(require('audit.read')))->MetricsSnapshot:
    # Framework app.state is dynamic; narrow the boundary before using the collector.
    collector:object=getattr(request.app.state,'request_metrics',None)
    if not isinstance(collector,RequestMetrics):raise HTTPException(503,'Сбор метрик процесса ещё не подключён')
    response.headers['Cache-Control']='no-store'
    return collector.snapshot(user['tenant_id'])


router.add_api_route('',get_metrics,methods=['GET'])
