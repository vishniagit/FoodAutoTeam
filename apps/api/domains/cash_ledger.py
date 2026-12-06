"""Cash operations, private bank previews, classifications and reconciliation."""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from ..opex_models import CashAccount, CashImport, CashRule
from ..security import db_session, require
from ..services import cash_ledger as service, cash_import as reader
from ..services import cash_categories, cash_rules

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


def commit(db):
    from sqlalchemy.exc import IntegrityError
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Данные уже записаны или изменились — обновите') from None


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


def create(body: Operation, user=Depends(require('finance.write')), db=Depends(db_session)):
    row = service.write(db, user, body); commit(db); return service.present(row)


def history(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    service.owned(db, user, identity, include_deleted=True)
    from ..cash_audit_models import CashEntryRevision
    rows = db.scalars(select(CashEntryRevision).where(CashEntryRevision.tenant_id == user['tenant_id'], CashEntryRevision.entry_id == identity)
        .order_by(CashEntryRevision.entry_version.desc()).limit(100))
    payroll = service.can_payroll(db, user)
    return {'items': [{'version': r.entry_version, 'snapshot': r.snapshot, 'created_at': r.created_at} for r in rows
        if payroll or not (r.snapshot.get('kind') == 'salary' or r.snapshot.get('category_code') == 'salary'
            or (r.snapshot.get('review') and r.snapshot.get('source', {}).get('document')))]}


def imports(user=Depends(require('finance.read')), db=Depends(db_session)):
    rows = db.scalars(service.workbook_imports(user['tenant_id']).order_by(CashImport.created_at.desc()).limit(30))
    return {'items': [service.preview_summary(db, user, r) for r in rows]}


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


def label_values(body):
    return {**body.model_dump(exclude={'preview_hash', 'source_id'}), 'source_id': str(body.source_id) if body.source_id else None}


def label_rule(body: LabelRule, user=Depends(require('finance.write')), db=Depends(db_session)):
    """Map an article name from the owner's workbook to a system article for all its operations."""
    result = cash_rules.save(db, user, **label_values(body), preview_hash=body.preview_hash); commit(db)
    return result


def payout_channel(row):
    from ..services.bank_statements import PROVIDERS
    bank_provider = (row.source or {}).get('bank_provider')
    if bank_provider:
        return PROVIDERS.get(bank_provider)
    text = reader.normalize(row.counterparty)
    if 'рвб' in text or 'вайлдберриз' in text: return 'WB'
    if 'озон' in text or 'инт решения' in text or 'интернет решения' in text: return 'Ozon'
    return None
