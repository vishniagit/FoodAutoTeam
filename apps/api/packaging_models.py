"""Versioned internal vector labels; approval isn't a regulatory certification."""
from sqlalchemy import Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class PackagingLabel(Entity, Base):
    __tablename__ = 'packaging_labels'
    sku_id: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String(200))
    width_mm: Mapped[int] = mapped_column(Integer)
    height_mm: Mapped[int] = mapped_column(Integer)
    source_snapshot: Mapped[dict] = mapped_column(JSON)
    svg: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    approved_by: Mapped[str | None] = mapped_column(String, nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
