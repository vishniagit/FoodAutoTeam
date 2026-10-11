"""Local immutable materialized snapshots and explicit manual source freshness."""
from datetime import date, datetime
from sqlalchemy import Date, DateTime, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class AnalyticsSnapshot(Entity, Base):
    __tablename__ = 'analytics_snapshots'
    __table_args__ = (UniqueConstraint('tenant_id','kind','start','end','calculation_version','input_hash'),)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    calculation_version: Mapped[int] = mapped_column(Integer, default=1)
    input_hash: Mapped[str] = mapped_column(String(64))
    inputs: Mapped[dict] = mapped_column(JSON)
    sources: Mapped[list] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    creator: Mapped[str] = mapped_column(String)


class DataSourceFreshness(Entity, Base):
    __tablename__ = 'data_source_freshness'
    __table_args__ = (UniqueConstraint('tenant_id','source_key'),)
    source_key: Mapped[str] = mapped_column(String(80))
    expected_interval_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    declared_as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_note: Mapped[str] = mapped_column(String(2000))
    version: Mapped[int] = mapped_column(Integer, default=1)
