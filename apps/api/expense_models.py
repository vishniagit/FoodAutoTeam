"""Versioned expense requests, immutable recognition and payment attribution."""
from datetime import date
from decimal import Decimal
from sqlalchemy import Boolean, Date, Integer, JSON, Numeric, String, UniqueConstraint, Index, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class ExpenseRequest(Entity,Base):
    __tablename__='expense_requests'
    __table_args__=(Index('ix_expense_requests_page','tenant_id','created_at','id'),)
    version:Mapped[int]=mapped_column(Integer,default=1)
    terms_version:Mapped[int]=mapped_column(Integer,default=1)
    status:Mapped[str]=mapped_column(String(20),default='draft')
    title:Mapped[str]=mapped_column(String(200))
    counterparty:Mapped[str]=mapped_column(String(300))
    amount:Mapped[Decimal]=mapped_column(Numeric(18,2))
    currency:Mapped[str]=mapped_column(String(3),default='RUB')
    pnl_code:Mapped[str]=mapped_column(String(60))
    allocations:Mapped[list]=mapped_column(JSON)
    payment_schedule:Mapped[list]=mapped_column(JSON)
    source_note:Mapped[str]=mapped_column(String(2000))
    documents:Mapped[list]=mapped_column(JSON)
    is_payroll:Mapped[bool]=mapped_column(Boolean,default=False)
    correction_of:Mapped[str|None]=mapped_column(String,nullable=True)
    approval_id:Mapped[str|None]=mapped_column(String,nullable=True)
    confirmed_version:Mapped[int|None]=mapped_column(Integer,nullable=True)
    created_by:Mapped[str]=mapped_column(String(200))


class ExpenseRevision(Entity,Base):
    __tablename__='expense_revisions'
    __table_args__=(UniqueConstraint('tenant_id','request_key',name='uq_expense_revision_key'),
        UniqueConstraint('tenant_id','request_id','revision',name='uq_expense_revision_version'))
    request_id:Mapped[str]=mapped_column(String,index=True)
    revision:Mapped[int]=mapped_column(Integer)
    request_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    action:Mapped[str]=mapped_column(String(30))
    reason:Mapped[str]=mapped_column(String(2000))
    snapshot:Mapped[dict]=mapped_column(JSON)
    fingerprint:Mapped[str]=mapped_column(String(64))
    created_by:Mapped[str]=mapped_column(String(200))


class ExpenseAccrual(Entity,Base):
    __tablename__='expense_accruals'
    __table_args__=(UniqueConstraint('tenant_id','request_id','request_version','period',name='uq_expense_accrual_period'),
        Index('ix_expense_accrual_period','tenant_id','period','pnl_code'))
    request_id:Mapped[str]=mapped_column(String,index=True)
    request_version:Mapped[int]=mapped_column(Integer)
    period:Mapped[date]=mapped_column(Date)
    pnl_code:Mapped[str]=mapped_column(String(60))
    amount:Mapped[Decimal]=mapped_column(Numeric(18,2))
    reference:Mapped[str]=mapped_column(String(2000))
    snapshot:Mapped[dict]=mapped_column(JSON)
    fingerprint:Mapped[str]=mapped_column(String(64))
    created_by:Mapped[str]=mapped_column(String(200))


class ExpensePaymentAllocation(Entity,Base):
    __tablename__='expense_payment_allocations'
    __table_args__=(Index('ix_expense_payment_cash','tenant_id','cash_entry_id'),)
    request_id:Mapped[str]=mapped_column(String,index=True)
    cash_entry_id:Mapped[str]=mapped_column(String)
    cash_version:Mapped[int]=mapped_column(Integer)
    cash_source_hash:Mapped[str]=mapped_column(String(64))
    amount:Mapped[Decimal]=mapped_column(Numeric(18,2))
    paid_on:Mapped[date]=mapped_column(Date)
    stage_id:Mapped[str|None]=mapped_column(String(60),nullable=True)
    reason:Mapped[str]=mapped_column(String(2000))
    created_by:Mapped[str]=mapped_column(String(200))


class ExpensePaymentVoid(Entity,Base):
    __tablename__='expense_payment_voids'
    __table_args__=(UniqueConstraint('tenant_id','allocation_id',name='uq_expense_payment_void'),)
    request_id:Mapped[str]=mapped_column(String,index=True)
    allocation_id:Mapped[str]=mapped_column(String)
    reason:Mapped[str]=mapped_column(String(2000))
    created_by:Mapped[str]=mapped_column(String(200))


def immutable(*_):raise ValueError('Expense evidence is append-only')
for model in (ExpenseRevision,ExpenseAccrual,ExpensePaymentAllocation,ExpensePaymentVoid):
    event.listen(model,'before_update',immutable);event.listen(model,'before_delete',immutable)
