from decimal import Decimal
from sqlalchemy import Boolean, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class TaskTimeNorm(Entity, Base):
    __tablename__ = 'task_time_norms'
    __table_args__ = (UniqueConstraint('tenant_id', 'code'),)
    code: Mapped[str] = mapped_column(String(80))
    minutes: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    source_note: Mapped[str] = mapped_column(String(1000))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
