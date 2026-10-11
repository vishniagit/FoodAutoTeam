"""Safe request summaries: registered template and aggregate values only."""
import json
import logging
import sys
from starlette.requests import Request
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


def observe_http(request:Request,status_code:int,elapsed_seconds:float)->None:
    collector:object=getattr(request.app.state,'request_metrics',None)
    if not isinstance(collector,RequestMetrics):return
    route_template:object=getattr(request.scope.get('route'),'path',None)
    tenant:object=getattr(request.state,'verified_tenant',None)
    try:
        collector.record(tenant,request.method,route_template,status_code,elapsed_seconds)
        safe=collector.safe_http_event(request.method,route_template,status_code,elapsed_seconds)
        if safe is not None:logger.info(json.dumps(safe,ensure_ascii=False,separators=(',',':')))
    except Exception:
        # A monitoring error must not break a completed business transaction;
        # exception text, request data and traceback are deliberately excluded.
        logger.warning('{"code":"HTTP_METRICS_UNAVAILABLE"}')
