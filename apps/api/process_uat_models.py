"""Immutable manual UAT plans and append-only per-case attestations."""
from datetime import datetime
from sqlalchemy import DateTime, Index, Integer, JSON, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, now


class ProcessUATPlan(Base):
    __tablename__ = 'process_uat_plans'
    __table_args__ = (UniqueConstraint('tenant_id', 'idempotency_key', name='uq_process_uat_plan_key'),
        Index('ix_process_uat_plan_history', 'tenant_id', 'role', 'created_at', 'id'))
    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, index=True)
    map_id: Mapped[str] = mapped_column(String)
    map_version_id: Mapped[str] = mapped_column(String)
    map_number: Mapped[int] = mapped_column(Integer)
    map_head_version: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    source_note: Mapped[str] = mapped_column(String(500))
    plan_fingerprint: Mapped[str] = mapped_column(String(64))
    source_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    bindings: Mapped[dict] = mapped_column(JSON)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    payload_hash: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ProcessUATEvidence(Base):
    __tablename__ = 'process_uat_evidence'
    __table_args__ = (UniqueConstraint('tenant_id', 'idempotency_key', name='uq_process_uat_evidence_key'),
        UniqueConstraint('tenant_id', 'plan_id', 'case_id', 'sequence', name='uq_process_uat_case_sequence'),
        Index('ix_process_uat_evidence_history', 'tenant_id', 'plan_id', 'created_at', 'id'),
        Index('ix_process_uat_case_history', 'tenant_id', 'plan_id', 'case_id', 'sequence'))
    id: Mapped[str] = mapped_column(String, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String, index=True)
    plan_id: Mapped[str] = mapped_column(String)
    case_id: Mapped[str] = mapped_column(String(120))
    sequence: Mapped[int] = mapped_column(Integer)
    verdict: Mapped[str] = mapped_column(String(20))
    snapshot: Mapped[dict] = mapped_column(JSON)
    evidence_fingerprint: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    payload_hash: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


def immutable(*_):
    raise ValueError('Manual UAT plans and evidence are append-only')


for model in (ProcessUATPlan, ProcessUATEvidence):
    event.listen(model, 'before_update', immutable)
    event.listen(model, 'before_delete', immutable)
