"""Mutable import-defect queue and immutable explicit operator decisions."""
from datetime import datetime
from sqlalchemy import DateTime, event, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity, now


class DataDefect(Entity, Base):
    __tablename__ = 'import_defects'
    __table_args__ = (UniqueConstraint('tenant_id','fingerprint',name='uq_import_defect_fingerprint'),
        Index('ix_import_defects_tenant_created_id','tenant_id','created_at','id'))
    fingerprint: Mapped[str] = mapped_column(String(64))
    source_sha256: Mapped[str] = mapped_column(String(64))
    config_hash: Mapped[str] = mapped_column(String(64))
    catalog_hash: Mapped[str] = mapped_column(String(64))
    row_number: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(40))
    details: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20),default='open')
    owner_role: Mapped[str] = mapped_column(String(40),default='product_manager')
    assignee_id: Mapped[str | None] = mapped_column(String,nullable=True)
    task_id: Mapped[str] = mapped_column(String)
    version: Mapped[int] = mapped_column(Integer,default=1)


class DataDefectDecision(Base):
    __tablename__ = 'import_defect_decisions'
    __table_args__ = (UniqueConstraint('tenant_id','defect_id','version',name='uq_import_defect_decision_version'),)
    id: Mapped[str] = mapped_column(String,primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String,index=True)
    defect_id: Mapped[str] = mapped_column(String,index=True)
    version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(20))
    from_status: Mapped[str | None] = mapped_column(String(20),nullable=True)
    to_status: Mapped[str] = mapped_column(String(20))
    owner_role: Mapped[str] = mapped_column(String(40))
    assignee_id: Mapped[str | None] = mapped_column(String,nullable=True)
    reason: Mapped[str] = mapped_column(String(1000))
    actor: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)


def immutable(*_):
    raise ValueError('Import defect decisions are append-only')


event.listen(DataDefectDecision,'before_update',immutable)
event.listen(DataDefectDecision,'before_delete',immutable)
