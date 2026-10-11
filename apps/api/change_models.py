from decimal import Decimal
from sqlalchemy import Integer, JSON, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class ChangeFields:
    title: Mapped[str] = mapped_column(String(200))
    sku_id: Mapped[str] = mapped_column(String)
    system: Mapped[str] = mapped_column(String(20))
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    source_snapshot: Mapped[dict] = mapped_column(JSON)
    limits_snapshot: Mapped[dict] = mapped_column(JSON)
    baseline_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    change_pct: Mapped[Decimal | None] = mapped_column(Numeric(30, 8), nullable=True)
    source_note: Mapped[str] = mapped_column(String(2000))
    status: Mapped[str] = mapped_column(String(30), default='draft')
    reason: Mapped[str] = mapped_column(String(2000), default='')
    actor: Mapped[str] = mapped_column(String)
    rollback_of: Mapped[str | None] = mapped_column(String, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(120))
    request_hash: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)


class PriceChange(ChangeFields, Entity, Base):
    __tablename__ = 'price_change_reviews'
    __table_args__ = (UniqueConstraint('tenant_id', 'idempotency_key'),)
    external_change_id: Mapped[str | None] = mapped_column(String, nullable=True)
    economics_evidence_id: Mapped[str | None] = mapped_column(String, nullable=True)


class AdvertisingChange(ChangeFields, Entity, Base):
    __tablename__ = 'advertising_change_reviews'
    __table_args__ = (UniqueConstraint('tenant_id', 'idempotency_key'),)
    campaign: Mapped[str] = mapped_column(String(150))


class AdvertisingPolicy(Entity, Base):
    __tablename__ = 'advertising_control_policies'
    __table_args__ = (UniqueConstraint('tenant_id', 'sku_id', 'system', 'campaign'),)
    sku_id: Mapped[str] = mapped_column(String)
    system: Mapped[str] = mapped_column(String(20))
    campaign: Mapped[str] = mapped_column(String(150))
    baseline_budget: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    budget_ceiling: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    source_note: Mapped[str] = mapped_column(String(2000))
    version: Mapped[int] = mapped_column(Integer, default=1)
