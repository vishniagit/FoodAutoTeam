"""Optional tenant gates and immutable evidence of a review used for an action."""
from sqlalchemy import Boolean, Integer, JSON, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from decimal import Decimal
from .models import Base, Entity


class ApprovalPolicy(Entity, Base):
    __tablename__ = 'approval_policies'
    __table_args__ = (UniqueConstraint('tenant_id', 'object_type'),)
    object_type: Mapped[str] = mapped_column(String(40))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    forbid_self_decision: Mapped[bool] = mapped_column(Boolean, default=lambda context: context.get_current_parameters().get('object_type') in ('price_change', 'expense_request', 'purchase_order'))
    roles: Mapped[list] = mapped_column(JSON, default=lambda: ['head'])
    mode: Mapped[str] = mapped_column(String(20), default='sequential')
    amount_threshold: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    change_pct_threshold: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    threshold_roles: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)


class ApprovalExecution(Entity, Base):
    __tablename__ = 'approval_executions'
    __table_args__ = (UniqueConstraint('tenant_id', 'approval_id'),)
    approval_id: Mapped[str] = mapped_column(String, index=True)
    object_type: Mapped[str] = mapped_column(String(40))
    object_id: Mapped[str] = mapped_column(String)
    object_version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(80))
    actor: Mapped[str] = mapped_column(String)
    policy_snapshot: Mapped[dict] = mapped_column(JSON)
    object_snapshot: Mapped[dict] = mapped_column(JSON)


class ApprovalPolicyBinding(Entity, Base):
    __tablename__ = 'approval_policy_bindings'
    __table_args__ = (UniqueConstraint('tenant_id', 'approval_id'),)
    approval_id: Mapped[str] = mapped_column(String, index=True)
    policy_version: Mapped[int] = mapped_column(Integer)
    requirements: Mapped[dict] = mapped_column(JSON)
