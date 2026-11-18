from ..security import effective_roles
import asyncio
import logging
import time
from datetime import timedelta, timezone
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from ..ai_models import AIBudget, AIMonthLedger, AIRouteConfig
from ..assistant_models import AssistantConversation, AssistantMessage
from ..models import now
from ..security import db_session, require
from ..services import assistant as service
from ..services.ai_gateway import GatewayRequest, amount, digest, reserve, settle, units, user_key
from ..services.audit import log
from .knowledge import readable_rows

router = APIRouter(prefix='/assistant', tags=['assistant'])
logger = logging.getLogger('slimteam.assistant')
# A background answer still unsettled after this long was lost (the API restarted while Codex worked).
LOST_AFTER = timedelta(minutes=10)


USERS = {'admin', 'head'}  # owner decision 17.11.2026: open to the head as well


def admin(user=Depends(require('team.write'))):
    # Using the assistant: administrators and the head. Its tools read with the user's own rights.
    if not USERS & effective_roles(user): raise HTTPException(403, 'Помощник доступен руководителю и администратору')
    return user


def configure_admin(user=Depends(require('team.write'))):
    # Assistant settings stay with administrators.
    if 'admin' not in effective_roles(user): raise HTTPException(403, 'Настройки помощника меняет администратор')
    return user


def budget(db, tenant, scope, key):
    row = db.scalar(select(AIBudget).where(AIBudget.tenant_id == tenant, AIBudget.scope == scope, AIBudget.scope_key == key))
    ledger = db.scalar(select(AIMonthLedger).where(AIMonthLedger.tenant_id == tenant, AIMonthLedger.scope == scope,
        AIMonthLedger.scope_key == key, AIMonthLedger.month == now().strftime('%Y-%m')))
    return {'monthly_limit': str(amount(row.monthly_limit_units)) if row else None,
        'spent': str(amount(ledger.spent_units) if ledger else Decimal(0)),
        'reserved': str(amount(ledger.reserved_units) if ledger else Decimal(0))}


def status_data(db, user):
    config, problems = service.readiness(db, user['tenant_id'])
    return {'available': not problems, 'problems': problems,
        'enabled': config['provider'] == service.provider() and config['enabled'], 'route_version': config['version'],
        'provider': service.provider(), 'model': service.model(), 'configurable': not service.setup_problems(),
        'budget': budget(db, user['tenant_id'], 'task', service.TASK),
        'tenant_budget': budget(db, user['tenant_id'], 'tenant', '*'),
        'retention_days': service.RETENTION_DAYS, 'hourly_limit': service.HOURLY_QUESTIONS,
        'data_sources': [value[1] for value in service.SOURCES.values()]}


@router.get('/status')
def status(response: Response, user=Depends(admin), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return status_data(db, user)


class SettingsInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = Field(strict=True)
    monthly_limit: Decimal = Field(ge=0, le=1000000000, max_digits=12, decimal_places=2)
    route_version: int = Field(ge=0, strict=True)


def set_budget(db, tenant, scope, key, limit, create_only=False):
    row = db.scalar(select(AIBudget).where(AIBudget.tenant_id == tenant, AIBudget.scope == scope, AIBudget.scope_key == key)
        .with_for_update().execution_options(populate_existing=True))
    if row is not None and create_only: return
    ledger = db.scalar(select(AIMonthLedger).where(AIMonthLedger.tenant_id == tenant, AIMonthLedger.scope == scope,
        AIMonthLedger.scope_key == key, AIMonthLedger.month == now().strftime('%Y-%m')))
    if ledger and ledger.spent_units + ledger.reserved_units > units(limit):
        raise HTTPException(409, 'Лимит ниже уже потраченного в этом месяце')
    if row is None:
        db.add(AIBudget(tenant_id=tenant, scope=scope, scope_key=key, monthly_limit=limit, monthly_limit_units=units(limit), version=1))
    else:
        row.monthly_limit, row.monthly_limit_units, row.version = limit, units(limit), row.version + 1


@router.put('/settings')
def configure(body: SettingsInput, user=Depends(configure_admin), db=Depends(db_session)):
    tenant = user['tenant_id']
    if body.enabled and (problems := service.setup_problems()):
        raise HTTPException(409, ' '.join(problems))
    row = service.route_row(db, tenant)
    values = {'provider': service.provider(), 'model': service.model(), 'region': 'foreign', 'enabled': body.enabled,
        'timeout_seconds': service.ROUTE_TIMEOUT, 'retries': 0}
    if row is None:
        if body.route_version != 0: raise HTTPException(409, 'Настройки изменились, обновите страницу')
        db.add(AIRouteConfig(tenant_id=tenant, task_code=service.TASK, data_class=service.DATA_CLASS, version=1, **values))
    else:
        changed = db.execute(update(AIRouteConfig).where(AIRouteConfig.id == row.id, AIRouteConfig.tenant_id == tenant,
            AIRouteConfig.version == body.route_version).values(**values, version=body.route_version + 1),
            execution_options={'synchronize_session': False})
        if not changed.rowcount: raise HTTPException(409, 'Настройки изменились, обновите страницу')
    set_budget(db, tenant, 'task', service.TASK, body.monthly_limit)
    set_budget(db, tenant, 'user', user_key(user['id']), body.monthly_limit)
    # The organisation budget is shared by every AI task; create it only when missing.
    set_budget(db, tenant, 'tenant', '*', body.monthly_limit, create_only=True)
    log(db, user, 'assistant.configured', {'enabled': body.enabled, 'monthly_limit': str(body.monthly_limit), 'model': values['model']})
    db.commit()
    return status_data(db, user)


def own_conversation(db, user, identity):
    row = db.scalar(select(AssistantConversation).where(AssistantConversation.tenant_id == user['tenant_id'],
        AssistantConversation.id == identity, AssistantConversation.owner_id == user['id']))
    if row is None: raise HTTPException(404, 'Разговор не найден')
    return row


def message_data(row):
    return {'id': row.id, 'role': row.role, 'text': row.text, 'sources': row.sources or [], 'rating': row.rating, 'created_at': row.created_at}


def messages(db, tenant, conversation_id):
    return db.scalars(select(AssistantMessage).where(AssistantMessage.tenant_id == tenant,
        AssistantMessage.conversation_id == conversation_id).order_by(AssistantMessage.created_at, AssistantMessage.role.desc())).all()


@router.get('/conversations')
def conversations(response: Response, user=Depends(admin), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    service.purge(db, user['tenant_id']); db.commit()
    rows = db.scalars(select(AssistantConversation).where(AssistantConversation.tenant_id == user['tenant_id'],
        AssistantConversation.owner_id == user['id']).order_by(AssistantConversation.updated_at.desc()).limit(50))
    return {'retention_days': service.RETENTION_DAYS, 'items': [{'id': row.id, 'title': row.title, 'updated_at': row.updated_at} for row in rows]}


@router.get('/conversations/{conversation_id}')
def conversation(conversation_id: str, response: Response, user=Depends(admin), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    row = own_conversation(db, user, conversation_id)
    return {'id': row.id, 'title': row.title, 'messages': [message_data(item) for item in messages(db, user['tenant_id'], row.id)]}


@router.delete('/conversations/{conversation_id}')
def remove(conversation_id: str, user=Depends(admin), db=Depends(db_session)):
    row = own_conversation(db, user, conversation_id)
    db.execute(delete(AssistantMessage).where(AssistantMessage.tenant_id == user['tenant_id'], AssistantMessage.conversation_id == row.id))
    db.delete(row)
    log(db, user, 'assistant.conversation_deleted', {'conversation_id': conversation_id})
    db.commit()
    return {'deleted': True}


class RatingInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    rating: Literal[1, -1] | None


@router.put('/messages/{message_id}/rating')
def rate(message_id: str, body: RatingInput, user=Depends(admin), db=Depends(db_session)):
    row = db.scalar(select(AssistantMessage).where(AssistantMessage.tenant_id == user['tenant_id'], AssistantMessage.id == message_id,
        AssistantMessage.role == 'assistant'))
    if row is None: raise HTTPException(404, 'Ответ не найден')
    own_conversation(db, user, row.conversation_id)
    row.rating = body.rating
    log(db, user, 'assistant.rated', {'message_id': message_id, 'rating': body.rating})
    db.commit()
    return message_data(row)


class AskInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    conversation_id: str | None = Field(default=None, max_length=64)
    question: str = Field(min_length=2, max_length=2000)
    page: str | None = Field(default=None, pattern=r'^/[\w\-/.]{0,199}$')
    idempotency_key: str = Field(min_length=8, max_length=120)
    # The page asks in the background and polls /assistant/answers/{call_id}, so no request waits for Codex.
    background: bool = False


def pending(response, call_id):
    response.status_code = 202
    return {'call_id': call_id, 'status': 'pending'}


@router.post('/ask')
async def ask(body: AskInput, request: Request, response: Response, user=Depends(admin), db=Depends(db_session)):
    tenant = user['tenant_id']
    service.purge(db, tenant); db.commit()
    question = service.scrub(body.question.strip())
    if len(question) < 2: raise HTTPException(422, 'Введите вопрос')
    conversation = own_conversation(db, user, body.conversation_id) if body.conversation_id else None
    config, problems = service.readiness(db, tenant)
    if problems: raise HTTPException(409, ' '.join(problems))
    try: service.permit(config)
    except (PermissionError, ValueError): raise HTTPException(409, 'Маршрут помощника не разрешён политикой') from None
    if service.asked_last_hour(db, user) >= service.HOURLY_QUESTIONS:
        raise HTTPException(429, f'Не больше {service.HOURLY_QUESTIONS} вопросов в час. Повторите позже.')
    price = service.prices()
    gateway = GatewayRequest(task_code=service.TASK, data_class=service.DATA_CLASS, operation='chat',
        prompt_version=service.PROMPT_VERSION, input_text=question, estimated_cost=service.estimate(price),
        idempotency_key=body.idempotency_key)
    call, fresh = reserve(db, user, gateway, config, service.SCHEMA_HASH,
        digest({'tenant': tenant, 'user': user_key(user['id']), 'key': body.idempotency_key}))
    if not fresh:
        db.rollback()
        done = db.scalar(select(AssistantMessage).where(AssistantMessage.tenant_id == tenant, AssistantMessage.call_id == call.id))
        if done is None:
            if body.background: return pending(response, call.id)
            raise HTTPException(409, 'Этот вопрос уже отправлен; ответ ещё готовится или не получен')
        own_conversation(db, user, done.conversation_id)
        return {'conversation_id': done.conversation_id, 'message': message_data(done)}
    db.commit()
    call_id = call.id
    history = [] if conversation is None else [(row.role, row.text) for row in messages(db, tenant, conversation.id)][-service.HISTORY_MESSAGES:]
    sections = service.help_sections(readable_rows(db, user))
    db.commit()  # No transaction stays open while the model and the internal reads run.
    headers = {key: value for key in ('cookie', 'authorization') if (value := request.headers.get(key))}
    # The person's own headers stay in memory for the data reads of this one answer and are never stored.
    work = finish(request.app, user, call_id, conversation.id if conversation else None, question, body.page, history, sections, price, headers)
    if not body.background: return await work
    task = asyncio.create_task(work)
    tasks = request.app.state.__dict__.setdefault('assistant_answers', set())
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    task.add_done_callback(lambda t: t.cancelled() or not t.exception() or isinstance(t.exception(), HTTPException)
                           or logger.error('assistant answer failed: %s', type(t.exception()).__name__))
    return pending(response, call_id)


async def finish(app, user, call_id, conversation_id, question, page, history, sections, price, headers):
    """Ask the model and store the exchange. Failures are settled on the AI call, where the poll reads them."""
    started = time.monotonic()
    text, trace, spent_in, spent_out, outcome, failure = await service.answer(question, history, page, sections, price, app, headers)
    latency, spent = int((time.monotonic() - started) * 1000), service.cost(price, spent_in, spent_out)
    with Session(app.state.engine) as db:
        return store(db, user, call_id, conversation_id, question, page, sections, text, trace, spent_in, spent_out, outcome, failure, latency, spent)


def store(db, user, call_id, conversation_id, question, page, sections, text, trace, spent_in, spent_out, outcome, failure, latency, spent):
    tenant = user['tenant_id']
    if outcome == 'uncertain':
        row = service.call_row(db, tenant, call_id)
        row.status, row.failure_code, row.tokens, row.attempts, row.latency_ms = 'uncertain', 'billing_uncertain', spent_in + spent_out, 1, latency
        row.incurred_cost, row.incurred_cost_units = spent, units(spent)
        log(db, user, 'assistant.failed', {'call_id': call_id, 'failure': failure})
        db.commit()
        raise HTTPException(504, service.FAILURES[failure])
    settle(db, tenant, call_id, spent, outcome, spent_in + spent_out, 1, latency, failure)
    if outcome != 'completed':
        log(db, user, 'assistant.failed', {'call_id': call_id, 'failure': failure})
        db.commit()
        raise HTTPException(502, service.FAILURES.get(failure, 'Не удалось получить ответ ИИ.'))
    if conversation_id is None:
        conversation = AssistantConversation(tenant_id=tenant, owner_id=user['id'], title=question[:80])
        db.add(conversation); db.flush()
    else:
        conversation = own_conversation(db, user, conversation_id)
        conversation.updated_at = now()
    db.add(AssistantMessage(tenant_id=tenant, conversation_id=conversation.id, role='user', text=question, page=page, sources=[]))
    reply = AssistantMessage(tenant_id=tenant, conversation_id=conversation.id, role='assistant', text=text, page=page,
        sources=trace.sources(sections), call_id=call_id)
    db.add(reply)
    log(db, user, 'assistant.answered', {'call_id': call_id, 'conversation_id': conversation.id, 'help': trace.help,
        'data': trace.data, 'tokens': spent_in + spent_out, 'cost': str(spent)})
    db.commit()
    return {'conversation_id': conversation.id, 'message': message_data(reply)}


@router.get('/answers/{call_id}')
def answer_status(call_id: str, response: Response, user=Depends(admin), db=Depends(db_session)):
    """A background answer: pending, done with the stored reply, or failed with the reason."""
    response.headers['Cache-Control'] = 'no-store'
    tenant = user['tenant_id']
    done = db.scalar(select(AssistantMessage).where(AssistantMessage.tenant_id == tenant, AssistantMessage.call_id == call_id))
    if done is not None:
        own_conversation(db, user, done.conversation_id)
        return {'status': 'done', 'conversation_id': done.conversation_id, 'message': message_data(done)}
    call = service.call_row(db, tenant, call_id)
    if call is None or call.task_code != service.TASK or call.user_key != user_key(user['id']): raise HTTPException(404, 'Вопрос не найден')
    if call.status == 'reserved':
        created = call.created_at if call.created_at.tzinfo else call.created_at.replace(tzinfo=timezone.utc)  # SQLite drops the zone
        if now() - created < LOST_AFTER: return {'status': 'pending'}
        return {'status': 'failed', 'error': 'Ответ не получен: сервер перезапускался. Задайте вопрос ещё раз.'}
    return {'status': 'failed', 'error': service.FAILURES.get(call.failure_code or '', 'Не удалось получить ответ ИИ.')}
