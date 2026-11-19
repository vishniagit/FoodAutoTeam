"""Local supplier sample workflow; no purchase or external shipment side effects."""
from datetime import date
from sqlalchemy import JSON, Date, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class SupplierSample(Entity, Base):
    __tablename__ = 'supplier_samples'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key'),)
    supplier_id: Mapped[str | None] = mapped_column(String)
    sku_id: Mapped[str | None] = mapped_column(String)
    assignee_id: Mapped[str | None] = mapped_column(String, nullable=True)
    request_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    quantity: Mapped[int] = mapped_column(Integer)
    due_on: Mapped[date] = mapped_column(Date)
    criteria: Mapped[list] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(String(4000), default='')
    tracking: Mapped[str] = mapped_column(String(200), default='')
    status: Mapped[str] = mapped_column(String(30), default='requested')
    evaluation: Mapped[dict] = mapped_column(JSON, default=dict)
    decision_reason: Mapped[str] = mapped_column(String(2000), default='')
    decided_by: Mapped[str | None] = mapped_column(String, nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
