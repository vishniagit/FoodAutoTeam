"""Manual lot landed-cost evidence, separate from financial posting."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Date, DateTime, Integer, JSON, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class LotCost(Entity, Base):
    __tablename__ = 'lot_costs'
    __table_args__ = (UniqueConstraint('tenant_id', 'receipt_id'),)
    receipt_id: Mapped[str] = mapped_column(String, index=True)
    currency: Mapped[str] = mapped_column(String(3), default='RUB')
    effective_on: Mapped[date] = mapped_column(Date)
    base_cost_source: Mapped[str] = mapped_column(String(500))
    charges: Mapped[list] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(String(2000), default='')
    basis: Mapped[dict] = mapped_column(JSON)
    calculation: Mapped[dict] = mapped_column(JSON)
    total_cost: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    version: Mapped[int] = mapped_column(Integer, default=1)
    creator: Mapped[str] = mapped_column(String)
    finalized_by: Mapped[str | None] = mapped_column(String, nullable=True)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LotCostRevision(Entity, Base):
    __tablename__ = 'lot_cost_revisions'
    __table_args__ = (UniqueConstraint('tenant_id','cost_id','version'),)
    cost_id: Mapped[str] = mapped_column(String, index=True)
    version: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String)
    snapshot: Mapped[dict] = mapped_column(JSON)
