"""Tenant-scoped manual expense journal, with CAS and append-only audit."""
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from ..models import now
from ..opex_models import OpexEntry as Entry
from ..security import db_session, require
from ..services.audit import log
from ..services.operations import claim
from ..services import opex
from ..services.workspace_v2 import period

router = APIRouter(prefix='/v2/finance/opex', tags=['finance'])
STALE = 'Запись изменили — обновите'


class Fields(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    day: date
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    category: str = Field(min_length=1, max_length=60)
    note: str = Field(default='', max_length=500)


class Create(Fields):
    # A stable client UUID makes an uncertain POST safe to retry.
    id: UUID | None = None


class Patch(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    version: int = Field(ge=1, strict=True)
    day: date | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    note: str | None = Field(default=None, max_length=500)

    @field_validator('day', 'amount', 'category', 'note')
    @classmethod
    def not_null(cls, value):
        if value is None:
            raise ValueError('Поле не может быть пустым')
        return value


def active(db, user, identity):
    row = db.scalar(select(Entry).where(Entry.tenant_id == user['tenant_id'], Entry.id == identity,
                                        Entry.deleted_at.is_(None)).with_for_update())
    if row is None:
        raise HTTPException(404, 'Расход не найден')
    if row.kind == 'salary':
        from ..services.cash_ledger import payroll_required
        payroll_required(db, user)
    if row.kind != 'opex' or row.source_key or row.category_code or row.period is not None or row.account != 'manual':
        raise HTTPException(422, 'Откройте операцию в журнале движения денег')
    return row


def retry(row, user, values):
    if row.tenant_id != user['tenant_id']:
        raise HTTPException(404, 'Расход не найден')
    if row.deleted_at or row.version != 1 or any(getattr(row, key) != value for key, value in values.items()):
        raise HTTPException(409, STALE)
    return opex.entry_dict(row)


@router.get('')
def journal(since: date | None = None, until: date | None = None, offset: int = Query(0, ge=0),
            user=Depends(require('finance.read')), db=Depends(db_session)):
    start, end = period(since, until)
    count, total = opex.totals(db, user['tenant_id'], start, end)
    rows = list(db.scalars(select(Entry).where(*opex.period_filter(user['tenant_id'], start, end))
                          .order_by(Entry.day.desc(), Entry.created_at.desc(), Entry.id.desc()).offset(offset).limit(101)))
    categories = [{'category': category, 'amount': opex.money(amount), 'count': number}
                  for category, amount, number in db.execute(select(Entry.category, func.sum(Entry.amount), func.count(Entry.id))
                  .where(*opex.period_filter(user['tenant_id'], start, end)).group_by(Entry.category)
                  .order_by(func.sum(Entry.amount).desc(), Entry.category))]
    suggestions = list(db.scalars(select(Entry.category).where(Entry.tenant_id == user['tenant_id'],
                                Entry.deleted_at.is_(None), Entry.kind == 'opex').distinct().order_by(Entry.category).limit(100)))
    return {'since': str(start), 'until': str(end), 'items': [opex.entry_dict(row) for row in rows[:100]],
            'count': count, 'total': opex.money(total), 'categories': categories, 'suggestions': suggestions,
            'months': (end.year-start.year)*12+end.month-start.month+1,
            'monthly_average': opex.money(total / ((end.year-start.year)*12+end.month-start.month+1)),
            'pagination': {'offset': offset, 'limit': 100, 'total': count, 'has_more': len(rows) > 100}}


@router.post('')
def create(body: Create, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ..services.cash_import import classify
    code, kind = classify(body.category)
    if kind not in {'opex', 'unclassified'} or code == 'ads':
        raise HTTPException(422, 'Эту статью вносите в журнале движения денег с назначением операции')
    values = body.model_dump(exclude={'id'})
    identity = str(body.id or uuid4())
    existing = db.get(Entry, identity)
    if existing is not None:
        return retry(existing, user, values)
    row = Entry(id=identity, tenant_id=user['tenant_id'], created_by=user['id'], **values)
    db.add(row)
    try:
        db.flush()
        log(db, user, 'opex.created', {'after': opex.entry_dict(row)})
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.get(Entry, identity)
        if existing is None:
            raise HTTPException(409, 'Не удалось сохранить расход — обновите') from None
        return retry(existing, user, values)
    return opex.entry_dict(row)


@router.patch('/{identity}')
def edit(identity: str, body: Patch, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ..services.cash_import import classify
    code, kind = classify(body.category) if body.category else ('', 'unclassified')
    if kind not in {'opex', 'unclassified'} or code == 'ads':
        raise HTTPException(422, 'Эту статью вносите в журнале движения денег с назначением операции')
    row = active(db, user, identity)
    from ..services.expense_requests import assert_cash_editable
    assert_cash_editable(db,user['tenant_id'],identity)
    if row.version != body.version:
        raise HTTPException(409, STALE)
    before = opex.entry_dict(row)
    claim(db, row, body.version)
    for key, value in body.model_dump(exclude={'version'}, exclude_unset=True).items():
        setattr(row, key, value)
    db.flush()
    log(db, user, 'opex.updated', {'before': before, 'after': opex.entry_dict(row)})
    db.commit()
    return opex.entry_dict(row)


@router.delete('/{identity}')
def delete(identity: str, version: int = Query(ge=1), user=Depends(require('finance.write')), db=Depends(db_session)):
    row = active(db, user, identity)
    from ..services.expense_requests import assert_cash_editable
    assert_cash_editable(db,user['tenant_id'],identity)
    if row.version != version:
        raise HTTPException(409, STALE)
    before = opex.entry_dict(row)
    claim(db, row, version)
    row.deleted_at = now()
    db.flush()
    log(db, user, 'opex.deleted', {'before': before, 'after': opex.entry_dict(row)})
    db.commit()
    return {'id': row.id, 'version': row.version, 'deleted': True}
