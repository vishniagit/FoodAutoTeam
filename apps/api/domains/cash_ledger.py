"""Cash operations, private bank previews, classifications and reconciliation."""
import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from ..models import now
from ..opex_models import OpexEntry as Entry, CashAccount, CashCategory, CashImport, CashRecurring, CashRule, CashMonthlyPlan, CashPolicy
from ..calculation_models import CalculationSourceRow
from ..security import db_session, require
from ..services import cash_ledger as service, cash_import as reader
from ..services import cash_categories, cash_rules
from ..services.audit import log
from ..services.operations import claim
from ..services.opex import money
from ..services.workspace_v2 import period
from ..cash_split_schemas import CashSplit

router = APIRouter(prefix='/v2/finance/cash-ledger', tags=['cash-ledger'])
Kind = Literal['opex', 'salary', 'tax', 'cogs_payment', 'transfer', 'financing', 'financial_expense', 'marketplace_income', 'other_income', 'unclassified']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Operation(Input):
    id: UUID = Field(default_factory=uuid4)
    paid_on: date
    period: date
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    account: str = Field(min_length=1, max_length=100)
    direction: Literal['in', 'out'] = 'out'
    kind: Kind = 'opex'
    category_code: str = Field(default='', max_length=60)
    counterparty: str = Field(default='', max_length=300)
    note: str = Field(default='', max_length=500)
    vat: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    planned: bool = False
    links: dict[str, str] = Field(default_factory=dict, max_length=3)

    @model_validator(mode='after')
    def vat_within_amount(self):
        if self.vat is not None and self.vat > self.amount: raise ValueError('НДС не может превышать сумму операции')
        return self


class Edit(Operation):
    version: int = Field(ge=1, strict=True)
    create_rule: bool = False


class Apply(Input):
    version: int = Field(ge=1, strict=True)


class Source(Input):
    import_id: str = Field(min_length=1, max_length=100)


class Account(Input):
    code: str = Field(pattern=r'^[a-z0-9_-]{1,100}$')
    name: str = Field(min_length=1, max_length=120)
    opening_on: date
    opening_balance: Decimal = Field(max_digits=18, decimal_places=2)


def commit(db):
    from sqlalchemy.exc import IntegrityError
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Данные уже записаны или изменились — обновите') from None


@router.get('/dictionary')
def dictionary(user=Depends(require('finance.read')), db=Depends(db_session)):
    # Read endpoints never mutate dictionaries.
    accounts = list(db.scalars(select(CashAccount).where(CashAccount.tenant_id == user['tenant_id'])))
    return {'accounts': [{'code': a.code, 'name': a.name, 'version': a.version} for a in accounts] or [{'code': 'manual', 'name': 'Ручной учёт', 'version': 1}],
            'categories': cash_categories.dictionary(db, user),
            'pnl_targets': [{'code': code, 'label': label} for code,label in (
                ('company_opex','Операционные расходы компании'),('advertising','Реклама'),
                ('fulfillment','Фулфилмент'),('delivery','Доставка'),('interest','Проценты по займам'))],
            'payroll_access': service.can_payroll(db, user)}


class Category(Input):
    code: str = Field(pattern=r'^[a-z0-9_-]{1,60}$')
    name: str = Field(min_length=1, max_length=60)
    kind: Kind
    direction: Literal['in', 'out', 'both']
    pnl_code: Literal['company_opex', 'advertising', 'fulfillment', 'delivery', 'interest', 'sales', 'other_income', 'cogs'] | None = None


class CategoryEdit(Input):
    name: str = Field(min_length=1, max_length=60)
    kind: Kind
    direction: Literal['in', 'out', 'both']
    pnl_code: Literal['company_opex', 'advertising', 'fulfillment', 'delivery', 'interest', 'sales', 'other_income', 'cogs'] | None = None
    version: int = Field(ge=0, strict=True)
    active: bool = True


@router.post('/dictionary/categories', status_code=201)
def create_category(body: Category, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = cash_categories.save(db, user, body.model_dump()); commit(db); return result


@router.patch('/dictionary/categories/{code}')
def edit_category(code: str, body: CategoryEdit, user=Depends(require('finance.write')), db=Depends(db_session)):
    result = cash_categories.save(db, user, body.model_dump(), code=code); commit(db); return result


@router.post('/accounts', status_code=201)
def add_account(body: Account, user=Depends(require('finance.write')), db=Depends(db_session)):
    if db.scalar(select(CashAccount.id).where(CashAccount.tenant_id == user['tenant_id'], CashAccount.code == body.code)):
        raise HTTPException(409, 'Счёт уже существует')
    row = CashAccount(tenant_id=user['tenant_id'], **body.model_dump()); db.add(row); db.flush()
    log(db, user, 'cash.account_created', {'id': row.id}); commit(db)
    return {'id': row.id, 'version': row.version}


@router.get('/accounts/{code}')
def account_detail(code: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    service.payroll_required(db, user)
    row = db.scalar(select(CashAccount).where(CashAccount.tenant_id == user['tenant_id'], CashAccount.code == code))
    if row is None: raise HTTPException(404)
    return {'code': row.code, 'name': row.name, 'version': row.version, 'opening_on': str(row.opening_on),
            'opening_balance': money(row.opening_balance), 'opening_verified': row.opening_verified}


class AccountOpening(Input):
    version: int = Field(ge=1, strict=True)
    opening_on: date
    opening_balance: Decimal = Field(max_digits=18, decimal_places=2)
    note: str = Field(min_length=3, max_length=500)


@router.patch('/accounts/{code}')
def account_opening(code: str, body: AccountOpening, user=Depends(require('finance.write')), db=Depends(db_session)):
    service.payroll_required(db, user)
    row = db.scalar(select(CashAccount).where(CashAccount.tenant_id == user['tenant_id'], CashAccount.code == code).with_for_update())
    if row is None: raise HTTPException(404)
    from ..services.pnl_period_lock import assert_month_open
    assert_month_open(db,user['tenant_id'],row.opening_on,body.opening_on,through_future=True)
    from hashlib import sha256
    from ..cash_audit_models import CashEntryRevision
    claim(db, row, body.version)
    row.opening_on = body.opening_on; row.opening_balance = body.opening_balance; row.opening_verified = True
    db.add(CashEntryRevision(tenant_id=user['tenant_id'], entry_id='account:'+row.id, entry_version=row.version,
        actor_hash=sha256(user['id'].encode()).hexdigest(), snapshot={'code': code, 'opening_on': str(body.opening_on),
            'opening_balance': money(body.opening_balance), 'basis': body.note}))
    log(db, user, 'cash.account_opening_confirmed', {'id': row.id, 'version': row.version}); commit(db)
    return {'code': code, 'version': row.version, 'opening_verified': True}


@router.get('')
def journal(since: date | None = None, until: date | None = None, q: str = Query('', max_length=200),
            account: str = '', kind: str = '', category: str = '', review: bool = False,
            offset: int = Query(0, ge=0), user=Depends(require('finance.read')), db=Depends(db_session)):
    start, end = period(since, until)
    query = service.visible_query(db, user).where(Entry.day >= start, Entry.day <= end)
    if account: query = query.where(Entry.account == account)
    if kind: query = query.where(Entry.kind == kind)
    if category: query = query.where(Entry.category_code == category)
    if review: query = query.where(Entry.review.is_(True))
    if q:
        from ..services.search import contains_text
        query = query.where(contains_text(db, [Entry.counterparty, Entry.note, Entry.category], q))
    from sqlalchemy import func
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = list(db.scalars(query.order_by(Entry.day.desc(), Entry.id).offset(offset).limit(16)))
    protected = 0 if service.can_payroll(db, user) else db.scalar(select(func.count(Entry.id)).where(
        Entry.tenant_id == user['tenant_id'], Entry.deleted_at.is_(None), Entry.source_key.is_not(None), Entry.review.is_(True), Entry.day >= start, Entry.day <= end))
    return {'items': [service.present(r) for r in rows[:15]], 'count': count,
            'protected_review_count': protected,
            'offset': offset, 'has_more': len(rows) > 15, 'payroll_access': service.can_payroll(db, user),
            'since': str(start), 'until': str(end)}


@router.post('', status_code=201)
def create(body: Operation, user=Depends(require('finance.write')), db=Depends(db_session)):
    row = service.write(db, user, body); commit(db); return service.present(row)


@router.patch('/operations/{identity}')
def edit(identity: str, body: Edit, user=Depends(require('finance.write')), db=Depends(db_session)):
    row = service.write(db, user, body, identity); commit(db); return service.present(row)


@router.post('/operations/{identity}/split/preview')
def split_preview(identity: str, body: CashSplit, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ..services.cash_splits import preview
    row = service.owned(db, user, identity)
    return preview(db, user, row, body)


@router.get('/operations/{identity}')
def operation_detail(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    return service.present(service.owned(db, user, identity))


@router.post('/operations/{identity}/split')
def split_operation(identity: str, body: CashSplit, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ..services.cash_splits import save
    row = service.owned(db, user, identity)
    save(db, user, row, body); commit(db)
    return service.present(row)


@router.delete('/operations/{identity}')
def delete(identity: str, version: int = Query(ge=1), user=Depends(require('finance.write')), db=Depends(db_session)):
    from ..services.cash_audit import save_revision
    from ..services.expense_requests import assert_cash_editable
    row = service.owned(db, user, identity)
    from ..services.pnl_period_lock import assert_entry_open
    assert_entry_open(db, user['tenant_id'], row)
    assert_cash_editable(db,user['tenant_id'],identity)
    save_revision(db, user, row); claim(db, row, version); row.deleted_at = now()
    save_revision(db, user, row)
    log(db, user, 'cash.deleted', {'id': row.id, 'version': row.version}); commit(db)
    return {'id': row.id, 'version': row.version, 'deleted': True}


@router.get('/operations/{identity}/history')
def history(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    service.owned(db, user, identity, include_deleted=True)
    from ..cash_audit_models import CashEntryRevision
    rows = db.scalars(select(CashEntryRevision).where(CashEntryRevision.tenant_id == user['tenant_id'], CashEntryRevision.entry_id == identity)
        .order_by(CashEntryRevision.entry_version.desc()).limit(100))
    payroll = service.can_payroll(db, user)
    return {'items': [{'version': r.entry_version, 'snapshot': r.snapshot, 'created_at': r.created_at} for r in rows
        if payroll or not (r.snapshot.get('kind') == 'salary' or r.snapshot.get('category_code') == 'salary'
            or (r.snapshot.get('review') and r.snapshot.get('source', {}).get('document')))]}


@router.get('/analytics')
def analytics(since: date | None = None, until: date | None = None, user=Depends(require('finance.read')), db=Depends(db_session)):
    start, end = period(since, until)
    monthly = defaultdict(lambda: defaultdict(lambda: {'actual': Decimal(0), 'plan': Decimal(0)}))
    rows = list(db.scalars(service.visible_query(db, user)))
    review_count = 0
    for r in rows:
        p = r.period or r.day.replace(day=1)
        if not start.replace(day=1) <= p <= end.replace(day=1): continue
        if r.review: review_count += 1; continue
        if r.direction != 'out': continue
        monthly[str(p)][r.category or 'Без статьи']['plan' if r.planned else 'actual'] += r.amount
    plans = select(CashMonthlyPlan).where(CashMonthlyPlan.tenant_id == user['tenant_id'],
        CashMonthlyPlan.period >= start.replace(day=1), CashMonthlyPlan.period <= end.replace(day=1))
    payroll=service.can_payroll(db,user)
    if not payroll: plans = plans.where(CashMonthlyPlan.kind != 'salary')
    for r in db.scalars(plans):
        label='Без статьи' if not payroll and r.kind=='unclassified' else r.category or 'Без статьи'
        monthly[str(r.period)][label]['plan'] += r.amount
    matrix = [{'period': p, 'categories': [{'category': c, **{k: money(v) for k, v in values.items()}, 'difference': money(values['actual']-values['plan'])} for c, values in cats.items()],
               'actual': money(sum((v['actual'] for v in cats.values()), Decimal(0))), 'plan': money(sum((v['plan'] for v in cats.values()), Decimal(0)))} for p, cats in sorted(monthly.items())]
    from ..services.business_accrual import projection
    return {'matrix': matrix, 'matrix_basis': 'payments_by_accrual_month', 'review_count': review_count, 'cashflow': service.cashflow(db, user, start, end),
            'accrual': projection(db, user['tenant_id'], start, end)['summary'], 'since': str(start), 'until': str(end)}


@router.post('/imports/source', status_code=201)
def source_preview(body: Source, user=Depends(require('finance.write')), db=Depends(db_session)):
    rows = list(db.scalars(select(CalculationSourceRow).where(CalculationSourceRow.tenant_id == user['tenant_id'],
        CalculationSourceRow.import_id == body.import_id, CalculationSourceRow.sheet.in_(['затраты факт', 'план затрат', 'ДДС'])).order_by(CalculationSourceRow.source_line)))
    if not rows: raise HTTPException(404, 'Банковские листы источника не найдены')
    sheets = defaultdict(list)
    for r in rows:
        raw = r.payload.get('raw', {})
        formulas = r.payload.get('formulas', {})
        sheets[r.sheet].append({'r': r.source_line, 'cells': [{'cell': col+str(r.source_line), 'v': v,
            **({'formula': formulas[col+str(r.source_line)]} if col+str(r.source_line) in formulas else {})} for col, v in raw.items()]})
    parsed = reader.parse_statement({'sheets': [{'name': name, 'rows': items} for name, items in sheets.items()]}, body.import_id)
    row = service.save_preview(db, user, 'Выписка из документов команды', parsed); commit(db)
    return service.preview_summary(db, user, row)


@router.post('/imports/file', status_code=201)
async def file_preview(request: Request, filename: str = Query(min_length=1, max_length=200), user=Depends(require('finance.write')), db=Depends(db_session)):
    content = await request.body()
    try: parsed = reader.read_statement(content, filename, reader.digest({'filename': filename}))
    except (ValueError, UnicodeError) as exc: raise HTTPException(422, str(exc)) from None
    row = service.save_preview(db, user, filename, parsed); commit(db)
    return service.preview_summary(db, user, row)


@router.get('/imports')
def imports(user=Depends(require('finance.read')), db=Depends(db_session)):
    rows = db.scalars(select(CashImport).where(CashImport.tenant_id == user['tenant_id']).order_by(CashImport.created_at.desc()).limit(30))
    return {'items': [service.preview_summary(db, user, r) for r in rows]}


@router.post('/imports/{identity}/apply')
def apply(identity: str, body: Apply, user=Depends(require('finance.write')), db=Depends(db_session)):
    row = db.scalar(select(CashImport).where(CashImport.tenant_id == user['tenant_id'], CashImport.id == identity).with_for_update())
    if row is None: raise HTTPException(404)
    result = service.apply_import(db, user, row, body.version); commit(db); return result


@router.get('/imports/{identity}/review')
def import_review(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    service.payroll_required(db, user)
    row = db.scalar(select(CashImport).where(CashImport.tenant_id == user['tenant_id'], CashImport.id == identity))
    if not row: raise HTTPException(404)
    keys = set(db.scalars(select(Entry.source_key).where(Entry.tenant_id == user['tenant_id'], Entry.source_key.is_not(None))))
    return {'id': row.id, 'version': row.version, 'items': [o for o in row.snapshot['operations'] if o.get('issues') and not o.get('planned') and o['source_key'] not in keys]}


class ResolveImport(Operation):
    import_version: int = Field(ge=1, strict=True)


@router.post('/imports/{identity}/review/{source_key}')
def resolve_import(identity: str, source_key: str, body: ResolveImport, user=Depends(require('finance.write')), db=Depends(db_session)):
    service.payroll_required(db, user)
    batch = db.scalar(select(CashImport).where(CashImport.tenant_id == user['tenant_id'], CashImport.id == identity).with_for_update())
    if batch is None: raise HTTPException(404)
    if batch.version != body.import_version: raise HTTPException(409, 'Импорт изменился — обновите')
    original = next((o for o in batch.snapshot['operations'] if o['source_key'] == source_key), None)
    if original is None or original.get('planned'): raise HTTPException(404)
    if any(issue.get('code') == 'changed_source_row' for issue in original.get('issues', [])):
        raise HTTPException(409, 'Изменена уже учтённая строка. Откройте существующую операцию и внесите явную корректировку')
    existing = db.scalar(select(Entry).where(Entry.tenant_id == user['tenant_id'], Entry.source_key == source_key))
    if existing:
        if existing.id == str(body.id): return service.present(existing)
        raise HTTPException(409, 'Строка уже включена в журнал; исправьте существующую операцию')
    operation = Operation.model_validate(body.model_dump(exclude={'import_version'}))
    row = service.write(db, user, operation, source_entry=original); commit(db); return service.present(row)


class Recurring(Input):
    id: UUID = Field(default_factory=uuid4)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    account: str = Field(min_length=1, max_length=100)
    category_code: str = Field(min_length=1, max_length=60)
    kind: Kind = 'opex'
    day_of_month: int = Field(ge=1, le=31)
    starts_on: date
    ends_on: date
    note: str = Field(default='', max_length=500)

    @model_validator(mode='after')
    def bounded(self):
        if self.ends_on < self.starts_on or (self.ends_on-self.starts_on).days > 730: raise ValueError('Срок повторения не более двух лет')
        return self


@router.post('/recurring', status_code=201)
def recurring(body: Recurring, user=Depends(require('finance.write')), db=Depends(db_session)):
    existing = db.get(CashRecurring, str(body.id))
    values = body.model_dump(exclude={'id'})
    if existing:
        if existing.tenant_id != user['tenant_id']: raise HTTPException(404)
        if existing.kind == 'salary': service.payroll_required(db, user)
        if any(getattr(existing, key) != value for key, value in values.items()): raise HTTPException(409, 'Ключ повторения уже использован')
        return {'id': existing.id, 'version': existing.version, 'created': 0, 'unchanged': True}
    service.seed(db, user['tenant_id'])
    template = service.validate(db, user, {'account': body.account, 'category_code': body.category_code,
        'kind': body.kind, 'direction': 'out', 'period': body.starts_on, 'links': {}})
    values['kind'] = template['kind']
    row = CashRecurring(id=str(body.id), tenant_id=user['tenant_id'], **values); db.add(row); db.flush()
    month = body.starts_on.replace(day=1); created = 0; entries = []
    while month <= body.ends_on:
        day = month.replace(day=min(body.day_of_month, calendar.monthrange(month.year, month.month)[1]))
        if body.starts_on <= day <= body.ends_on:
            from ..services.pnl_period_lock import assert_month_open
            assert_month_open(db, user['tenant_id'], month)
            entry = Entry(tenant_id=user['tenant_id'], day=day, period=month, amount=body.amount, account=body.account,
                category=template['category'], category_code=body.category_code, kind=template['kind'], note=body.note,
                planned=True, created_by=user['id'], source_key=reader.digest({'recurring': row.id, 'day': str(day)}), source={'recurring_id': row.id})
            db.add(entry); entries.append(entry)
            created += 1
        month = (month.replace(day=28)+timedelta(days=4)).replace(day=1)
    db.flush()
    from ..services.cash_audit import save_revision
    for entry in entries: save_revision(db, user, entry)
    log(db, user, 'cash.recurring_created', {'id': row.id, 'planned': created}); commit(db)
    return {'id': row.id, 'version': row.version, 'created': created}


class Paste(Input):
    text: str = Field(min_length=1, max_length=100000)


@router.post('/paste/preview')
def paste(body: Paste, user=Depends(require('finance.write')), db=Depends(db_session)):
    import csv, io
    items = []
    for line, values in enumerate(csv.reader(io.StringIO(body.text), delimiter='\t'), 1):
        if line > 500: raise HTTPException(422, 'За один раз не более 500 строк')
        errors = []
        try:
            if len(values) < 3: raise ValueError('Нужны дата, сумма и статья')
            paid = reader.serial_date(values[0]); amount = reader.money_cell(values[1]); category, kind = reader.classify(values[2])
            if amount is None or amount <= 0: raise ValueError('Нужна положительная сумма')
            if not category: raise ValueError('Статья не найдена в справочнике')
            if kind == 'salary': service.payroll_required(db, user)
            item = {'paid_on': str(paid), 'period': str(paid.replace(day=1)), 'amount': money(amount), 'category_code': category, 'kind': kind,
                    'counterparty': values[3] if len(values)>3 else '', 'note': values[4] if len(values)>4 else ''}
        except ValueError as exc: errors.append(str(exc)); item = None
        items.append({'line': line, 'operation': item, 'errors': errors})
    return {'items': items}


@router.get('/rules')
def rules(user=Depends(require('finance.read')), db=Depends(db_session)):
    q = select(CashRule).where(CashRule.tenant_id == user['tenant_id'])
    if not service.can_payroll(db, user): q = q.where(CashRule.kind != 'salary', ~CashRule.match_text.startswith(cash_rules.PREFIX))
    return {'items': [cash_rules.decode(r) for r in db.scalars(q)]}


class LabelRule(Input):
    label: str = Field(min_length=1, max_length=300)
    direction: Literal['out', 'in'] = 'out'
    category_code: str = Field(min_length=1, max_length=60)
    kind: Kind
    source_id: UUID | None = None
    applies_to: Literal['all', 'actual', 'plan'] = 'all'
    version: int | None = Field(default=None, ge=0, strict=True)
    preview_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')


@router.get('/rules/labels')
def labels(source_id: UUID | None = None, user=Depends(require('finance.read')), db=Depends(db_session)):
    service.payroll_required(db, user)
    return {'items': cash_rules.unknown_labels(db, user, str(source_id) if source_id else None)}


def label_values(body):
    return {**body.model_dump(exclude={'preview_hash', 'source_id'}), 'source_id': str(body.source_id) if body.source_id else None}


@router.post('/rules/label/preview')
def label_rule_preview(body: LabelRule, user=Depends(require('finance.write')), db=Depends(db_session)):
    return cash_rules.preview(db, user, **label_values(body))


@router.post('/rules/label')
def label_rule(body: LabelRule, user=Depends(require('finance.write')), db=Depends(db_session)):
    """Map an article name from the owner's workbook to a system article for all its operations."""
    result = cash_rules.save(db, user, **label_values(body), preview_hash=body.preview_hash); commit(db)
    return result


class AdsPolicy(Input):
    version: int = Field(ge=0, strict=True)
    ads_source: Literal['bank', 'marketplace', 'both', 'unresolved']


@router.get('/policy')
def policy(user=Depends(require('finance.read')), db=Depends(db_session)):
    row = db.scalar(select(CashPolicy).where(CashPolicy.tenant_id == user['tenant_id']))
    return {'version': row.version if row else 0, 'ads_source': row.ads_source if row else 'unresolved',
            'can_edit': not user.get('demo', False) and 'admin' in user['roles'] and service.can_payroll(db, user)}


@router.put('/policy')
def set_policy(body: AdsPolicy, user=Depends(require('finance.write')), db=Depends(db_session)):
    if user.get('demo', False) or 'admin' not in user['roles']: raise HTTPException(403, 'Решение принимает личный администратор')
    service.payroll_required(db, user)
    row = db.scalar(select(CashPolicy).where(CashPolicy.tenant_id == user['tenant_id']).with_for_update())
    before = row.ads_source if row else 'unresolved'
    if row:
        claim(db, row, body.version); row.ads_source = body.ads_source
    else:
        if body.version != 0: raise HTTPException(409, 'Настройки изменились — обновите')
        row = CashPolicy(tenant_id=user['tenant_id'], ads_source=body.ads_source); db.add(row); db.flush()
    log(db, user, 'cash.ads_policy_changed', {'before': before, 'after': body.ads_source, 'version': row.version})
    commit(db); return {'version': row.version, 'ads_source': row.ads_source}


def payout_channel(row):
    text = reader.normalize(row.counterparty)
    if 'рвб' in text or 'вайлдберриз' in text: return 'WB'
    if 'озон' in text or 'инт решения' in text or 'интернет решения' in text: return 'Ozon'
    return None


@router.get('/payouts')
def payout_proposals(user=Depends(require('finance.read')), db=Depends(db_session)):
    from ..payout_reconciliation_models import ExpectedPayout
    expected = list(db.scalars(select(ExpectedPayout).where(ExpectedPayout.tenant_id == user['tenant_id'],
        ExpectedPayout.allocated_minor < ExpectedPayout.amount_minor)))
    rows = list(db.scalars(service.visible_query(db, user).where(Entry.kind == 'marketplace_income', Entry.direction == 'in',
        Entry.planned.is_(False), Entry.review.is_(False))))
    proposals, unmatched = [], []
    for r in rows:
        if r.links.get('payout_id'): continue
        channel = payout_channel(r)
        matches = [p for p in expected if p.channel == channel and p.amount_minor-p.allocated_minor == int(r.amount*100)
                   and abs((r.day-p.expected_on).days) <= 5]
        receipt = {'id': r.id, 'version': r.version, 'day': str(r.day), 'amount': money(r.amount), 'account': r.account, 'channel': channel}
        if not matches: unmatched.append(receipt)
        for p in matches: proposals.append({'receipt': receipt, 'expected': {'id': p.id, 'version': p.reconciliation_version,
            'day': str(p.expected_on), 'amount': money(Decimal(p.amount_minor-p.allocated_minor)/100), 'channel': p.channel}})
    linked_ids = {p['expected']['id'] for p in proposals}
    from ..services.yandex_payments import proposals as yandex_proposals
    proposals.extend(yandex_proposals(db, user, rows))
    proposed_receipts = {p['receipt']['id'] for p in proposals}
    unmatched = [r for r in unmatched if r['id'] not in proposed_receipts]
    return {'proposals': proposals, 'unmatched_receipts': unmatched,
            'unmatched_periods': [{'id': p.id, 'day': str(p.expected_on), 'channel': p.channel,
                'amount': money(Decimal(p.amount_minor-p.allocated_minor)/100)} for p in expected if p.id not in linked_ids]}


class PayoutMatch(Input):
    operation_id: str = Field(min_length=1, max_length=100)
    operation_version: int = Field(ge=1, strict=True)
    expected_id: str = Field(min_length=1, max_length=100)
    expected_version: int = Field(ge=1, strict=True)
    request_key: UUID


@router.post('/payouts/yandex/confirm')
def confirm_yandex_payout(body: PayoutMatch, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ..services.yandex_payments import confirm
    result = confirm(db, user, body)
    commit(db)
    return result


@router.post('/payouts/confirm')
def confirm_payout(body: PayoutMatch, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ..payout_reconciliation_models import ExpectedPayout
    from ..services import payout_reconciliation as payout
    entry = service.owned(db, user, body.operation_id)
    if entry.links.get('payout_id'):
        if entry.links['payout_id'] == body.expected_id and entry.links.get('payout_request') == str(body.request_key):
            return {'id': entry.id, 'unchanged': True}
        raise HTTPException(409, 'Поступление уже связано с выплатой')
    expected = payout.owned(db, ExpectedPayout, user['tenant_id'], body.expected_id, True)
    if entry.version != body.operation_version or expected.reconciliation_version != body.expected_version:
        raise HTTPException(409, 'Данные сверки изменились — обновите')
    if entry.kind != 'marketplace_income' or entry.direction != 'in' or entry.planned or entry.review or payout_channel(entry) != expected.channel:
        raise HTTPException(422, 'Поступление не соответствует площадке')
    if int(entry.amount*100) != expected.amount_minor-expected.allocated_minor or abs((entry.day-expected.expected_on).days) > 5:
        raise HTTPException(422, 'Сумма или дата не соответствует выплате')
    receipt, _ = payout.create(db, user, 'receipt', {'amount': money(entry.amount), 'currency': 'RUB',
        'channel': expected.channel, 'account': expected.account, 'bank_account_label': entry.account,
        'received_on': str(entry.day), 'reference': expected.reference, 'source_ref': 'cash-ledger:'+entry.id,
        'source_transaction_id': entry.source_key or entry.id, 'source_note': 'Явно подтверждено из журнала движения денег',
        'idempotency_key': str(body.request_key)})
    pair = {'expected_id': expected.id, 'expected_version': expected.reconciliation_version, 'receipt_id': receipt.id,
            'receipt_version': receipt.reconciliation_version, 'date_window_days': 5, 'tolerance': '0.00'}
    preview = payout.preview(db, user, pair)
    event, _ = payout.record(db, user, {**pair, 'preview_hash': preview['preview_hash'], 'action': 'allocate',
        'allocation': money(entry.amount), 'accept_shortfall': False, 'source_note': 'Подтверждено по банковской операции',
        'idempotency_key': str(body.request_key)})
    from ..services.cash_audit import save_revision
    save_revision(db, user, entry); claim(db, entry, body.operation_version)
    entry.links = {**entry.links, 'payout_id': expected.id, 'receipt_id': receipt.id, 'payout_request': str(body.request_key)}
    save_revision(db, user, entry)
    log(db, user, 'cash.payout_matched', {'id': entry.id, 'event_id': event.id}); commit(db)
    return {'id': entry.id, 'event_id': event.id, 'unchanged': False}


class Settle(Input):
    version: int = Field(ge=1, strict=True)
    actual_id: str = Field(min_length=1, max_length=100)
    actual_version: int = Field(ge=1, strict=True)


@router.post('/operations/{identity}/settle')
def settle(identity: str, body: Settle, user=Depends(require('finance.write')), db=Depends(db_session)):
    planned = service.owned(db, user, identity); actual = service.owned(db, user, body.actual_id)
    from ..services.pnl_period_lock import assert_entry_open
    assert_entry_open(db,user['tenant_id'],planned);assert_entry_open(db,user['tenant_id'],actual)
    from ..services.expense_requests import assert_cash_editable
    assert_cash_editable(db,user['tenant_id'],planned.id);assert_cash_editable(db,user['tenant_id'],actual.id)
    if not planned.planned or actual.planned or actual.review or planned.id == actual.id:
        raise HTTPException(422, 'Выберите план и фактическую операцию')
    if planned.links.get('settled_by') or actual.links.get('closes_plan'):
        raise HTTPException(409, 'Операции уже связаны')
    if (planned.account, planned.kind, planned.amount, planned.direction) != (actual.account, actual.kind, actual.amount, actual.direction):
        raise HTTPException(422, 'Счёт, назначение, сумма и направление должны совпадать')
    from ..services.cash_audit import save_revision
    save_revision(db, user, planned); save_revision(db, user, actual)
    claim(db, planned, body.version); claim(db, actual, body.actual_version)
    planned.links = {**planned.links, 'settled_by': actual.id}; actual.links = {**actual.links, 'closes_plan': planned.id}
    save_revision(db, user, planned); save_revision(db, user, actual)
    log(db, user, 'cash.plan_settled', {'plan_id': planned.id, 'actual_id': actual.id}); commit(db)
    return {'id': planned.id, 'version': planned.version}
