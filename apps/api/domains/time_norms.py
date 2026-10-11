"""Current planning estimates, deliberately separate from SLA and measured work."""
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..norm_models import TaskTimeNorm
from ..security import db_session, require
from ..services.audit import log
from .task_types import CATALOG, visible

router = APIRouter(prefix='/time-norms', tags=['time-norms'])


class Settings(BaseModel):
    version: int = Field(ge=0, strict=True)
    minutes: Decimal = Field(gt=0, le=100000, max_digits=10, decimal_places=2)
    source_note: str = Field(min_length=3, max_length=1000)
    enabled: bool = Field(default=True, strict=True)

    @field_validator('source_note')
    @classmethod
    def clean(cls, value):
        value = value.strip()
        if len(value) < 3:
            raise ValueError('Укажите источник или основание норматива')
        return value


def presentation(row):
    return {'code': row.code, 'version': row.version, 'minutes': format(row.minutes, '.2f'),
            'source_note': row.source_note, 'enabled': row.enabled}


def planning(tasks, norms):
    active = [task for task in tasks if task.status in {'open', 'in_progress', 'waiting'}]
    estimates = [norms.get(task.type_code or task.source) for task in active]
    known = [norm for norm in estimates if norm is not None and norm.enabled]
    total = sum((norm.minutes for norm in known), Decimal('0'))
    return {'planned_minutes': format(total, '.2f'), 'tasks_with_norm': len(known),
            'tasks_without_norm': len(active)-len(known), 'basis': 'current_configured_norms',
            'scope': 'active_visible_tasks', 'saved_labour_hours': None}


@router.get('')
def list_norms(response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    specs = [spec for spec in CATALOG.values() if visible(user, spec)]
    rows = {row.code: row for row in db.scalars(select(TaskTimeNorm).where(
        TaskTimeNorm.tenant_id == user['tenant_id']))}
    response.headers['Cache-Control'] = 'no-store'
    return {'rows': [{**spec, 'norm': presentation(rows[spec['code']]) if spec['code'] in rows else None}
                     for spec in specs], 'basis': 'current_configured_norms',
            'changes_task_deadlines': False, 'measured_savings_available': False}


@router.put('/{code}')
def save_norm(code: str, body: Settings, response: Response,
              user=Depends(require('team.write')), db=Depends(db_session)):
    if code not in CATALOG:
        raise HTTPException(404, 'Тип задачи не найден')
    row = db.scalar(select(TaskTimeNorm).where(TaskTimeNorm.tenant_id == user['tenant_id'],
                                              TaskTimeNorm.code == code))
    values = body.model_dump(exclude={'version'})
    if row is None:
        if body.version != 0:
            raise HTTPException(409, 'Норматив изменился; обновите страницу')
        row = TaskTimeNorm(tenant_id=user['tenant_id'], code=code, version=1, **values)
        db.add(row)
    else:
        result = db.execute(update(TaskTimeNorm).where(TaskTimeNorm.id == row.id,
            TaskTimeNorm.tenant_id == user['tenant_id'], TaskTimeNorm.version == body.version
        ).values(**values, version=body.version+1), execution_options={'synchronize_session': False})
        if not result.rowcount:
            raise HTTPException(409, 'Норматив изменился; обновите страницу')
    log(db, user, 'task_time_norm.updated', {'code': code, 'version': body.version+1,
        'minutes': str(body.minutes), 'source_note': body.source_note, 'enabled': body.enabled})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Норматив уже создан; обновите страницу')
    db.refresh(row)
    response.headers['Cache-Control'] = 'no-store'
    return presentation(row)
