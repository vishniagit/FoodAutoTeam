"""Reviewed workbook aliases and append-only monthly fulfillment norms."""
from datetime import date
from decimal import Decimal
from sqlalchemy import Date, Integer, JSON, Numeric, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity
from .calculation_models import immutable


class UnitArticleLink(Entity, Base):
    __tablename__ = 'unit_article_links'
    __table_args__ = (UniqueConstraint('tenant_id', 'internal_key', name='uq_unit_article_key'),)
    internal_key: Mapped[str] = mapped_column(String(500))
    name: Mapped[str] = mapped_column(String(500))
    onec_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sku_id: Mapped[str | None] = mapped_column(String, nullable=True)
    factor: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=1)
    status: Mapped[str] = mapped_column(String(30), default='pending')
    confidence: Mapped[str] = mapped_column(String(20), default='low')
    evidence: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    decided_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


class FFNorm(Entity, Base):
    __tablename__ = 'ff_norms'
    __table_args__ = (UniqueConstraint('tenant_id', 'source_id', 'identity_key', 'revision', name='uq_ff_norm_revision'),)
    sku_id: Mapped[str] = mapped_column(String)
    month: Mapped[date] = mapped_column(Date)
    normative: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    actual: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    source_id: Mapped[str] = mapped_column(String)
    run_id: Mapped[str] = mapped_column(String)
    identity_key: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(Integer)
    basis: Mapped[dict] = mapped_column(JSON)


event.listen(FFNorm, 'before_update', immutable)
event.listen(FFNorm, 'before_delete', immutable)
