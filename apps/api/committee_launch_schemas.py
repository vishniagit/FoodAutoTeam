"""API contracts for the committee launch workspace."""
from datetime import date, datetime
from typing import Literal

from pydantic import Field

from .committee_schemas import Command, Contract, Identity, Money, Reason

from .services.supplier_selection_projection import SelectionSummary

Article = Literal['samples', 'design', 'documents', 'batch', 'logistics', 'promotion']
Period = Literal[30, 60, 90]


class LaunchEstimate(Command):
    limits: dict[Article, Money] = Field(min_length=6, max_length=6)
    basis: Reason


class LaunchMilestoneEdit(Command):
    due_on: date | None = None
    status: Literal['open', 'in_progress', 'done'] | None = None
    reason: Reason


class LaunchExpenseLink(Command):
    article: Article
    source_id: Identity
    order_id: Identity | None = None


class LaunchOverageRequest(Command):
    order_id: Identity | None = None
    reason: Reason


class LaunchReviewCommand(Command):
    days: Period
    decision: Literal['scale', 'improve', 'stop'] | None = None
    note: Reason


class LaunchLink(Contract):
    title: str
    href: str


class LaunchMilestoneView(Contract):
    kind: str
    label: str
    status: str
    role: str
    assignee: str | None
    due_on: date | None
    reason: str
    version: int
    can_edit: bool
    link: LaunchLink | None


from .services.attention_rules import AttentionSignal


class LaunchBudgetLine(Contract):
    attention: AttentionSignal | None = None
    article: Article
    label: str
    limit: str | None
    committed: str | None
    actual: str | None
    excess: str | None


class LaunchBasis(Contract):
    id: str
    amount: str
    article: Article
    href: str
    day: date
    order_id: str | None = None


class LaunchBudgetView(Contract):
    estimate_version: int
    can_request_overage: bool
    confirmed_by: str | None
    confirmed_at: datetime | None
    basis: str | None
    lines: list[LaunchBudgetLine]
    orders: list[LaunchBasis]
    expenses: list[LaunchBasis]
    draft_orders: list[LaunchBasis]
    overage_id: str | None
    overage_status: str | None


class LaunchMetrics(Contract):
    units: str | None = None
    revenue: str | None = None
    margin: str | None = None


class LaunchReviewChannel(Contract):
    channel: str
    plan: LaunchMetrics
    fact: LaunchMetrics
    missing_days: dict[str, int]
    days_of_stock: str | None = None
    category_margin: str | None = None
    category_missing_days: int | None = None
    category_share_pct: str | None = None


class LaunchReviewView(Contract):
    id: str
    days: Period
    captured_at: datetime
    author: str
    start: date
    end: date
    channels: list[LaunchReviewChannel]
    budget: list[LaunchBudgetLine]
    decision: str | None = None
    note: str | None = None


class LaunchView(Contract):
    supplier_selections: list[SelectionSummary] = Field(default_factory=list)
    id: str
    idea_id: str
    item_id: str
    version: int
    launched_on: date | None
    as_of: date
    milestones: list[LaunchMilestoneView]
    budget: LaunchBudgetView | None
    reviews: list[LaunchReviewView]
    can_estimate: bool
    can_confirm: bool
    can_review: bool

class LaunchExpenseOption(Contract):
    id: str
    day: date
    amount: str
    label: str
