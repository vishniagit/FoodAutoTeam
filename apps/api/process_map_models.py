from datetime import datetime
from uuid import uuid4
from sqlalchemy import DateTime, Integer, JSON, String, Text, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity, now


class ProcessMap(Entity, Base):
    __tablename__ = 'process_maps'
    __table_args__ = (UniqueConstraint('tenant_id', 'idempotency_key'),)
    title: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=1)
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    creator: Mapped[str] = mapped_column(String)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    fingerprint: Mapped[str] = mapped_column(String(64))


class ProcessMapVersion(Base):
    __tablename__ = 'process_map_versions'
    __table_args__ = (UniqueConstraint('tenant_id', 'map_id', 'number'),
                      UniqueConstraint('tenant_id', 'map_id', 'idempotency_key'))
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String, index=True)
    map_id: Mapped[str] = mapped_column(String, index=True)
    number: Mapped[int] = mapped_column(Integer)
    source_xml: Mapped[str] = mapped_column(Text)
    source_sha256: Mapped[str] = mapped_column(String(64))
    source_note: Mapped[str] = mapped_column(String(2000))
    normalized: Mapped[dict] = mapped_column(JSON)
    lane_roles: Mapped[dict] = mapped_column(JSON)
    mappings: Mapped[list] = mapped_column(JSON)
    fingerprint: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    created_by: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


@event.listens_for(ProcessMapVersion, 'before_update')
@event.listens_for(ProcessMapVersion, 'before_delete')
def immutable_version(_mapper, _connection, _target):
    # Direct SQL protection is installed by the migration, not by metadata.create_all.
    raise ValueError('Версия карты неизменяема; создайте новую версию')
