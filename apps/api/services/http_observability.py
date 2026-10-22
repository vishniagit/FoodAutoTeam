"""Safe request summaries: registered template and aggregate values only."""
import json
import logging
import sys
from starlette.requests import Request
from starlette.routing import Match
from fastapi.routing import RouteContext, iter_route_contexts
from .request_metrics import RequestMetrics

logger=logging.getLogger('slimteam.http')


class JSONStreamHandler(logging.Handler):
    def emit(self,record:logging.LogRecord)->None:
        # Resolve stderr at emission, rather than retaining a test capture stream.
        try:sys.stderr.write(self.format(record)+'\n')
        except (OSError,ValueError):pass


def configure_http_logging()->None:
    if not any(isinstance(handler,JSONStreamHandler) for handler in logger.handlers):
        handler=JSONStreamHandler()
        handler.setFormatter(logging.Formatter('%(message)s'))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate=False


def request_template(request:Request, collector:RequestMetrics)->str|None:
    route=request.scope.get('route')
    direct:object=getattr(route,'path',None)
    # Included FastAPI routers retain the local APIRoute in scope after their
    # effective context exits. Resolve via the registered inclusion contexts,
    # never by logging the concrete URL or guessing a prefix.
    if not hasattr(request.app,'routes'):
        return direct if isinstance(direct,str) else None
    cached:tuple[RequestMetrics,dict[int,list[RouteContext]]]|None=getattr(request.app.state,'observation_route_contexts',None)
    if cached is None or cached[0] is not collector:
        by_route:dict[int,list[RouteContext]]={}
        for context in iter_route_contexts(request.app.routes):
            by_route.setdefault(id(context.original_route),[]).append(context)
        cached=(collector,by_route)
        request.app.state.observation_route_contexts=cached
    for context in cached[1].get(id(route),[]):
        if context.matches(request.scope)[0] is Match.FULL:
            template:object=context.path
            return template if isinstance(template,str) else None
    return direct if isinstance(direct,str) else None


def observe_http(request:Request,status_code:int,elapsed_seconds:float)->None:
    collector:object=getattr(request.app.state,'request_metrics',None)
    if not isinstance(collector,RequestMetrics):return
    tenant:object=getattr(request.state,'verified_tenant',None)
    try:
        route_template=request_template(request,collector)
        collector.record(tenant,request.method,route_template,status_code,elapsed_seconds)
        safe=collector.safe_http_event(request.method,route_template,status_code,elapsed_seconds)
        if safe is not None:logger.info(json.dumps(safe,ensure_ascii=False,separators=(',',':')))
    except Exception:
        # A monitoring error must not break a completed business transaction;
        # exception text, request data and traceback are deliberately excluded.
        logger.warning('{"code":"HTTP_METRICS_UNAVAILABLE"}')
