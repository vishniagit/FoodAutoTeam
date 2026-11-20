"""X7 expense workflow, over cash ledger and source-review services."""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Query, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, or_
from ...security import require, db_session
from ...domains import cash_ledger as ledger
from ...opex_models import OpexEntry as Entry
from ...services import cash_ledger as cash, cash_recurring, expense_suggestions as service
from ...services import expense_source_review
from .finance_input import Input, SelectedExpense, write
from .ops_common import private_response, whole_assortment
from .ops_schemas import Expense, Data, Items

router = APIRouter(tags=['platform-expenses'], dependencies=[Depends(private_response), Depends(whole_assortment)])


class RecurringCreate(ledger.Recurring):
    counterparty: str = Field(default='', max_length=300)
    expense_id: str | None = Field(default=None, max_length=64)


class RecurringChange(Input):
    version: int = Field(ge=1, strict=True)
    effective_on: date
    amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    active: bool | None = None

    @model_validator(mode='after')
    def change(self):
        if self.amount is None and self.active is None: raise ValueError('Укажите изменение')
        return self


class RecurringView(BaseModel):
    id: str
    version: int
    amount: str
    account: str
    category_code: str
    kind: ledger.Kind
    day_of_month: int
    starts_on: date
    ends_on: date
    note: str
    counterparty: str
    active: bool
    created: int = 0
    changed: int = 0
    unchanged: bool = False


class RecurringList(BaseModel):
    items: list[RecurringView]


class ExpenseSuggestion(BaseModel):
    category_code: str
    confidence: float
    source: Literal['rule', 'history', 'recurring', 'ai']
    explanation: str


class SuggestedExpense(BaseModel):
    expense: Expense
    suggestion: ExpenseSuggestion | None


class Suggestions(BaseModel):
    items: list[SuggestedExpense]
    count: int
    has_more: bool


class DraftSuggestion(Input):
    paid_on: date
    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    account: str = Field(max_length=100)
    counterparty: str = Field(default='', max_length=300)
    note: str = Field(default='', max_length=500)


class SelectedRule(Input):
    items: list[SelectedExpense] = Field(min_length=1, max_length=100)
    condition: Literal['counterparty', 'description', 'account'] = 'counterparty'
    value: str = Field(default='', max_length=280)
    category_code: str = Field(min_length=1, max_length=60)
    preview_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')

    @model_validator(mode='after')
    def unique(self):
        if len({r.id for r in self.items}) != len(self.items): raise ValueError('Повтор выбранной строки')
        return self


class AcceptSuggestions(Input):
    items: list[SelectedExpense] = Field(min_length=1, max_length=5000)
    minimum_confidence: float = Field(default=.9, ge=0, le=1)
    preview_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')

    @model_validator(mode='after')
    def unique(self):
        if len({r.id for r in self.items}) != len(self.items): raise ValueError('Повтор выбранной строки')
        return self


def acceptance(db, user, body, apply=False):
    from ...services.cash_import import digest
    from ...services import platform_finance
    from .ops_schemas import ExpensePatch
    rows = service.selected(db, user, body.items)
    suggestions = [service.suggest(db, user, row) for row in rows]
    if any(s is None or s['confidence'] < body.minimum_confidence for s in suggestions):
        raise HTTPException(409, 'Подсказки изменились — повторите предпросмотр')
    basis = [(r.id, r.version, s) for r, s in zip(rows, suggestions)]
    result = {'count': len(rows), 'amount': format(sum((r.amount for r in rows), Decimal(0)), '.2f'), 'preview_hash': digest(basis)}
    if apply:
        if body.preview_hash != result['preview_hash']: raise HTTPException(409, 'Подсказки изменились — повторите предпросмотр')
        for row, suggestion in zip(rows, suggestions):
            category = service.target(db, user, suggestion['category_code'], row.direction)
            platform_finance.edit_expense(db, user, row.id, ExpensePatch(version=row.version, category_code=category['code'], kind=category['kind']))
    return result


@router.post('/expenses/suggestions/preview', response_model=Data)
def suggestions_preview(body: AcceptSuggestions, user=Depends(require('finance.write')), db=Depends(db_session)):
    return acceptance(db, user, body)


@router.post('/expenses/suggestions/accept', response_model=Data)
def suggestions_accept(body: AcceptSuggestions, user=Depends(require('finance.write')), db=Depends(db_session)):
    def change():
        cash.ledger_lock(db, user['tenant_id'])
        return acceptance(db, user, body, apply=True)
    return write(db, user, change)


class SourceResolution(Input):
    source_version: int = Field(ge=1, strict=True)
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    row_id: str = Field(min_length=1, max_length=64)
    action: Literal['map', 'date', 'skip']
    category_code: str = Field(default='', max_length=60)
    paid_on: date | None = None


@router.get('/finance/recurring', response_model=RecurringList)
def recurring_list(user=Depends(require('finance.read')), db=Depends(db_session)):
    return {'items': [cash_recurring.present(r) for r in db.scalars(cash_recurring.visible(db, user).order_by('starts_on', 'id'))]}


@router.post('/finance/recurring', response_model=RecurringView, status_code=201)
def recurring_create(body: RecurringCreate, user=Depends(require('finance.write')), db=Depends(db_session)):
    return write(db, user, lambda: cash_recurring.create(db, user, body))


@router.put('/finance/recurring/{identity}', response_model=RecurringView)
def recurring_update(identity: str, body: RecurringChange, user=Depends(require('finance.write')), db=Depends(db_session)):
    return write(db, user, lambda: cash_recurring.update(db, user, identity, body))


@router.delete('/finance/recurring/{identity}', response_model=RecurringView)
def recurring_delete(identity: str, version: int = Query(ge=1), effective_on: date = Query(),
                     user=Depends(require('finance.write')), db=Depends(db_session)):
    return write(db, user, lambda: cash_recurring.update(db, user, identity,
        RecurringChange(version=version, effective_on=effective_on, active=False)))


@router.get('/expenses/quick-defaults', response_model=Data)
def quick_defaults(user=Depends(require('finance.read')), db=Depends(db_session)):
    last = db.scalar(cash.visible_query(db, user).where(Entry.created_by == user['id'], Entry.direction == 'out',
        Entry.planned.is_(False)).order_by(Entry.created_at.desc(), Entry.id.desc()).limit(1))
    return {'account': last.account if last else None, 'last': cash.present(last) if last else None}


@router.post('/expenses/suggest', response_model=ExpenseSuggestion | None)
def draft_suggestion(body: DraftSuggestion, user=Depends(require('finance.read')), db=Depends(db_session)):
    from types import SimpleNamespace
    return service.suggest(db, user, SimpleNamespace(id='', day=body.paid_on, amount=body.amount, account=body.account,
        counterparty=body.counterparty, note=body.note, category='', direction='out', source={}))


@router.get('/expenses/suggestions', response_model=Suggestions)
def suggestions(period: str | None = None, ids: str = Query('', max_length=6500),
                offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100),
                user=Depends(require('finance.read')), db=Depends(db_session)):
    if ids:
        keys = ids.split(',')
        if len(keys) > 100 or len(keys) != len(set(keys)): raise HTTPException(422, 'Выберите до 100 разных строк')
        # Unknown/private IDs are never echoed back or classified.
        query = cash.visible_query(db, user).where(Entry.id.in_(keys))
    elif period:
        query = service.period_query(db, user, period).where(or_(Entry.review.is_(True), Entry.kind == 'unclassified'))
    else: raise HTTPException(422, 'Нужен период или список расходов')
    from sqlalchemy import func
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = list(db.scalars(query.order_by(Entry.day.desc(), Entry.id).offset(offset).limit(limit+1)))
    return {'items': [{'expense': cash.present(r), 'suggestion': service.suggest(db, user, r)} for r in rows[:limit]],
        'count': count, 'has_more': len(rows) > limit}


@router.get('/expenses/summary', response_model=Data)
def summary(period: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    from sqlalchemy import func
    from ...services import attention_rules, calculation_center
    data = service.summary(db, user, period)
    oldest = db.scalar(service.period_query(db, user, period).where(or_(Entry.review.is_(True), Entry.kind == 'unclassified'))
                       .with_only_columns(func.min(Entry.day)))
    rule = attention_rules.evaluate(attention_rules.read(db, user), 'expense_review',
        (calculation_center.business_today(db, user['tenant_id']) - oldest).days) if oldest else None
    return {**data, 'attention': rule.model_dump(mode='json')} if rule else data


@router.post('/expenses/rules/preview', response_model=Data)
def rule_preview(body: SelectedRule, user=Depends(require('finance.write')), db=Depends(db_session)):
    return service.rule_preview(db, user, body)


@router.post('/expenses/rules', response_model=Data, status_code=201)
def rule_create(body: SelectedRule, user=Depends(require('finance.write')), db=Depends(db_session)):
    return write(db, user, lambda: service.rule_create(db, user, body))


@router.get('/expenses/source-review', response_model=Items)
def source_errors(user=Depends(require('finance.read')), db=Depends(db_session)):
    return expense_source_review.errors(db, user)


@router.post('/finance/source-runs/{identity}/resolve', response_model=Data)
def resolve_source(identity: str, body: SourceResolution, user=Depends(require('finance.write')), db=Depends(db_session)):
    return write(db, user, lambda: expense_source_review.resolve(db, user, identity, body))


@router.get('/expenses/{identity}/destinations', response_model=Data)
def destinations(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    row = cash.owned(db, user, identity)
    from ...opex_models import CashCategory
    from ...services.business_accrual import category_pnl
    catalog = {c.code: c for c in db.scalars(select(CashCategory).where(CashCategory.tenant_id == user['tenant_id']))}
    code = category_pnl(row, catalog)
    from ...services.pnl import LABELS
    return {'pnl': {'code': code, 'label': LABELS.get(code, row.category), 'href': f'/finance?tab=source&month={row.period or row.day:%Y-%m}&source={code}'}
        if code and not row.planned and not row.review else None,
        'cashflow': {'code': row.kind, 'label': row.category, 'account': row.account, 'href': f'/finance?tab=calendar&month={row.day:%Y-%m}'},
        'reason': 'Плановая запись или строка на проверке не включена в P&L' if row.planned or row.review else 'Статья относится к денежному учёту' if not code else None}


class AIClassifyRequest(Input):
    period: str = Field(pattern=r'^\d{4}-(0[1-9]|1[0-2])$')
    request_key: UUID


class AIClassifyJob(Input):
    id: str
    status: str
    period: str
    proposals: int
    error: str | None = None


def ai_job_view(job):
    from ...services.expense_ai import Proposals
    count = len(Proposals.model_validate(job.result).items) if job.status == 'done' and job.result else 0
    return {'id': job.id, 'status': job.status, 'period': job.subject_id, 'proposals': count,
            'error': job.error if job.status == 'failed' else None}


@router.post('/expenses/ai-classify', response_model=AIClassifyJob, status_code=202)
def ai_classify(body: AIClassifyRequest, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ...services import ai_jobs
    job = ai_jobs.enqueue(db, user, 'expense_classify', body.period, 'expense-ai:' + str(body.request_key))
    result = ai_job_view(job); db.commit(); return result


@router.get('/expenses/ai-classify/{job_id}', response_model=AIClassifyJob)
def ai_classify_status(job_id: str, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ...services import ai_jobs
    job = ai_jobs.visible(db, user, job_id)
    if job.task_code != 'expense_classify': raise HTTPException(404, 'Задание не найдено')
    return ai_job_view(job)
