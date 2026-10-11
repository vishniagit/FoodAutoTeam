"""Human-entered supplier contract review, without external signatures."""
from datetime import date
from sqlalchemy import JSON, Date, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class SupplierContract(Entity, Base):
    __tablename__ = 'supplier_contracts'
    supplier_id: Mapped[str] = mapped_column(String)
    reference: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(200))
    terms: Mapped[dict] = mapped_column(JSON)
    source_text: Mapped[str] = mapped_column(Text)
    deviations: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(30), default='draft')
    reason: Mapped[str] = mapped_column(String(2000), default='')
    approved_by: Mapped[str | None] = mapped_column(String, nullable=True)
    signed_reference: Mapped[str] = mapped_column(String(200), default='')
    signed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
