"""General business expenses, deliberately independent of SKUs and channels."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Index, Integer, JSON, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class OpexEntry(Entity, Base):
    __tablename__ = 'opex_entries'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'source_key', name='uq_cash_source_key'),
        CheckConstraint('amount > 0', name='ck_opex_amount_positive'),
        CheckConstraint('version > 0', name='ck_opex_version_positive'),
        Index('ix_opex_active_period', 'tenant_id', 'day', 'id',
              sqlite_where=text('deleted_at IS NULL'), postgresql_where=text('deleted_at IS NULL')),
    )
    day: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    category: Mapped[str] = mapped_column(String(60))
    note: Mapped[str] = mapped_column(String(500), default='')
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[str] = mapped_column(String(200))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # day remains the payment date for the compatible /opex API.
    period: Mapped[date | None] = mapped_column(Date, nullable=True)
    account: Mapped[str] = mapped_column(String(100), default='manual')
    direction: Mapped[str] = mapped_column(String(10), default='out')
    kind: Mapped[str] = mapped_column(String(30), default='opex')
    category_code: Mapped[str] = mapped_column(String(60), default='')
    counterparty: Mapped[str] = mapped_column(String(300), default='')
    vat: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    planned: Mapped[bool] = mapped_column(Boolean, default=False)
    review: Mapped[bool] = mapped_column(Boolean, default=False)
    source_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[dict] = mapped_column(JSON, default=dict)
    links: Mapped[dict] = mapped_column(JSON, default=dict)


class CashAccount(Entity, Base):
    __tablename__ = 'cash_accounts'
    __table_args__ = (UniqueConstraint('tenant_id', 'code'),
                      UniqueConstraint('tenant_id', 'bank_number', name='uq_cash_account_bank_number'))
    code: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(120))
    opening_on: Mapped[date] = mapped_column(Date)
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)
    opening_verified: Mapped[bool] = mapped_column(Boolean, default=True)
    bank_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    bank_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bank_bic: Mapped[str | None] = mapped_column(String(9), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default='RUB', server_default='RUB')
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text('false'))
    statement_through: Mapped[date | None] = mapped_column(Date, nullable=True)


class CashCategory(Entity, Base):
    __tablename__ = 'cash_categories'
    __table_args__ = (UniqueConstraint('tenant_id', 'code'),)
    code: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30))
    direction: Mapped[str] = mapped_column(String(10), default='out', server_default='out')
    pnl_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text('true'))


class CashImport(Entity, Base):
    __tablename__ = 'cash_imports'
    __table_args__ = (UniqueConstraint('tenant_id', 'fingerprint'),)
    fingerprint: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    snapshot: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(200))


class CashRule(Entity, Base):
    __tablename__ = 'cash_rules'
    __table_args__ = (UniqueConstraint('tenant_id', 'match_text'),)
    match_text: Mapped[str] = mapped_column(String(300))
    category_code: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(30))
    version: Mapped[int] = mapped_column(Integer, default=1)


class CashRecurring(Entity, Base):
    __tablename__ = 'cash_recurring'
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    account: Mapped[str] = mapped_column(String(100))
    category_code: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(30))
    day_of_month: Mapped[int] = mapped_column(Integer)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(500), default='')
    version: Mapped[int] = mapped_column(Integer, default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text('true'))
    counterparty: Mapped[str] = mapped_column(String(300), default='', server_default='')


class CashPayrollGrant(Entity, Base):
    """Provisioned for verified identities, never inherited from public demo roles."""
    __tablename__ = 'cash_payroll_grants'
    __table_args__ = (UniqueConstraint('tenant_id', 'subject_hash'),)
    subject_hash: Mapped[str] = mapped_column(String(64))
    source_ref: Mapped[str] = mapped_column(String(200))


class CashPolicy(Entity, Base):
    __tablename__ = 'cash_policies'
    __table_args__ = (UniqueConstraint('tenant_id'),)
    ads_source: Mapped[str] = mapped_column(String(20), default='unresolved')
    version: Mapped[int] = mapped_column(Integer, default=1)


class CashMonthlyPlan(Entity, Base):
    """An accrual-month plan without an invented payment day."""
    __tablename__ = 'cash_monthly_plans'
    __table_args__ = (UniqueConstraint('tenant_id', 'source_key'),)
    period: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    category_code: Mapped[str] = mapped_column(String(60))
    category: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30))
    source_key: Mapped[str] = mapped_column(String(64))
    source: Mapped[dict] = mapped_column(JSON)
    issues: Mapped[list] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    source_id: Mapped[str | None] = mapped_column(String, nullable=True)
