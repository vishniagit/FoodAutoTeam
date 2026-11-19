"""Versioned launch estimates, operational milestones and immutable evidence."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, JSON, Numeric, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Entity


class LaunchPlan(Entity, Base):
    __tablename__ = 'assortment_launch_plans'
    __table_args__ = (UniqueConstraint('tenant_id', 'decision_id'),)

    decision_id: Mapped[str] = mapped_column(ForeignKey('assortment_decisions.id'))
    idea_id: Mapped[str] = mapped_column(ForeignKey('ideas.id'), index=True)
    idea_version: Mapped[int]
    launched_on: Mapped[date | None] = mapped_column(Date)
    dossier_id: Mapped[str | None] = mapped_column(ForeignKey('development_dossiers.id'), index=True)
    forecast: Mapped[dict] = mapped_column(JSON, default=dict)
    estimate: Mapped[dict] = mapped_column(JSON, default=dict)
    estimate_version: Mapped[int] = mapped_column(default=0)
    confirmed_by: Mapped[str | None] = mapped_column(String)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(default=1)


class LaunchMilestone(Entity, Base):
    __tablename__ = 'assortment_launch_milestones'
    __table_args__ = (UniqueConstraint('tenant_id', 'plan_id', 'kind'),)

    plan_id: Mapped[str] = mapped_column(ForeignKey('assortment_launch_plans.id'))
    kind: Mapped[str] = mapped_column(String(40))
    role: Mapped[str] = mapped_column(String(40))
    assignee_id: Mapped[str | None] = mapped_column(ForeignKey('employees.id'))
    due_on: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(String(2000), default='')
    status: Mapped[str] = mapped_column(String(20), default='open')
    task_id: Mapped[str] = mapped_column(ForeignKey('tasks.id'))
    version: Mapped[int] = mapped_column(default=1)


class LaunchExpense(Entity, Base):
    __tablename__ = 'assortment_launch_expenses'
    __table_args__ = (UniqueConstraint('tenant_id', 'source_id'),)

    plan_id: Mapped[str] = mapped_column(ForeignKey('assortment_launch_plans.id'), index=True)
    article: Mapped[str] = mapped_column(String(30))
    source_id: Mapped[str] = mapped_column(ForeignKey('opex_entries.id'))
    order_id: Mapped[str | None] = mapped_column(ForeignKey('purchase_orders.id'))


class LaunchOverage(Entity, Base):
    __tablename__ = 'assortment_launch_overages'

    plan_id: Mapped[str] = mapped_column(ForeignKey('assortment_launch_plans.id'), index=True)
    estimate_version: Mapped[int]
    fingerprint: Mapped[str] = mapped_column(String(64))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    details: Mapped[dict] = mapped_column(JSON)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default='requested')
    version: Mapped[int] = mapped_column(default=1)


class LaunchReview(Entity, Base):
    __tablename__ = 'assortment_launch_reviews'
    __table_args__ = (UniqueConstraint('tenant_id', 'plan_id', 'days', 'fingerprint'),)

    plan_id: Mapped[str] = mapped_column(ForeignKey('assortment_launch_plans.id'))
    days: Mapped[int]
    fingerprint: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    author: Mapped[str] = mapped_column(String(200))


def immutable(*_):
    raise ValueError('Доказательства запуска дополняются новыми записями')


for model in (LaunchReview, LaunchOverage):
    event.listen(model, 'before_update', immutable)
    event.listen(model, 'before_delete', immutable)
