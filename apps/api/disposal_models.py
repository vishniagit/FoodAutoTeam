"""Internal, approved inventory write-offs; no external disposal action."""
from sqlalchemy import JSON, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class InventoryDisposal(Entity, Base):
    __tablename__ = 'inventory_disposals'
    __table_args__ = (UniqueConstraint('tenant_id', 'reference'),)
    receipt_id: Mapped[str] = mapped_column(String)
    sku_id: Mapped[str] = mapped_column(String)
    reference: Mapped[str] = mapped_column(String(120))
    quantity: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(2000))
    disposition: Mapped[str] = mapped_column(String(30))
    receipt_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default='pending')
    decision_reason: Mapped[str] = mapped_column(String(2000), default='')
    approved_by: Mapped[str | None] = mapped_column(String, nullable=True)
    execution_reference: Mapped[str] = mapped_column(String(200), default='')
    executed_by: Mapped[str | None] = mapped_column(String, nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
