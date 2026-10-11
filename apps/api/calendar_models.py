from sqlalchemy import Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class BusinessCalendar(Entity, Base):
    __tablename__ = 'business_calendars'
    __table_args__ = (UniqueConstraint('tenant_id'),)
    timezone: Mapped[str] = mapped_column(String(40), default='Europe/Moscow')
    workweek: Mapped[list] = mapped_column(JSON, default=lambda: [0, 1, 2, 3, 4])
    start_minute: Mapped[int] = mapped_column(Integer, default=540)
    end_minute: Mapped[int] = mapped_column(Integer, default=1080)
    overrides: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)
