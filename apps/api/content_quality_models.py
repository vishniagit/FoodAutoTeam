from sqlalchemy import Boolean, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class ContentRequirement(Entity, Base):
    __tablename__ = 'content_requirements'
    __table_args__ = (UniqueConstraint('tenant_id', 'channel', 'category'),)
    channel: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(200))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    require_active_sku: Mapped[bool] = mapped_column(Boolean, default=True)
    required_attributes: Mapped[list] = mapped_column(JSON, default=list)
    allowed_values: Mapped[dict] = mapped_column(JSON, default=dict)
    fact_sources: Mapped[dict] = mapped_column(JSON, default=dict)
    source_note: Mapped[str] = mapped_column(String(2000))
    version: Mapped[int] = mapped_column(Integer, default=1)


class ContentModeration(Entity, Base):
    __tablename__ = 'content_moderation'
    __table_args__ = (UniqueConstraint('tenant_id', 'card_id'),)
    card_id: Mapped[str] = mapped_column(String)
    card_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30))
    reference: Mapped[str] = mapped_column(String(300))
    reason: Mapped[str] = mapped_column(String(2000), default='')
    source_note: Mapped[str] = mapped_column(String(2000))
    actor: Mapped[str] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer, default=1)
