"""Selected competitors, manual price floors and append-only observations."""
from datetime import datetime
from decimal import Decimal
from sqlalchemy import Boolean, DateTime, Index, Integer, Numeric, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity, now


class CompetitionWatch(Entity, Base):
    __tablename__ = 'competition_watches'
    __table_args__ = (UniqueConstraint('tenant_id', 'source_key', name='uq_competition_watch_source'),)
    offer_id: Mapped[str] = mapped_column(String)
    source_key: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(10))
    seller: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(1500))
    region: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(10))
    own_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    rival_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class CompetitionObservation(Entity, Base):
    __tablename__ = 'competition_observations'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key', name='uq_competition_observation_request'),
                     Index('ix_competition_observation_history', 'tenant_id', 'watch_id', 'observed_at', 'id'))
    watch_id: Mapped[str] = mapped_column(String)
    request_key: Mapped[str] = mapped_column(String(120))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    price: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    own_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    delivery: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    available: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    condition: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(1000), default='')
    actor: Mapped[str] = mapped_column(String(200))


class CompetitionFloor(Entity, Base):
    __tablename__ = 'competition_floors'
    __table_args__ = (UniqueConstraint('tenant_id', 'offer_id', name='uq_competition_floor_offer'),)
    offer_id: Mapped[str] = mapped_column(String)
    price: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    source_note: Mapped[str] = mapped_column(String(1000))
    version: Mapped[int] = mapped_column(Integer, default=1)


def immutable(*_):
    raise ValueError('Price observations are append-only')


event.listen(CompetitionObservation, 'before_update', immutable)
event.listen(CompetitionObservation, 'before_delete', immutable)
