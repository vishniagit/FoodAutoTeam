"""Manual immutable structural catalog-quality observations."""
from datetime import date, datetime
from sqlalchemy import Date, DateTime, Index, JSON, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base


class CatalogQualitySnapshot(Base):
    __tablename__ = 'catalog_quality_snapshots'
    __table_args__ = (
        UniqueConstraint('tenant_id','business_date','algorithm','source_hash',name='uq_catalog_quality_point'),
        Index('ix_catalog_quality_history','tenant_id','created_at','id'),
        Index('ix_catalog_quality_weeks','tenant_id','week_start','created_at','id'),
    )
    id: Mapped[str] = mapped_column(String,primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String,index=True)
    business_date: Mapped[date] = mapped_column(Date)
    week_start: Mapped[date] = mapped_column(Date)
    timezone: Mapped[str] = mapped_column(String(40))
    source_hash: Mapped[str] = mapped_column(String(64))
    cohort_hash: Mapped[str] = mapped_column(String(64))
    algorithm: Mapped[str] = mapped_column(String(60))
    state: Mapped[str] = mapped_column(String(40))
    point: Mapped[dict] = mapped_column(JSON)
    source_summary: Mapped[dict] = mapped_column(JSON)
    actor: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def immutable(*_):
    raise ValueError('Catalog quality snapshots are append-only')


event.listen(CatalogQualitySnapshot,'before_update',immutable)
event.listen(CatalogQualitySnapshot,'before_delete',immutable)
