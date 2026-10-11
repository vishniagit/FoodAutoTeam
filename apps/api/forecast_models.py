"""Frozen forecast inputs with separately versioned human decisions."""
from sqlalchemy import Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class ForecastDecision(Entity, Base):
    __tablename__ = 'forecast_decisions'
    sku_id: Mapped[str] = mapped_column(String)
    supplier_id: Mapped[str | None] = mapped_column(String, nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    algorithm_version: Mapped[str] = mapped_column(String(30), default='weighted56-v1')
    input_snapshot: Mapped[dict] = mapped_column(JSON)
    result_snapshot: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    selected_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(String(2000), default='')
    decided_by: Mapped[str | None] = mapped_column(String, nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
