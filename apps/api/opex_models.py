"""General business expenses, deliberately independent of SKUs and channels."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, Index, Integer, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class OpexEntry(Entity, Base):
    __tablename__ = 'opex_entries'
    __table_args__ = (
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
