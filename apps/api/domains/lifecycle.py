"""An operations centre and explicit configuration of internal checks."""
from typing import Literal
from fastapi import APIRouter, Depends, Response, Query, HTTPException
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..security import db_session, require
from ..models import now
from ..lifecycle_models import LifecyclePolicy
from ..services.discovery_contracts import Strict
from ..services.operations import claim
from ..services.audit import log
from ..services import lifecycle as service

router = APIRouter(prefix='/v2/lifecycle', tags=['lifecycle'])


@router.get('')
def report(response: Response, rule: str | None = Query(None, max_length=30), offset: int = Query(0, ge=0, le=100000),
           limit: int = Query(25, ge=1, le=100), user=Depends(require('tasks.read')), db=Depends(db_session)):
    if rule is not None and rule not in service.CATALOG: raise HTTPException(422, 'Неизвестная проверка')
    response.headers['Cache-Control'] = 'no-store'
    return service.report(db, user, rule, offset, limit)


class Rule(Strict):
    mode: Literal['disabled', 'observe', 'active']
    days: int = Field(0, ge=0, le=365, strict=True)


class Configure(Strict):
    version: int = Field(ge=0, strict=True)
    rules: dict[str, Rule]


@router.put('/policy')
def configure(body: Configure, user=Depends(require('automation.write')), db=Depends(db_session)):
    if set(body.rules) != set(service.defaults()): raise HTTPException(422, 'Передайте полный набор внутренних проверок; сроки партий и документов настраиваются в рабочих блоках')
    if any(value.days for value in body.rules.values()): raise HTTPException(422, 'Пороги сроков регулируются в рабочих блоках партий и документов')
    if db.get_bind().dialect.name == 'sqlite': db.execute(update(LifecyclePolicy).where(False).values(updated_at=LifecyclePolicy.updated_at))
    row = db.scalar(select(LifecyclePolicy).where(LifecyclePolicy.tenant_id == user['tenant_id']).with_for_update())
    if row:
        claim(db, row, body.version)
    else:
        if body.version != 0: raise HTTPException(409, 'Обновите настройки')
        row = LifecyclePolicy(tenant_id=user['tenant_id']); db.add(row)
    row.rules = {key: value.model_dump() for key, value in body.rules.items()}
    row.creator = user['id']; row.actor_roles = user['roles']; row.cursors = {}; row.next_run_at = now()
    try:
        db.flush(); log(db, user, 'lifecycle.configured', {'version': row.version, 'rules': row.rules}); db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Настройки уже созданы, обновите страницу')
    return {'version': row.version}


@router.post('/check')
def check(user=Depends(require('automation.write')), db=Depends(db_session)):
    if db.get_bind().dialect.name == 'sqlite': db.execute(update(LifecyclePolicy).where(False).values(updated_at=LifecyclePolicy.updated_at))
    row = db.scalar(select(LifecyclePolicy).where(LifecyclePolicy.tenant_id == user['tenant_id']).with_for_update().execution_options(populate_existing=True))
    if not row: raise HTTPException(422, 'Сначала сохраните режимы проверок')
    row.last_result = service.run(db, row, now()); row.last_run_at = now()
    log(db, user, 'lifecycle.checked', row.last_result); db.commit()
    return row.last_result
