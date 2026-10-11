from datetime import date
from sqlalchemy import Date, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class OnboardingConfirmation(Entity, Base):
    __tablename__ = 'onboarding_confirmations'
    __table_args__ = (UniqueConstraint('tenant_id', 'key'),)
    key: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default='pending')
    source_note: Mapped[str] = mapped_column(String(2000))
    evidence_note: Mapped[str] = mapped_column(String(4000))
    observed_on: Mapped[date] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    actor: Mapped[str] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer, default=1)
