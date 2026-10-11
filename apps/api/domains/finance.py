"""Versioned import, signed ledger, P&L, cash forecast and reconciliation."""
import hashlib
import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from ..models import SKU, now
from ..workspace_models import CashEntry, FinanceLine, ImportBatch, SourceSnapshot
from ..security import db_session, require
from ..services.audit import log
from ..services.operations import emit, exception_task, money, resolve_task, unit_economics

router = APIRouter(prefix='/ledger', tags=['finance'])
ARTICLES = {'revenue': 'Выручка', 'returns': 'Возвраты', 'commission': 'Комиссия', 'logistics': 'Логистика', 'storage': 'Хранение', 'penalty': 'Штрафы', 'ads': 'Реклама', 'cost': 'Себестоимость на дату продажи', 'compensation': 'Компенсации', 'other': 'Прочее'}


class LedgerRow(BaseModel):
    source_id: str = Field(min_length=1, max_length=100)
    sku_code: str | None = None
    day: date
    article: str = Field(min_length=1, max_length=80)
    amount: Decimal = Field(max_digits=18, decimal_places=2)
    quantity: int = Field(default=0, ge=0)
    reversal: bool = False
    correction_reason: str = Field(default='', max_length=500)

    @model_validator(mode='after')
    def sign(self):
        if self.reversal:
            if not self.correction_reason.strip(): raise ValueError('Для сторно укажите причину корректировки')
            return self
        if self.article in {'returns', 'commission', 'logistics', 'storage', 'penalty', 'ads', 'cost'} and self.amount > 0:
            raise ValueError('Расходы и возвраты должны иметь отрицательный знак')
        if self.article in {'revenue', 'compensation'} and self.amount < 0:
            raise ValueError('Выручка и компенсации должны иметь положительный знак')
        return self


class LedgerImport(BaseModel):
    source_key: str = Field(min_length=1, max_length=120)
    channel: Literal['WB', 'Ozon', '1C', 'manual']
    account: str = Field(min_length=1, max_length=120)
    control_total: Decimal = Field(max_digits=18, decimal_places=2)
    rows: list[LedgerRow] = Field(min_length=1, max_length=10000)

    @model_validator(mode='after')
    def valid(self):
        if len({r.source_id for r in self.rows}) != len(self.rows):
            raise ValueError('Повторяющиеся идентификаторы строк')
        if sum((r.amount for r in self.rows), Decimal(0)) != self.control_total:
            raise ValueError('Контрольная сумма не равна сумме строк; импорт заблокирован')
        return self


@router.post('/import')
def import_report(body: LedgerImport, user=Depends(require('finance.write')), db=Depends(db_session)):
    tenant = user['tenant_id']
    payload = body.model_dump(mode='json')
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    stream = 'finance:' + body.channel + ':' + body.account
    batch = db.scalar(select(ImportBatch).where(ImportBatch.tenant_id == tenant, ImportBatch.stream == stream, ImportBatch.source_key == body.source_key).with_for_update())
    if batch and batch.payload_hash == digest:
        return {'id': batch.id, 'revision': batch.revision, 'rows': batch.row_count, 'unchanged': True}
    sku_map = {s.code: s.id for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    unknown = sorted({r.sku_code for r in body.rows if r.sku_code and r.sku_code not in sku_map})
    if unknown:
        raise HTTPException(422, 'Неизвестные SKU: ' + ', '.join(unknown[:20]))
    if not batch:
        batch = ImportBatch(tenant_id=tenant, stream=stream, source_key=body.source_key, payload_hash=digest, payload=payload, row_count=len(body.rows), revision=1)
        db.add(batch)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, 'Этот отчёт уже импортируется; повторите запрос')
    else:
        batch.revision += 1
        batch.payload_hash, batch.payload, batch.row_count = digest, payload, len(body.rows)
        db.execute(delete(FinanceLine).where(FinanceLine.tenant_id == tenant, FinanceLine.batch_id == batch.id))
    if not db.scalar(select(SourceSnapshot).where(SourceSnapshot.tenant_id == tenant, SourceSnapshot.batch_id == batch.id, SourceSnapshot.payload_hash == digest)):
        db.add(SourceSnapshot(tenant_id=tenant, batch_id=batch.id, payload_hash=digest, payload=payload, revision=batch.revision))
    unmatched = 0
    for line in body.rows:
        db.add(FinanceLine(tenant_id=tenant, batch_id=batch.id, source_id=line.source_id, sku_id=sku_map.get(line.sku_code), day=line.day, channel=body.channel, account=body.account, article=line.article, amount=line.amount, quantity=line.quantity))
        if line.article not in ARTICLES:
            unmatched += 1
    if unmatched:
        exception_task(db, tenant, 'unmatched_finance_lines', batch.id, f'Разнести неизвестные финансовые операции: {unmatched}', 'finance')
    else:
        resolve_task(db, tenant, 'unmatched_finance_lines', batch.id)
    emit(db, tenant, 'finance.report_loaded', {'batch_id': batch.id, 'revision': batch.revision})
    log(db, user, 'finance.imported', {'batch_id': batch.id, 'revision': batch.revision, 'rows': len(body.rows), 'unmatched': unmatched})
    db.commit()
    return {'id': batch.id, 'revision': batch.revision, 'rows': len(body.rows), 'unmatched': unmatched, 'unchanged': False}


@router.get('/pnl')
def pnl(start: date | None = None, end: date | None = None, user=Depends(require('finance.read')), db=Depends(db_session)):
    tenant = user['tenant_id']
    query = select(FinanceLine).where(FinanceLine.tenant_id == tenant)
    if start: query = query.where(FinanceLine.day >= start)
    if end: query = query.where(FinanceLine.day <= end)
    if start and end and start > end: raise HTTPException(422, 'Начало периода позже конца')
    lines = db.scalars(query).all()
    skus = {s.id: s for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant))}
    from ..services.data_marts import build_pnl
    calculation=build_pnl(lines,skus,ARTICLES)
    batches = db.scalars(select(ImportBatch).where(ImportBatch.tenant_id == tenant, ImportBatch.stream.like('finance:%'))).all()
    log(db, user, 'finance.pnl_viewed', {'start': str(start), 'end': str(end)})
    db.commit()
    return {**calculation,'updated_at':max((b.updated_at for b in batches),default=None),'revisions':[{'id':b.id,'source':b.source_key,'revision':b.revision} for b in batches]}


class Reconcile(BaseModel):
    reference: str = Field(min_length=1, max_length=120)
    expected: Decimal = Field(max_digits=18, decimal_places=2)
    actual: Decimal = Field(max_digits=18, decimal_places=2)
    tolerance: Decimal = Field(default=Decimal(0), ge=0, max_digits=18, decimal_places=2)


@router.post('/reconcile')
def reconcile(body: Reconcile, user=Depends(require('finance.write')), db=Depends(db_session)):
    difference = money(body.actual - body.expected)
    matched = abs(difference) <= body.tolerance
    if not matched:
        exception_task(db, user['tenant_id'], 'payout_mismatch', body.reference, f'Сверить выплату {body.reference}: расхождение {difference} ₽', 'finance')
        emit(db, user['tenant_id'], 'payout.mismatch', {'reference': body.reference, 'difference': str(difference)})
    else:
        resolve_task(db, user['tenant_id'], 'payout_mismatch', body.reference)
    log(db, user, 'finance.reconciled', {**body.model_dump(mode='json'), 'matched': matched})
    db.commit()
    return {'matched': matched, 'difference': str(difference)}


class CashInput(BaseModel):
    day: date
    label: str = Field(min_length=3, max_length=200)
    amount: Decimal = Field(max_digits=18, decimal_places=2)
    actual: bool = False


@router.post('/cash', status_code=201)
def cash_add(body: CashInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    row = CashEntry(tenant_id=user['tenant_id'], **body.model_dump())
    db.add(row)
    log(db, user, 'finance.cash_created', body.model_dump(mode='json'))
    db.commit()
    return {'id': row.id}


@router.get('/cash')
def cash_forecast(opening: Decimal = Decimal(0), start: date | None = None, user=Depends(require('finance.read')), db=Depends(db_session)):
    start = start or now().date()
    start -= timedelta(days=start.weekday())
    entries = db.scalars(select(CashEntry).where(CashEntry.tenant_id == user['tenant_id'], CashEntry.actual.is_(False), CashEntry.day >= start, CashEntry.day < start + timedelta(weeks=13))).all()
    balance = money(opening)
    result = []
    for week in range(13):
        day = start + timedelta(weeks=week)
        details = [e for e in entries if day <= e.day < day + timedelta(days=7)]
        movement = sum((e.amount for e in details), Decimal(0))
        balance += movement
        result.append({'week': day, 'movement': str(money(movement)), 'balance': str(money(balance)), 'gap': balance < 0, 'entries': [{'id': e.id, 'label': e.label, 'amount': str(e.amount), 'day': e.day} for e in details]})
    return result


class Calculator(BaseModel):
    price: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    cost: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    fees_pct: Decimal = Field(ge=0, le=100)
    ad_pct: Decimal = Field(default=Decimal('0'), ge=0, le=100)
    logistics: Decimal = Field(default=Decimal('0'), ge=0, max_digits=18, decimal_places=2)
    tariff_date: date


@router.post('/calculator')
def calculator(body: Calculator, user=Depends(require('finance.read'))):
    return {**unit_economics(body.price, body.cost, body.fees_pct, body.logistics, body.ad_pct), 'tariff_date': body.tariff_date, 'tariff_source': 'Ручной ввод, API тарифов не подключён', 'sensitivity': [{'price': str(money(body.price * factor)), **unit_economics(money(body.price * factor), body.cost, body.fees_pct, body.logistics, body.ad_pct)} for factor in map(Decimal, ['0.9', '1', '1.1'])]}
