"""Append-only internal evidence for supply-date risk; no financial payload."""
from datetime import date, datetime
from sqlalchemy import Date, DateTime, Integer, JSON, String, UniqueConstraint, Index, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, now


class SupplyRiskEvidence(Base):
    __tablename__ = 'supply_risk_evidence'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'order_id', 'order_version', 'business_date', 'source_hash', name='uq_supply_risk_source'),
        Index('ix_supply_risk_history', 'tenant_id', 'order_id', 'created_at', 'id'),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, index=True)
    order_id: Mapped[str] = mapped_column(String)
    sku_id: Mapped[str] = mapped_column(String)
    order_version: Mapped[int] = mapped_column(Integer)
    business_date: Mapped[date] = mapped_column(Date)
    previous_on: Mapped[date] = mapped_column(Date)
    expected_on: Mapped[date] = mapped_column(Date)
    horizon_days: Mapped[int] = mapped_column(Integer)
    source_hash: Mapped[str] = mapped_column(String(64))
    preview_hash: Mapped[str] = mapped_column(String(64))
    source_snapshot: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(40))
    origin: Mapped[str] = mapped_column(String(30))
    actor: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


def immutable(*_):
    raise ValueError('Supply risk evidence is append-only')


event.listen(SupplyRiskEvidence, 'before_update', immutable)
event.listen(SupplyRiskEvidence, 'before_delete', immutable)
