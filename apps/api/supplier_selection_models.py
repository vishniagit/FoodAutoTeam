"""Supplier selection history and idea references for the existing sample workflow."""
from decimal import Decimal

from sqlalchemy import ForeignKey, Index, JSON, Numeric, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity


class SupplierSelectionDecision(Entity, Base):
    __tablename__ = 'supplier_selection_decisions'
    __table_args__ = (
        Index('uq_supplier_selection_current', 'tenant_id', 'scope_id', 'assignment', unique=True,
              sqlite_where=text('is_current'), postgresql_where=text('is_current')),
    )

    scope_id: Mapped[str] = mapped_column(String)
    plan_id: Mapped[str | None] = mapped_column(ForeignKey('assortment_launch_plans.id'))
    idea_id: Mapped[str] = mapped_column(ForeignKey('ideas.id'))
    idea_version: Mapped[int]
    candidate_id: Mapped[str] = mapped_column(ForeignKey('discovery_candidates.id'))
    candidate_version: Mapped[int]
    offer_id: Mapped[str] = mapped_column(ForeignKey('supplier_offer_versions.id'))
    offer_version: Mapped[int]
    sample_id: Mapped[str | None] = mapped_column(ForeignKey('supplier_samples.id'))
    committee_decision_id: Mapped[str | None] = mapped_column(ForeignKey('assortment_decisions.id'))
    supplier_id: Mapped[str] = mapped_column(ForeignKey('suppliers.id'))
    sku_id: Mapped[str | None] = mapped_column(ForeignKey('skus.id'))
    binding_id: Mapped[str | None] = mapped_column(ForeignKey('supplier_sku_conditions.id'))
    previous_id: Mapped[str | None] = mapped_column(ForeignKey('supplier_selection_decisions.id'))
    assignment: Mapped[str] = mapped_column(String(10))
    actor: Mapped[str] = mapped_column(String)
    reason: Mapped[str] = mapped_column(String(2000))
    is_current: Mapped[bool] = mapped_column(default=True)
    version: Mapped[int] = mapped_column(default=1)
    basis: Mapped[dict] = mapped_column(JSON)


class SupplierSampleSourcing(Entity, Base):
    __tablename__ = 'supplier_sample_sourcing'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'sample_id'),
        UniqueConstraint('tenant_id', 'order_id'),
        Index('ix_sample_sourcing_offer', 'tenant_id', 'offer_id'),
        Index('ix_sample_sourcing_plan', 'tenant_id', 'plan_id'),
    )

    sample_id: Mapped[str] = mapped_column(ForeignKey('supplier_samples.id'))
    idea_id: Mapped[str] = mapped_column(ForeignKey('ideas.id'))
    plan_id: Mapped[str | None] = mapped_column(ForeignKey('assortment_launch_plans.id'))
    candidate_id: Mapped[str] = mapped_column(ForeignKey('discovery_candidates.id'))
    offer_id: Mapped[str] = mapped_column(ForeignKey('supplier_offer_versions.id'))
    offer_version: Mapped[int]
    kind: Mapped[str] = mapped_column(String(10))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    funded: Mapped[bool] = mapped_column(default=False)
    lot: Mapped[str | None] = mapped_column(String(200))
    quality_id: Mapped[str | None] = mapped_column(String)
    tasters: Mapped[list] = mapped_column(JSON, default=list)
    reviews: Mapped[dict] = mapped_column(JSON, default=dict)
    order_id: Mapped[str | None] = mapped_column(ForeignKey('purchase_orders.id'))


class SupplierSelectionCommand(Entity, Base):
    __tablename__ = 'supplier_selection_commands'
    __table_args__ = (UniqueConstraint('tenant_id', 'request_key'),)

    request_key: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON)
