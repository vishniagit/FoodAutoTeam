"""Tenant-scoped explainable ranking policy; no changes to committee scores."""
from sqlalchemy import JSON, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class RadarConfig(Entity, Base):
    __tablename__ = 'radar_configs'
    __table_args__ = (UniqueConstraint('tenant_id'),)
    factors: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
