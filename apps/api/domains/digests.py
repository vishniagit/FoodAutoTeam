"""Team role schedules and protected internal deliveries; no external transport."""
from ..security import effective_roles
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..digest_models import DigestDelivery, DigestSchedule
from ..models import now
from ..security import db_session, permissions, require, ROLES
from ..services.audit import log
from ..services import digests as service

router = APIRouter(prefix='/team-digests', tags=['team-digests'])


class PolicyInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: StrictInt = Field(ge=0)
    enabled: StrictBool = False
    daily_enabled: StrictBool = False
    weekly_enabled: StrictBool = False
    timezone: Literal['UTC', 'Europe/Moscow'] = 'Europe/Moscow'
    daily_minute: StrictInt = Field(default=540, ge=0, le=1439)
    daily_weekdays: list[StrictInt] = Field(default_factory=lambda: [0, 1, 2, 3, 4], min_length=1, max_length=7)
    weekly_weekday: StrictInt = Field(default=0, ge=0, le=6)
    weekly_minute: StrictInt = Field(default=540, ge=0, le=1439)

    @field_validator('daily_weekdays')
    @classmethod
    def weekdays(cls, values):
        if len(set(values)) != len(values) or any(not 0 <= value <= 6 for value in values):
            raise ValueError('Choose distinct weekdays from 0 to 6')
        return sorted(values)


class RunInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: StrictInt = Field(ge=1)


def check_role(role):
    if role not in ROLES:
        raise HTTPException(422, 'Unknown role')


def data(row):
    return {'role_name': ROLES[row.role], **{key: getattr(row, key) for key in ('id', 'role', 'enabled', 'daily_enabled', 'weekly_enabled', 'timezone', 'daily_minute', 'weekly_weekday', 'weekly_minute', 'version')},
            'daily_weekdays': [day for day in range(7) if row.daily_weekdays_mask & (1 << day)]}


@router.get('/policies')
def policies(response: Response, user=Depends(require('notifications.read')), db=Depends(db_session)):
    query = select(DigestSchedule).where(DigestSchedule.tenant_id == user['tenant_id'])
    configure = 'automation.write' in permissions(user)
    if not configure:
        query = query.where(DigestSchedule.role.in_(effective_roles(user)))
    response.headers['Cache-Control'] = 'no-store'
    configured = {row.role: row for row in db.scalars(query.order_by(DigestSchedule.role).limit(10))}
    selected_roles = sorted(ROLES if configure else effective_roles(user) & set(ROLES))
    items = [data(configured[role]) if role in configured else {**PolicyInput(version=0).model_dump(), 'id': None, 'role': role, 'role_name': ROLES[role]} for role in selected_roles]
    return {'items': items,
            'can_configure': configure, 'defaults': PolicyInput(version=0).model_dump(),
            'limitations': {'role_shared': True, 'external_messages': False, 'personal_quiet_hours_applied': False}}


@router.put('/policies/{role}')
def configure(role: str, body: PolicyInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    check_role(role)
    row = db.scalar(select(DigestSchedule).where(DigestSchedule.tenant_id == user['tenant_id'], DigestSchedule.role == role).with_for_update())
    if (row.version if row else 0) != body.version:
        raise HTTPException(409, 'Digest schedule changed; refresh the policy')
    values = body.model_dump(exclude={'version', 'daily_weekdays'})
    values['daily_weekdays_mask'] = sum(1 << day for day in body.daily_weekdays)
    if row:
        result = db.execute(update(DigestSchedule).where(DigestSchedule.id == row.id,
            DigestSchedule.tenant_id == user['tenant_id'], DigestSchedule.version == body.version)
            .values(**values, version=body.version+1))
        if result.rowcount != 1:
            raise HTTPException(409, 'Digest schedule changed; refresh the policy')
    else:
        row = DigestSchedule(tenant_id=user['tenant_id'], role=role, version=1, **values)
        db.add(row)
    try:
        db.flush()
        log(db, user, 'digest.schedule_configured', {'policy_id': row.id, 'role': role, 'version': row.version})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Digest schedule is being configured; refresh the policy') from None
    db.refresh(row)
    return data(row)


@router.get('/preview/{role}')
def preview(role: str, response: Response, user=Depends(require('automation.write')), db=Depends(db_session)):
    check_role(role)
    row = db.scalar(select(DigestSchedule).where(DigestSchedule.tenant_id == user['tenant_id'], DigestSchedule.role == role))
    response.headers['Cache-Control'] = 'no-store'
    return {'policy': data(row) if row else None, 'due_windows': [{'frequency': frequency, 'window_key': key,
        'period_start': start.isoformat(), 'period_end': end.isoformat()} for frequency, key, start, end in service.windows(row, now())] if row else [],
        'external_messages': False}


@router.post('/run/{role}')
def run(role: str, body: RunInput, user=Depends(require('automation.write')), db=Depends(db_session)):
    check_role(role)
    result = service.scan_role(db, user['tenant_id'], role, expected_version=body.version)
    db.commit()
    return {**result, 'external_messages': False}


@router.get('/deliveries')
def deliveries(response: Response, limit: int = Query(25, ge=1, le=100), user=Depends(require('notifications.read')), db=Depends(db_session)):
    query = select(DigestDelivery).where(DigestDelivery.tenant_id == user['tenant_id'])
    if 'admin' not in effective_roles(user):
        query = query.where(DigestDelivery.role.in_(effective_roles(user)))
    response.headers['Cache-Control'] = 'no-store'
    return {'items': [service.delivery_data(row, user) for row in db.scalars(query.order_by(DigestDelivery.as_of.desc(), DigestDelivery.id.desc()).limit(limit))], 'limit': limit}
