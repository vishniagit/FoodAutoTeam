import hashlib
import os
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from decimal import Decimal
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.routing import iter_route_contexts
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, select, text
from .models import DemoSession, OIDCSession, Rule, SKU, Task, now
from .security import actor, db_session, demo_enabled

from .services.audit import log
from .database import migrate, require_current_schema
from .domains.group_chats import compat_router as group_chats_router
from .domains.autopilot import router as autopilot_router
from .domains.catalog import router as catalog_router
from .domains.approvals import ensure_workspace
from .domains.notifications import router as notifications_router
from .demo_workspace import demo_seed_disabled, seed_workspace
from .domains.design import compat_router as design_router
from .domains.assistant import router as assistant_router
from .domains.samples import router as samples_router
from .domains.notification_settings import router as notification_settings_router
from .domains.attachments import router as attachments_router
from .domains.local_auth import router as local_auth_router
from .domains.platform_v3 import router as platform_v3_router
from .domains.team_setup import router as team_setup_router
from .domains.warehouse_stock import router as warehouse_stock_router
from .services.request_limits import RequestLimiter, config_from_env
from .services.request_limits_http import enforce_peer_limit
from .services.request_metrics import RequestMetrics
from .services.http_observability import configure_http_logging, observe_http
from .services.openapi_components import keep_component_names
from .services.external_tokens import ExternalCredentialBoundary
from .services.request_body_limit import RequestBodyLimitMiddleware, body_limit_from_env
from .services.platform_snapshots import SnapshotPreparing, preparing_response
from .domains.pnl import compat_router as pnl_router
from .services.task_presenter import task_dict as present_task

def seed(db):
    if demo_seed_disabled(db):
        return
    if db.scalar(select(SKU).where(SKU.tenant_id == 'demo')):
        return
    products = [('ST-001', 'Гранола с миндалём', 'Завтраки', 68, '490', '215', ['WB', 'Ozon']), ('ST-002', 'Протеиновый батончик', 'Снеки', 340, '189', '82', ['Ozon']), ('ST-003', 'Паста из фундука', 'Пасты', 42, '650', '310', ['WB', 'Ozon']), ('ST-004', 'Кокосовые чипсы', 'Снеки', 520, '249', '95', ['WB']), ('ST-005', 'Чай с облепихой', 'Напитки', 180, '390', '160', ['WB', 'Ozon']), ('ST-006', 'Набор полезных завтраков', 'Наборы', 95, '1290', '610', ['Ozon'])]
    for code, name, category, stock, price, cost, channels in products:
        db.add(SKU(tenant_id='demo', code=code, name=name, category=category, stock=stock, price=Decimal(price), cost=Decimal(cost), channels=channels, status='active'))
    for title, role, priority, status, days in [('Утвердить упаковку новой гранолы', 'designer', 'high', 'waiting', 1), ('Сверить выплату Ozon за неделю', 'finance', 'high', 'in_progress', 2), ('Запросить образцы у поставщика', 'buyer', 'normal', 'open', 3), ('Подготовить SEO-тексты карточек', 'marketplace_manager', 'normal', 'in_progress', 4), ('Проверить маркировку партии', 'logistician', 'high', 'open', -1), ('Собрать отзывы по новой линейке', 'product_manager', 'normal', 'done', 2)]:
        db.add(Task(tenant_id='demo', title=title, role=role, priority=priority, status=status, due_at=now() + timedelta(days=days)))
    db.add(Rule(tenant_id='demo', kind='stock_low', threshold=100))
    db.commit()

@asynccontextmanager
async def lifespan(app):
    app.state.request_body_limit = body_limit_from_env(os.environ)
    app.state.document_upload_body_limit = body_limit_from_env({'API_MAX_REQUEST_BYTES':os.getenv('API_MAX_DOCUMENT_REQUEST_BYTES',str(28*1024*1024))})
    app.state.request_limiter = RequestLimiter(config_from_env(os.environ))
    app.state.request_metrics = RequestMetrics()
    app.state.request_metrics.register_routes(context.path for context in iter_route_contexts(app.routes))
    configure_http_logging()
    url = os.getenv('DATABASE_URL', 'sqlite:///./slimteam.db')
    pool = {} if url.startswith('sqlite') else {
        'pool_size': int(os.getenv('API_DB_POOL_SIZE', '4')),
        'max_overflow': int(os.getenv('API_DB_MAX_OVERFLOW', '2')),
        'pool_timeout': 10, 'pool_recycle': 1800}
    app.state.engine = create_engine(url, connect_args={'check_same_thread': False} if url.startswith('sqlite') else {},
                                     pool_pre_ping=True, **pool)
    if app.state.engine.dialect.name == 'sqlite' or os.getenv('AUTO_MIGRATE', 'false') == 'true':
        migrate(app.state.engine)
    else:
        require_current_schema(app.state.engine)
    if demo_enabled():
        from sqlalchemy.orm import Session
        with Session(app.state.engine) as db:
            seed(db)
            ensure_workspace(db,'demo')
            if os.getenv('DEMO_EXTENDED_DATA', 'false') == 'true':
                seed_workspace(db)
                from .demo_design import seed_creative_workspace
                seed_creative_workspace(db)
    yield
    app.state.engine.dispose()

from .domains.workspace_v2 import router as workspace_v2_router

app = FastAPI(title='Slim Team API', version='0.62.0', lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
generate_openapi = app.openapi


def openapi():
    if app.openapi_schema is None:
        keep_component_names(generate_openapi())
    return app.openapi_schema


app.openapi = openapi
app.add_exception_handler(SnapshotPreparing, preparing_response)
@app.middleware('http')
async def transport_security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=()')
    response.headers.setdefault('Cross-Origin-Opener-Policy', 'same-origin')
    return response

app.include_router(workspace_v2_router)
app.include_router(pnl_router)
app.include_router(assistant_router)
app.include_router(catalog_router)
app.include_router(group_chats_router)
app.include_router(notifications_router)
app.include_router(local_auth_router)
app.include_router(platform_v3_router)
app.include_router(team_setup_router)
app.include_router(design_router)
app.include_router(samples_router)
app.include_router(notification_settings_router)
app.include_router(attachments_router)
app.include_router(warehouse_stock_router)

app.add_middleware(RequestBodyLimitMiddleware)
app.add_middleware(ExternalCredentialBoundary)

@app.middleware('http')
async def no_cache(request, call_next):
    started = time.monotonic()
    status = 500
    try:
        try:
            from .services.request_path import app_path
            path = app_path(request.scope)
            if os.getenv('PLATFORM_MODE', 'false').lower() == 'true' and (path.startswith('/demo/') or path in {'/demo', '/auth/demo'}):
                raise HTTPException(404)
            enforce_peer_limit(request)
        except HTTPException as exc:
            from .services import onec_attempts
            if onec_attempts.is_push(request.scope):
                from starlette.concurrency import run_in_threadpool
                code = {429: 'rate_limited', 503: 'rate_limit_unavailable'}.get(exc.status_code, 'request_forbidden')
                await run_in_threadpool(onec_attempts.transport_rejection, request.scope, exc.status_code, code, exc.detail, None)
                response = onec_attempts.error(exc.status_code, code, exc.detail, exc.headers)
            else:
                response = JSONResponse(status_code=exc.status_code, content={'detail': exc.detail}, headers=exc.headers)
        else:
            response = await call_next(request)
        status = response.status_code
    finally:
        observe_http(request, status, time.monotonic() - started)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response

@app.get('/health')
def health(db=Depends(db_session)):
    db.execute(text('SELECT 1'))
    return {'status': 'ok', 'database': 'ok', 'demo': demo_enabled(),
            'oidc': all(os.getenv(k) for k in ('OIDC_ISSUER', 'OIDC_CLIENT_ID', 'OIDC_REDIRECT_URI', 'OIDC_AUDIENCE'))}

@app.post('/auth/logout')
def logout(response: Response, request: Request, user=Depends(actor), db=Depends(db_session)):
    token = request.cookies.get('slim_session', '')
    entry = db.get(DemoSession, hashlib.sha256(token.encode()).hexdigest())
    if entry:
        db.delete(entry)
    oidc = db.get(OIDCSession, hashlib.sha256(token.encode()).hexdigest())
    if oidc:
        db.delete(oidc)
    log(db, user, 'auth.logout', {})
    db.commit()
    response.delete_cookie('slim_session')
    return {'ok': True}

def task_dict(t, db, user):
    return present_task(t, db, user)


app.include_router(autopilot_router)
