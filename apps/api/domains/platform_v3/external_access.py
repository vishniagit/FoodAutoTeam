"""Management of delegated read access, webhooks and personal push devices."""
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from ...external_access_models import ReadToken, Webhook, WebhookAttempt, WebhookDelivery
from ...models import now
from ...security import actor, db_session, require
from ...services import external_exports, external_push as push, external_tokens as tokens, external_webhooks as hooks
from ...services.audit import log

router = APIRouter(tags=['external-access'])
manage = require('team.write')
personal = require('notifications.read')
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Dataset = Literal['sales', 'stock', 'pnl', 'tasks', 'table', 'report']

EXPORT_CREDENTIAL = {'parameters': [{
    'name': 'token', 'in': 'query', 'required': False,
    'description': 'API-токен только для чтения. Используйте в IMPORTDATA; для других клиентов доступен заголовок.',
    'schema': {'type': 'string'},
}]}



class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class TokenInput(Input):
    name: Name
    scopes: list[tokens.Scope] = Field(min_length=1, max_length=len(tokens.SCOPES))
    days: int = Field(default=90, ge=1, le=365, strict=True)

    @field_validator('scopes')
    @classmethod
    def unique(cls, value):
        if len(set(value)) != len(value):
            raise ValueError('Разделы не должны повторяться')
        return value


class TokenInfo(BaseModel):
    id: str
    name: str
    prefix: str
    scopes: list[tokens.Scope]
    expires_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class TokenIssued(TokenInfo):
    token: str


class EnabledInput(Input):
    enabled: bool = Field(strict=True)


class HookInput(EnabledInput):
    name: Name
    url: str = Field(min_length=1, max_length=2048)
    events: list[hooks.Event] = Field(min_length=1, max_length=8)

    @field_validator('events')
    @classmethod
    def unique(cls, value):
        if len(set(value)) != len(value):
            raise ValueError('События не должны повторяться')
        return value


class HookInfo(BaseModel):
    id: str
    name: str
    url: str
    enabled: bool
    events: list[hooks.Event]
    failures: int
    created_at: datetime


class HookIssued(HookInfo):
    secret: str


class AttemptInfo(BaseModel):
    status: str
    code: int | None
    error: str | None
    created_at: datetime


class DeliveryInfo(BaseModel):
    id: str
    webhook_id: str
    event: str
    status: Literal['pending', 'retry', 'failed', 'delivered']
    attempts: int
    code: int | None
    error: str | None
    created_at: datetime
    last_at: datetime | None
    next_at: datetime
    history: list[AttemptInfo] = Field(default_factory=list)


class DeviceInput(Input):
    endpoint: str = Field(min_length=1, max_length=2048)
    p256dh: str = Field(min_length=1, max_length=100)
    auth: str = Field(min_length=1, max_length=32)


class DeviceInfo(BaseModel):
    id: str
    endpoint_hash: str
    user_agent: str
    created_at: datetime
    last_delivered_at: datetime | None


class PushStatus(BaseModel):
    available: bool
    public_key: str | None
    quiet_enabled: bool
    quiet_start: int
    quiet_end: int
    devices: list[DeviceInfo]


@router.get('/settings/api-tokens', response_model=list[TokenInfo])
def list_tokens(user=Depends(manage), db=Depends(db_session)):
    return [tokens.view(row) for row in db.scalars(hooks.scoped(ReadToken, user).order_by(ReadToken.created_at.desc()))]


@router.post('/settings/api-tokens', response_model=TokenIssued, status_code=201)
def issue_token(body: TokenInput, user=Depends(manage), db=Depends(db_session)):
    return tokens.issue(db, user, body.name, body.scopes, body.days)


@router.delete('/settings/api-tokens/{identity}', response_model=TokenInfo)
def revoke_token(identity: str, user=Depends(manage), db=Depends(db_session)):
    row = db.scalar(hooks.scoped(ReadToken, user).where(ReadToken.id == identity).with_for_update())
    if row is None:
        raise HTTPException(404, 'API-токен не найден')
    if row.revoked_at is None:
        row.revoked_at = now()
        log(db, user, 'api_token.revoked', {'id': row.id})
    data = tokens.view(row)
    db.commit()
    return data


@router.head('/export/{dataset}.csv', response_class=Response, openapi_extra=EXPORT_CREDENTIAL)
@router.get('/export/{dataset}.csv', response_class=Response, openapi_extra=EXPORT_CREDENTIAL, responses={200: {'content': {'text/csv': {'schema': {'type': 'string'}}}}})
def export_csv(dataset: Dataset, request: Request, period: str = Query('30d', max_length=32),
               provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all', months: str | None = Query(None, max_length=95),
               id: str | None = Query(None, max_length=128), user=Depends(actor), db=Depends(db_session)):
    return external_exports.render(db, user, dataset, 'csv', period=period, provider=provider,
                                   months=months, identity=id, head=request.method == 'HEAD')


@router.head('/export/{dataset}.json', response_class=Response, openapi_extra=EXPORT_CREDENTIAL)
@router.get('/export/{dataset}.json', response_class=Response, openapi_extra=EXPORT_CREDENTIAL, responses={200: {'content': {'application/json': {'schema': {
    'type': 'object', 'required': ['columns', 'rows', 'reason'], 'properties': {
        'columns': {'type': 'array', 'items': {'type': 'string'}},
        'rows': {'type': 'array', 'items': {'type': 'array', 'items': {}}},
        'reason': {'type': ['string', 'null']},
    },
}}}}})
def export_json(dataset: Dataset, request: Request, period: str = Query('30d', max_length=32),
                provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all', months: str | None = Query(None, max_length=95),
                id: str | None = Query(None, max_length=128), user=Depends(actor), db=Depends(db_session)):
    return external_exports.render(db, user, dataset, 'json', period=period, provider=provider,
                                   months=months, identity=id, head=request.method == 'HEAD')


@router.get('/settings/webhooks', response_model=list[HookInfo])
def list_webhooks(user=Depends(manage), db=Depends(db_session)):
    return [hooks.view(row) for row in db.scalars(hooks.scoped(Webhook, user).order_by(Webhook.created_at.desc()))]


@router.post('/settings/webhooks', response_model=HookIssued, status_code=201)
def create_hook(body: HookInput, user=Depends(manage), db=Depends(db_session)):
    return hooks.create(db, user, body.name, body.url, body.events, body.enabled)


@router.patch('/settings/webhooks/{identity}', response_model=HookInfo)
def set_hook(identity: str, body: EnabledInput, user=Depends(manage), db=Depends(db_session)):
    return hooks.set_enabled(db, user, identity, body.enabled)


@router.post('/settings/webhooks/{identity}/test', response_model=DeliveryInfo, status_code=202)
def test_hook(identity: str, user=Depends(manage), db=Depends(db_session)):
    return hooks.test_event(db, user, identity)


@router.post('/settings/webhooks/{identity}/deliveries/{delivery_id}/retry', response_model=DeliveryInfo, status_code=202)
def retry_hook(identity: str, delivery_id: str, user=Depends(manage), db=Depends(db_session)):
    return hooks.retry(db, user, identity, delivery_id)


@router.get('/settings/webhooks/{identity}/deliveries', response_model=list[DeliveryInfo])
def webhook_deliveries(identity: str, user=Depends(manage), db=Depends(db_session)):
    from datetime import timedelta

    if not db.scalar(hooks.scoped(Webhook, user).where(Webhook.id == identity)):
        raise HTTPException(404, 'Вебхук не найден')
    cutoff = now() - timedelta(days=30)
    deliveries = db.scalars(hooks.scoped(WebhookDelivery, user).where(
        WebhookDelivery.webhook_id == identity, WebhookDelivery.created_at >= cutoff)
        .order_by(WebhookDelivery.created_at.desc(), WebhookDelivery.id).limit(30)).all()
    history = db.scalars(hooks.scoped(WebhookAttempt, user).where(
        WebhookAttempt.webhook_id == identity, WebhookAttempt.created_at >= cutoff,
        WebhookAttempt.delivery_id.in_([row.id for row in deliveries]))
        .order_by(WebhookAttempt.created_at.desc(), WebhookAttempt.id).limit(600))
    attempts = {}
    for attempt in history:
        attempts.setdefault(attempt.delivery_id, []).append({
            'status': attempt.status, 'code': attempt.code, 'error': attempt.error,
            'created_at': tokens.utc(attempt.created_at),
        })
    return [hooks.delivery_view(row) | {'history': attempts.get(row.id, [])} for row in deliveries]


@router.get('/settings/push', response_model=PushStatus)
def push_status(user=Depends(personal), db=Depends(db_session)):
    return push.status(db, user)


@router.put('/settings/push/quiet', response_model=PushStatus)
def set_push_quiet(body: EnabledInput, user=Depends(personal), db=Depends(db_session)):
    return push.set_quiet(db, user, body.enabled)


@router.post('/settings/push/devices', response_model=DeviceInfo, status_code=201)
def add_device(body: DeviceInput, request: Request, user=Depends(personal), db=Depends(db_session)):
    return push.subscribe(db, user, body.endpoint, body.p256dh, body.auth, request.headers.get('user-agent', '')[:400])


@router.delete('/settings/push/devices/{identity}', status_code=204)
def remove_device(identity: str, user=Depends(personal), db=Depends(db_session)):
    push.unsubscribe(db, user, identity)
    return Response(status_code=204)
