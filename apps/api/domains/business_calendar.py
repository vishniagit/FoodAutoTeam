"""Manually maintained team calendar; never rewrites existing task deadlines."""
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..calendar_models import BusinessCalendar
from ..security import db_session, require
from ..services.audit import log

router = APIRouter(prefix='/business-calendar', tags=['business-calendar'])


class DayOverride(BaseModel):
    date: date
    working: bool
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode='after')
    def clean(self):
        self.reason = self.reason.strip()
        if not self.reason:
            raise ValueError('Укажите причину исключения')
        return self


class CalendarSettings(BaseModel):
    version: int = Field(ge=0)
    timezone: Literal['UTC', 'Europe/Moscow'] = 'Europe/Moscow'
    workweek: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4], min_length=1, max_length=7)
    start_minute: int = Field(default=540, ge=0, le=1439)
    end_minute: int = Field(default=1080, ge=1, le=1440)
    overrides: list[DayOverride] = Field(default_factory=list, max_length=366)

    @model_validator(mode='after')
    def valid(self):
        if any(day < 0 or day > 6 for day in self.workweek) or len(set(self.workweek)) != len(self.workweek):
            raise ValueError('Рабочие дни: уникальные числа 0–6 (понедельник–воскресенье)')
        if self.end_minute <= self.start_minute:
            raise ValueError('Окончание рабочего дня должно быть позже начала; ночные смены не поддерживаются')
        if len({day.date for day in self.overrides}) != len(self.overrides):
            raise ValueError('Повторяющаяся дата исключения')
        self.workweek.sort()
        self.overrides.sort(key=lambda day: day.date)
        return self


class Preview(BaseModel):
    start_at: datetime
    work_minutes: int = Field(ge=1, le=100000, strict=True)

    @model_validator(mode='after')
    def aware(self):
        if self.start_at.tzinfo is None or self.start_at.utcoffset() is None:
            raise ValueError('Начало должно содержать часовой пояс')
        if not 2000 <= self.start_at.year <= 2100:
            raise ValueError('Поддерживается начало в 2000–2100 годах')
        return self


def calendar_for(db, tenant_id):
    row = db.scalar(select(BusinessCalendar).where(BusinessCalendar.tenant_id == tenant_id))
    return presentation(row)


def presentation(row):
    if row is None:
        from ..services.calendar_presets import russian_overrides
        return CalendarSettings(version=0, overrides=russian_overrides()).model_dump(mode='json')
    return {key: getattr(row, key) for key in CalendarSettings.model_fields}


def calculate_deadline(config: dict, start_at: datetime, work_minutes: int, horizon_days: int = 366):
    """Return a UTC deadline using saved local work intervals and date overrides.

    Weekdays use Python's Monday=0. End is exclusive for starting work but is a
    valid deadline. No timezone database or public holiday feed is implied.
    """
    validated = CalendarSettings(**config)
    Preview(start_at=start_at, work_minutes=work_minutes)
    zone = timezone(timedelta(hours=3)) if validated.timezone == 'Europe/Moscow' else timezone.utc
    local = start_at.astimezone(zone)
    remaining = timedelta(minutes=work_minutes)
    overrides = {day.date: day.working for day in validated.overrides}
    skipped = []
    current_date = local.date()
    for _ in range(horizon_days):
        midnight = datetime.combine(current_date, time(), tzinfo=zone)
        working = overrides.get(current_date, current_date.weekday() in validated.workweek)
        if not working:
            skipped.append(current_date.isoformat())
        else:
            opening = midnight + timedelta(minutes=validated.start_minute)
            closing = midnight + timedelta(minutes=validated.end_minute)
            cursor = max(local, opening)
            available = max(timedelta(), closing - cursor)
            if available and remaining <= available:
                due = (cursor + remaining).astimezone(timezone.utc)
                return {'due_at': due, 'work_minutes': work_minutes,
                        'elapsed_minutes': round((due-start_at.astimezone(timezone.utc)).total_seconds()/60, 6),
                        'skipped_dates': skipped, 'calendar_version': validated.version,
                        'timezone': validated.timezone}
            remaining -= available
        current_date += timedelta(days=1)
        local = datetime.combine(current_date, time(), tzinfo=zone)
    raise ValueError(f'Срок выходит за горизонт {horizon_days} дней; увеличьте рабочий интервал или уменьшите SLA')


@router.get('')
def get_calendar(response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return calendar_for(db, user['tenant_id'])


@router.put('')
def save_calendar(body: CalendarSettings, response: Response,
                  user=Depends(require('team.write')), db=Depends(db_session)):
    row = db.scalar(select(BusinessCalendar).where(BusinessCalendar.tenant_id == user['tenant_id']))
    values = body.model_dump(mode='json', exclude={'version'})
    if row is None:
        if body.version != 0:
            raise HTTPException(409, 'Календарь изменился; обновите страницу')
        row = BusinessCalendar(tenant_id=user['tenant_id'], version=1, **values)
        db.add(row)
    else:
        updated = db.execute(update(BusinessCalendar).where(
            BusinessCalendar.id == row.id, BusinessCalendar.tenant_id == user['tenant_id'],
            BusinessCalendar.version == body.version
        ).values(**values, version=body.version+1), execution_options={'synchronize_session': False})
        if not updated.rowcount:
            raise HTTPException(409, 'Календарь изменился; обновите страницу')
    log(db, user, 'business_calendar.updated', {'version': body.version+1, **values})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Календарь уже создан; обновите страницу')
    db.refresh(row)
    response.headers['Cache-Control'] = 'no-store'
    return presentation(row)


@router.post('/preview')
def preview(body: Preview, response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    try:
        return calculate_deadline(calendar_for(db, user['tenant_id']), body.start_at, body.work_minutes)
    except ValueError as error:
        raise HTTPException(422, str(error))
