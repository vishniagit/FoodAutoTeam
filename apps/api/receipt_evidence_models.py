"""Append-only manual receipt evidence, not stock movements or external proof."""
from sqlalchemy import event, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class ReceiptEvidence(Entity, Base):
    __tablename__ = 'receipt_evidence'
    __table_args__ = (UniqueConstraint('tenant_id', 'receipt_id', 'idempotency_key', name='uq_receipt_evidence_key'),)
    receipt_id: Mapped[str] = mapped_column(String, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    payload_hash: Mapped[str] = mapped_column(String(64))
    attachment_id: Mapped[str | None] = mapped_column(String, nullable=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(String(2000))
    creator: Mapped[str] = mapped_column(String)


def immutable(*_):
    raise ValueError('Receipt evidence is append-only')


event.listen(ReceiptEvidence, 'before_update', immutable)
event.listen(ReceiptEvidence, 'before_delete', immutable)
