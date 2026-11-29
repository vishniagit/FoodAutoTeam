from .security import effective_roles
import hashlib
import os
import secrets
import base64
import time
from urllib.parse import urlencode
import httpx
from contextlib import asynccontextmanager
from datetime import timedelta
from decimal import Decimal
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.routing import iter_route_contexts
from fastapi.responses import RedirectResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from .models import Audit, Base, DemoSession, OIDCSession, LoginState, Rule, SKU, Task, now
from . import cash_audit_models
from .security import ROLES, actor, claims_actor, verified_claims, db_session, demo_enabled, permissions, require, enabled_actor

from .services.audit import log
from .services.task_transitions import record_created, change_status
from .services.automation import run_rule
from .database import migrate, require_current_schema
from .domains.discovery import router as discovery_router
from .domains.group_chats import router as group_chats_router
from .domains.discovery_selection import router as discovery_selection_router
from .domains.development import router as development_router
from .domains.development import options_router as development_options_router
from .domains.lifecycle import router as lifecycle_router
from .domains.autopilot import router as autopilot_router
from .domains.b2b import router as b2b_router
from .domains.sales_decisions import router as sales_decisions_router
from .domains.b2b_orders import router as b2b_orders_router
from .domains.telegram_reports import router as telegram_reports_router
from .domains.telegram_report_bot import router as telegram_report_bot_router
from .domains.process_uat_workspace import router as process_uat_router
from .domains.employee_options import router as employee_options_router
from .domains.supplier_options import router as supplier_options_router
from .domains.supplier_directory import router as supplier_directory_router
from .domains.supplier_quotes_page import router as supplier_quotes_page_router
from .domains.process_uat_export import router as process_uat_export_router
from .domains.forecast_history import router as forecast_history_router
from .domains.employees_page import router as employees_page_router
from .domains.catalog import router as catalog_router
from .domains.approvals import router as approvals_router, ensure_workspace
from .domains.discussions import router as discussions_router
from .domains.notifications import router as notifications_router
from .domains.expense_requests import router as expense_requests_router
from .domains.finance_management import router as finance_management_router
from .domains.marketplace_reports import router as marketplace_reports_router
from .domains.marketplace_work import router as marketplace_work_router
from .domains.finance import router as finance_router
from .domains.opex import router as opex_router
from .domains.cash_ledger import router as cash_ledger_router
from .domains.finance_sources import router as finance_sources_router
from .domains.master_data import router as master_data_router
from .domains.supply import router as supply_router
from .domains.growth import router as growth_router
from .domains.growth_reads import router as growth_reads_router
from .domains.process_raci import router as process_raci_router
from .domains.process_results import router as process_results_router
from .domains.platform import router as platform_router
from .demo_workspace import demo_seed_disabled, seed_workspace
from .domains.team import router as team_router
from .domains.module_visibility import router as module_visibility_router
from .domains.crm import router as crm_router
from .domains.crm_reads import router as crm_reads_router
from .domains.design import router as design_router
from .domains.packaging_ai import router as packaging_ai_router
from .domains.assistant import router as assistant_router
from .domains.ai_jobs import router as ai_jobs_router
from .domains.design_reads import router as design_reads_router
from .domains.design_revisions import router as design_revisions_router
from .domains.task_transitions import router as task_transitions_router
from .domains.sku_attributes import router as sku_attributes_router
from .domains.core_field_provenance import router as core_field_provenance_router
from .domains.rule_config import router as rule_config_router
from .domains.order_payments import router as order_payments_router
from .domains.payout_reconciliation import router as payout_reconciliation_router
from .domains.sku_launch import router as sku_launch_router
from .domains.supplier_sku_conditions import router as supplier_sku_conditions_router
from .domains.suppliers_parameters import router as suppliers_parameters_router
from .domains.finance_mapping import router as finance_mapping_router
from .domains.finance_expenses import router as finance_expenses_router
from .domains.buyer_conversations import router as buyer_conversations_router
from .domains.shipment_plans import router as shipment_plans_router
from .domains.personal_delivery import router as personal_delivery_router
from .domains.automatic_capture import router as automatic_capture_router
from .domains.access_policies import router as access_policies_router
from .domains.pii_lifecycle import router as pii_lifecycle_router
from .domains.monthly_adoption import router as monthly_adoption_router
from .domains.forecast_quality import router as forecast_quality_router
from .domains.forecast_quality_automation import router as forecast_quality_automation_router
from .domains.samples import router as samples_router
from .domains.sample_reads import router as sample_reads_router
from .domains.workload import router as workload_router
from .domains.workload_reads import router as workload_reads_router
from .domains.procurement_reads import router as procurement_reads_router
from .domains.planning import router as planning_router
from .domains.radar import router as radar_router
from .domains.task_types import router as task_types_router
from .domains.contracts import router as contracts_router
from .domains.quarantine import router as quarantine_router
from .domains.disposal import router as disposal_router
from .domains.business_calendar import router as business_calendar_router
from .domains.food_specs import router as food_specs_router
from .domains.notification_settings import router as notification_settings_router
from .domains.approval_policies import router as approval_policies_router
from .domains.time_norms import router as time_norms_router
from .domains.attachments import router as attachments_router
from .domains.packaging import router as packaging_router
from .domains.content_quality import router as content_quality_router
from .domains.forecast_decisions import router as forecast_decisions_router
from .domains.lot_costs import router as lot_costs_router
from .domains.content_experiments import router as content_experiments_router
from .domains.change_reviews import router as change_reviews_router
from .domains.review_analysis import router as review_analysis_router
from .domains.data_marts import router as data_marts_router
from .domains.sessions import router as sessions_router
from .domains.local_auth import router as local_auth_router
from .domains.platform_v3 import router as platform_v3_router
from .domains.team_setup import router as team_setup_router
from .domains.streams import router as streams_router
from .domains.onboarding import router as onboarding_router
from .domains.effort import router as effort_router
from .domains.effort_reads import router as effort_reads_router
from .domains.prompts import router as prompts_router
from .domains.ai_gateway import router as ai_gateway_router
from .domains.queue_health import router as queue_health_router
from .domains.knowledge import router as knowledge_router
from .domains.retention import router as retention_router
from .domains.assistant_tools import router as assistant_tools_router
from .domains.rfq import router as rfq_router
from .domains.quality_expiry import router as quality_expiry_router
from .domains.warehouse_stock import router as warehouse_stock_router
from .domains.request_metrics import router as request_metrics_router
from .services.request_limits import RequestLimiter, config_from_env
from .services.request_limits_http import enforce_peer_limit
from .services.request_metrics import RequestMetrics
from .services.http_observability import configure_http_logging, observe_http
from .services.request_body_limit import RequestBodyLimitMiddleware, body_limit_from_env
from .services.platform_snapshots import SnapshotPreparing, preparing_response
from .domains.role_dashboard import router as role_dashboard_router
from .domains.paged_lists import router as paged_lists_router
from .domains.process_maps import router as process_maps_router
from .domains.dashboard_history import router as dashboard_history_router
from .domains.packaging_preview import router as packaging_preview_router
from .domains.sku_matrix import router as sku_matrix_router
from .domains.digests import router as digests_router
from .domains.catalog_export import router as catalog_export_router
from .domains.import_defects import router as import_defects_router
from .domains.process_documentation import router as process_documentation_router
from .domains.receipt_evidence import router as receipt_evidence_router
from .domains.lot_allocations import router as lot_allocations_router
from .domains.sales_signals import router as sales_signals_router
from .domains.pnl import router as pnl_router
from .domains.pnl_sheet import router as pnl_sheet_router
from .domains.competition import router as competition_router
from .domains.price_economics import router as price_economics_router
from .domains.supply_risk import router as supply_risk_router
from .domains.catalog_quality import router as catalog_quality_router
from .domains.catalog_extended_export import router as catalog_extended_export_router
from .domains.calculation_center import router as calculation_center_router
from .services.task_presenter import task_dict as present_task
from .services.task_visibility import query_visible_tasks
from .workspace_models import Employee
from .services.task_access import can_work, assignee
from .services.operations import claim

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

from . import workspace_v2_models
from .domains.workspace_v2 import router as workspace_v2_router

app = FastAPI(title='Slim Team API', version='0.62.0', lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.add_exception_handler(SnapshotPreparing, preparing_response)
@app.middleware('http')
async def transport_security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=()')
    response.headers.setdefault('Cross-Origin-Opener-Policy', 'same-origin')
    return response


app.include_router(workspace_v2_router)
app.include_router(sales_decisions_router)
app.include_router(b2b_orders_router)
app.include_router(telegram_reports_router)
app.include_router(telegram_report_bot_router)
app.include_router(crm_reads_router)
app.include_router(design_reads_router)
app.include_router(design_revisions_router)
app.include_router(task_transitions_router)
app.include_router(sku_attributes_router)
app.include_router(core_field_provenance_router)
app.include_router(rule_config_router)
app.include_router(order_payments_router)
app.include_router(payout_reconciliation_router)
app.include_router(sku_launch_router)
app.include_router(supplier_sku_conditions_router)
app.include_router(suppliers_parameters_router)
app.include_router(finance_mapping_router)
app.include_router(finance_expenses_router)
app.include_router(opex_router)
app.include_router(cash_ledger_router)
app.include_router(finance_sources_router)
app.include_router(buyer_conversations_router)
app.include_router(shipment_plans_router)
app.include_router(personal_delivery_router)
app.include_router(automatic_capture_router)
app.include_router(access_policies_router)
app.include_router(pii_lifecycle_router)
app.include_router(growth_reads_router)
app.include_router(process_raci_router)
app.include_router(process_results_router)
app.include_router(effort_reads_router)
app.include_router(monthly_adoption_router)
app.include_router(forecast_quality_router)
app.include_router(forecast_quality_automation_router)
app.include_router(sample_reads_router)
app.include_router(request_metrics_router)
app.include_router(role_dashboard_router)
app.include_router(paged_lists_router)
app.include_router(process_maps_router)
app.include_router(dashboard_history_router)
app.include_router(packaging_preview_router)
app.include_router(sku_matrix_router)
app.include_router(digests_router)
app.include_router(catalog_export_router)
app.include_router(import_defects_router)
app.include_router(process_documentation_router)
app.include_router(receipt_evidence_router)
app.include_router(lot_allocations_router)
app.include_router(sales_signals_router)
app.include_router(price_economics_router)
app.include_router(competition_router)
app.include_router(pnl_router)
app.include_router(pnl_sheet_router)
app.include_router(supply_risk_router)
app.include_router(catalog_quality_router)
app.include_router(catalog_extended_export_router)
app.include_router(calculation_center_router)
app.include_router(process_uat_router)
app.include_router(employee_options_router)
app.include_router(supplier_options_router)
app.include_router(supplier_directory_router)
app.include_router(supplier_quotes_page_router)
app.include_router(process_uat_export_router)
app.include_router(packaging_ai_router)
app.include_router(assistant_router)
app.include_router(ai_jobs_router)
app.include_router(workload_reads_router)
app.include_router(procurement_reads_router)
app.include_router(forecast_history_router)
app.include_router(employees_page_router)
app.include_router(marketplace_reports_router)
app.include_router(marketplace_work_router)
app.include_router(catalog_router)
app.include_router(discovery_router)
app.include_router(group_chats_router)
app.include_router(discovery_selection_router)
app.include_router(development_router)
app.include_router(development_options_router)
app.include_router(approvals_router)
app.include_router(notifications_router)
app.include_router(expense_requests_router)
app.include_router(finance_management_router)
app.include_router(discussions_router)
app.include_router(local_auth_router)
app.include_router(platform_v3_router)
app.include_router(module_visibility_router)
app.include_router(team_setup_router)
for domain_router in (finance_router, master_data_router, supply_router, growth_router, platform_router, team_router, crm_router, design_router, samples_router, workload_router, planning_router, radar_router, task_types_router, contracts_router, quarantine_router, notification_settings_router, disposal_router, business_calendar_router, food_specs_router, approval_policies_router, time_norms_router, attachments_router, packaging_router, content_quality_router, forecast_decisions_router, lot_costs_router, content_experiments_router, change_reviews_router, review_analysis_router, data_marts_router, sessions_router, streams_router, onboarding_router, effort_router, prompts_router, ai_gateway_router, queue_health_router, knowledge_router, retention_router, assistant_tools_router, rfq_router, quality_expiry_router, warehouse_stock_router):
    app.include_router(domain_router)

app.add_middleware(RequestBodyLimitMiddleware)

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

class DemoLogin(BaseModel):
    role: str

@app.get('/health')
def health(db=Depends(db_session)):
    db.execute(text('SELECT 1'))
    return {'status': 'ok', 'database': 'ok', 'demo': demo_enabled(),
            'oidc': all(os.getenv(k) for k in ('OIDC_ISSUER', 'OIDC_CLIENT_ID', 'OIDC_REDIRECT_URI', 'OIDC_AUDIENCE'))}

@app.post('/auth/demo')
def login(body: DemoLogin, request: Request, response: Response, db=Depends(db_session)):
    if not demo_enabled():
        raise HTTPException(404)
    if request.headers.get('origin') not in os.getenv('WEB_ORIGIN', 'http://127.0.0.1:3000').split(','):
        raise HTTPException(403, 'Недопустимый источник запроса')
    if body.role not in ROLES:
        raise HTTPException(422, 'Неизвестная роль')
    old = request.cookies.get('slim_session')
    if old:
        previous = db.get(DemoSession, hashlib.sha256(old.encode()).hexdigest())
        if previous:
            db.delete(previous)
    token = secrets.token_urlsafe(32)
    db.add(DemoSession(token_hash=hashlib.sha256(token.encode()).hexdigest(), role=body.role, expires_at=now() + timedelta(hours=8)))
    db.commit()
    response.set_cookie('slim_session', token, httponly=True, samesite='strict', secure=os.getenv('COOKIE_SECURE', 'false') == 'true', max_age=28800)
    return {'ok': True}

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

def oidc_config():
    issuer, client, redirect, audience = (os.getenv(k) for k in ('OIDC_ISSUER', 'OIDC_CLIENT_ID', 'OIDC_REDIRECT_URI', 'OIDC_AUDIENCE'))
    if not all((issuer, client, redirect, audience)):
        raise HTTPException(503, 'Для входа настройте OIDC_ISSUER, OIDC_CLIENT_ID, OIDC_REDIRECT_URI и OIDC_AUDIENCE')
    return issuer.rstrip('/'), client, redirect, audience

@app.get('/auth/login')
def oidc_login(db=Depends(db_session)):
    issuer, client, redirect, _ = oidc_config()
    state, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(3))
    db.add(LoginState(state_hash=hashlib.sha256(state.encode()).hexdigest(), verifier=verifier, nonce=nonce, expires_at=now()+timedelta(minutes=5)))
    db.commit()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    query = urlencode({'client_id':client, 'redirect_uri':redirect, 'response_type':'code', 'scope':'openid profile', 'state':state, 'nonce':nonce, 'code_challenge':challenge, 'code_challenge_method':'S256'})
    response = RedirectResponse(issuer+'/protocol/openid-connect/auth?'+query)
    response.set_cookie('slim_login_state', state, httponly=True, samesite='lax', secure=os.getenv('COOKIE_SECURE','false')=='true', max_age=300)
    return response

@app.get('/auth/callback')
async def oidc_callback(request: Request, code: str, state: str, db=Depends(db_session)):
    issuer, client, redirect, audience = oidc_config()
    cookie = request.cookies.get('slim_login_state', '')
    if not cookie or not secrets.compare_digest(cookie, state):
        raise HTTPException(400, 'Недействительный state')
    pending = db.get(LoginState, hashlib.sha256(state.encode()).hexdigest())
    if not pending or pending.expires_at.replace(tzinfo=now().tzinfo) <= now():
        raise HTTPException(400, 'Запрос входа истёк')
    verifier, nonce = pending.verifier, pending.nonce
    db.delete(pending)
    db.commit()
    data = {'grant_type':'authorization_code', 'client_id':client, 'code':code, 'redirect_uri':redirect, 'code_verifier':verifier}
    if os.getenv('OIDC_CLIENT_SECRET'):
        data['client_secret'] = os.getenv('OIDC_CLIENT_SECRET')
    try:
        async with httpx.AsyncClient(timeout=10) as http:
            result = await http.post(issuer+'/protocol/openid-connect/token', data=data)
            result.raise_for_status()
            tokens = result.json()
        identity = verified_claims(tokens['id_token'], client)
        if identity.get('nonce') != nonce:
            raise HTTPException(401, 'Недействительный nonce')
        claims = verified_claims(tokens['access_token'], audience)
        if claims['sub'] != identity['sub']:
            raise HTTPException(401, 'Несовпадение пользователя')
        user = enabled_actor(db, claims_actor(claims))
    except (httpx.HTTPError, KeyError, ValueError):
        raise HTTPException(401, 'Не удалось завершить вход')
    ensure_workspace(db,user['tenant_id'])
    token = secrets.token_urlsafe(32)
    ttl = max(0, min(900, int(claims['exp'] - now().timestamp())))
    db.add(OIDCSession(token_hash=hashlib.sha256(token.encode()).hexdigest(), subject=user['id'], tenant_id=user['tenant_id'], roles=user['roles'], expires_at=now()+timedelta(seconds=ttl)))
    log(db, user, 'auth.login', {})
    db.commit()
    response = RedirectResponse(os.getenv('WEB_ORIGIN', 'http://127.0.0.1:3000').split(',')[0], status_code=303)
    response.delete_cookie('slim_login_state')
    response.set_cookie('slim_session',token,httponly=True,samesite='strict',secure=os.getenv('COOKIE_SECURE','false')=='true',max_age=ttl)
    return response

@app.get('/me')
def me(user=Depends(actor), db=Depends(db_session)):
    result = {key: user[key] for key in ('id', 'roles', 'tenant_id', 'demo') if key in user}
    result.update(permissions=sorted(permissions(user)), role_names=ROLES)
    from .services.cash_ledger import can_payroll
    if can_payroll(db, user): result['permissions'].append('finance.payroll')
    context = user.get('_access_context')
    if context is not None:
        result['access_policy'] = {'state': context.policy_state, 'version': context.policy_version,
            'hash': context.policy_hash, 'blocked': context.blocked,
            'row_scope_active': False,
            'unsupported_restricted_routes_denied': context.brands.mode != 'all' or context.categories.mode != 'all'}
    return result

def rows(db, model, user):
    return db.scalars(select(model).where(model.tenant_id == user['tenant_id'])).all()

def task_dict(t, db, user):
    return present_task(t, db, user)


def visible_tasks(db, user):
    return list(db.scalars(query_visible_tasks(user).order_by(Task.created_at.desc())))

@app.get('/tasks')
def tasks(user=Depends(require('tasks.read')), db=Depends(db_session)):
    return [task_dict(t, db, user) for t in visible_tasks(db, user)]

class NewTask(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    role: str
    priority: str = 'normal'
    due_days: int = Field(default=2, ge=1, le=365)
    assignee_id: str | None = None

    @field_validator('title')
    @classmethod
    def clean_title(cls, v):
        if len(v.strip()) < 3:
            raise ValueError('Введите название задачи')
        return v.strip()

@app.post('/tasks', status_code=201)
def create_task(body: NewTask, user=Depends(require('tasks.write')), db=Depends(db_session)):
    if body.role not in ROLES or body.priority not in ('normal', 'high'):
        raise HTTPException(422, 'Неверная роль или приоритет')
    if not effective_roles(user) & {'head', 'admin'} and body.role not in effective_roles(user):
        raise HTTPException(403, 'Можно создавать задачи только для своей роли')
    if body.assignee_id:
        e = assignee(db, body.assignee_id, body.role, user['tenant_id'])
        if not effective_roles(user) & {'head', 'admin'} and e.subject != user['id']:
            raise HTTPException(403, 'Можно назначить задачу только на себя')
    t = Task(tenant_id=user['tenant_id'], assignee_id=body.assignee_id, title=body.title, role=body.role, priority=body.priority, due_at=now() + timedelta(days=body.due_days))
    db.add(t)
    record_created(db,t,mode='manual',source_kind='task.manual_creation',actor=user.get('id') or None)
    from .services.personal_notifications import assigned
    assigned(db,t)
    log(db, user, 'task.created', {'id': t.id, 'title': t.title, 'role': t.role, 'assignee_id': t.assignee_id})
    db.commit()
    return task_dict(t, db, user)

class Transition(BaseModel):
    status: str
    version: int

@app.patch('/tasks/{task_id}')
def transition(task_id: str, body: Transition, user=Depends(require('tasks.write')), db=Depends(db_session)):
    # Lock prevents lost updates and stale approval in PostgreSQL.
    t = db.scalar(select(Task).where(Task.id == task_id, Task.tenant_id == user['tenant_id']).with_for_update())
    if not t:
        raise HTTPException(404)
    if not can_work(db, t, user):
        raise HTTPException(403, 'Задача назначена другому исполнителю')
    if t.version != body.version:
        raise HTTPException(409, 'Задача изменилась. Обновите страницу')
    allowed = {'open': {'in_progress', 'cancelled'}, 'in_progress': {'waiting', 'done', 'cancelled'}, 'waiting': {'done', 'in_progress', 'cancelled'}, 'done': {'in_progress'}, 'cancelled': {'in_progress'}}
    if body.status not in allowed[t.status]:
        raise HTTPException(422, 'Недопустимый переход')
    from .services.platform_tasks import check_transition
    check_transition(db,user,t,body.status)
    previous = t.status
    change_status(db,t,body.version,body.status,mode='manual',source_kind='task.manual_transition',actor=user.get('id') or None)
    log(db, user, 'task.status_changed', {'id': t.id, 'from': previous, 'to': t.status})
    db.commit()
    return task_dict(t, db, user)

class Stock(BaseModel):
    stock: int = Field(ge=0, le=10000000)

@app.patch('/catalog/{sku_id}/stock')
def stock(sku_id: str, body: Stock, user=Depends(require('catalog.write')), db=Depends(db_session)):
    from .services.onec_stock import latest
    if latest(db, user['tenant_id']):
        raise HTTPException(409, 'Остатки ведёт склад фулфилмента: загрузите новый снимок или оформите ожидаемое движение склада')
    s = db.scalar(select(SKU).where(SKU.id == sku_id, SKU.tenant_id == user['tenant_id']))
    if not s:
        raise HTTPException(404)
    log(db, user, 'catalog.stock_changed', {'code': s.code, 'before': s.stock, 'after': body.stock})
    s.stock = body.stock
    db.commit()
    return {'ok': True}

@app.get('/automation')
def automation(user=Depends(require('automation.write')), db=Depends(db_session)):
    return [{k:getattr(r,k) for k in ('id','kind','enabled','threshold','schedule_minutes','next_run_at','last_run_at','last_result')} for r in rows(db, Rule, user)]

from .domains.rule_config import Configure as RuleConfigInput

class RuleUpdate(RuleConfigInput):
    pass

@app.put('/automation/{rule_id}')
def update_rule(rule_id: str, body: RuleUpdate, user=Depends(require('automation.write')), db=Depends(db_session)):
    from .services import rule_config as config_service
    evidence,unchanged=config_service.save(db,user,rule_id,body.model_dump(mode='json'))
    db.commit()
    return {'ok':True,'config_version':evidence.config_version,'evidence_id':evidence.id,'unchanged':unchanged}

@app.post('/automation/run')
def run_rules(user=Depends(require('automation.write')), db=Depends(db_session)):
    # Serialize runs per tenant using the rule row in production PostgreSQL.
    r = db.scalar(select(Rule).where(Rule.tenant_id == user['tenant_id'], Rule.kind == 'stock_low').with_for_update())
    try:
        result=run_rule(db,r,user) if r else {'created':0,'closed':0,'external_writes':0}
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'Проверка уже выполняется. Обновите данные или повторите запуск.')
    return result

@app.get('/finance')
def finance(user=Depends(require('finance.read')), db=Depends(db_session)):
    log(db, user, 'finance.viewed', {})
    products = rows(db, SKU, user)
    result = [{'code': s.code, 'name': s.name, 'price': str(s.price), 'cost': str(s.cost), 'gross_margin': str(((s.price - s.cost) / s.price * 100).quantize(Decimal('0.1'))) if s.price else None} for s in products]
    db.commit()
    return result

@app.get('/audit')
def audit(user=Depends(require('audit.read')), db=Depends(db_session)):
    records = db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id']).order_by(Audit.created_at.desc()).limit(100)).all()
    return [{'id': a.id, 'actor': a.actor, 'action': a.action, 'detail': a.detail, 'created_at': a.created_at} for a in records]

@app.get('/team')
def team(user=Depends(require('team.read')), db=Depends(db_session)):
    from sqlalchemy import func
    from .services.task_visibility import task_predicates
    loads = dict(db.execute(select(Task.role, func.count(Task.id)).where(*task_predicates(user),
        Task.status.not_in(('done', 'cancelled'))).group_by(Task.role)).all())
    return [{'role': r, 'name': name, 'open_tasks': loads.get(r, 0)} for r, name in ROLES.items() if r not in ('admin', 'viewer')]

from .domains.product_documents import router as product_documents_router
app.include_router(product_documents_router)
app.include_router(lifecycle_router)
app.include_router(autopilot_router)
app.include_router(b2b_router)

from .domains.content_workspace import router as content_workspace_router
app.include_router(content_workspace_router)

from .domains.task_details import router as task_details_router
app.include_router(task_details_router)
