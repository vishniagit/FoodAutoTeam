"""RFQs and private quote revisions before a candidate has a supplier and SKU."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, JSON, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity


def active_index(name, predicate, *fields):
    return Index(name, *fields, unique=True, sqlite_where=text(predicate), postgresql_where=text(predicate))


class SupplierIdeaRFQ(Entity, Base):
    __tablename__ = 'supplier_idea_rfqs'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'request_key', name='uq_idea_rfq_request'),
        Index('ix_idea_rfq_brief', 'tenant_id', 'brief_id'),
        active_index('uq_idea_rfq_active', "status IN ('draft', 'sent', 'answered')", 'brief_id', 'candidate_id'),
    )

    brief_id: Mapped[str] = mapped_column(ForeignKey('supplier_research_briefs.id'))
    shortlist_id: Mapped[str] = mapped_column(ForeignKey('supplier_research_shortlists.id'))
    candidate_id: Mapped[str] = mapped_column(ForeignKey('discovery_candidates.id'))
    candidate_name: Mapped[str] = mapped_column(String(300))
    linked_rfq_id: Mapped[str | None] = mapped_column(ForeignKey('rfq_requests.id'))
    target: Mapped[dict] = mapped_column(JSON)
    idea_min_margin_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    sample_units: Mapped[int | None]
    deadline: Mapped[date] = mapped_column(Date)
    subject: Mapped[str] = mapped_column(String(500))
    letter: Mapped[str] = mapped_column(Text)
    letter_hash: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    version: Mapped[int] = mapped_column(default=1)
    request_key: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))


class SupplierIdeaRFQEvent(Entity, Base):
    __tablename__ = 'supplier_idea_rfq_events'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'request_key', name='uq_idea_rfq_event_request'),
        Index('ix_idea_rfq_event_history', 'rfq_id', 'occurred_at'),
    )

    rfq_id: Mapped[str] = mapped_column(ForeignKey('supplier_idea_rfqs.id'))
    offer_id: Mapped[str | None] = mapped_column(ForeignKey('supplier_offer_versions.id'))
    kind: Mapped[str] = mapped_column(String(20))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    party: Mapped[str | None] = mapped_column(String(250))
    channel: Mapped[str | None] = mapped_column(String(80))
    note: Mapped[str | None] = mapped_column(String(1500))
    letter_hash: Mapped[str | None] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String)
    request_key: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))


class SupplierOfferVersion(Entity, Base):
    __tablename__ = 'supplier_offer_versions'
    __table_args__ = (
        CheckConstraint('(idea_rfq_id IS NULL) <> (rfq_id IS NULL)', name='ck_supplier_offer_one_parent'),
        UniqueConstraint('idea_rfq_id', 'revision', name='uq_supplier_offer_revision'),
        UniqueConstraint('rfq_id', 'revision', name='uq_supplier_offer_existing_revision'),
        UniqueConstraint('tenant_id', 'request_key', name='uq_supplier_offer_request'),
        active_index('uq_supplier_offer_draft', "status = 'draft' AND idea_rfq_id IS NOT NULL", 'idea_rfq_id'),
        active_index('uq_supplier_offer_confirmed', "status = 'confirmed' AND idea_rfq_id IS NOT NULL", 'idea_rfq_id'),
    )

    idea_rfq_id: Mapped[str | None] = mapped_column(ForeignKey('supplier_idea_rfqs.id'))
    rfq_id: Mapped[str | None] = mapped_column(ForeignKey('rfq_requests.id'))
    candidate_id: Mapped[str] = mapped_column(ForeignKey('discovery_candidates.id'))
    attachment_id: Mapped[str | None] = mapped_column(ForeignKey('attachments.id'))
    linked_supplier_quote_id: Mapped[str | None] = mapped_column(ForeignKey('supplier_quotes.id'))
    revision: Mapped[int]
    version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    source: Mapped[str | None] = mapped_column(String(500))
    terms: Mapped[dict] = mapped_column(JSON, default=dict)
    document: Mapped[dict | None] = mapped_column(JSON)
    finance: Mapped[dict | None] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String)
    confirmed_by: Mapped[str | None] = mapped_column(String)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finance_by: Mapped[str | None] = mapped_column(String)
    finance_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_key: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))
