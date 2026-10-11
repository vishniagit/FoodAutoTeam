from sqlalchemy import Boolean, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class NotificationPreference(Entity, Base):
    __tablename__ = 'notification_preferences'
    __table_args__ = (UniqueConstraint('tenant_id', 'subject'),)
    subject: Mapped[str] = mapped_column(String(200))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    kinds: Mapped[list] = mapped_column(JSON)
    timezone: Mapped[str] = mapped_column(String(40), default='Europe/Moscow')
    quiet_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quiet_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
