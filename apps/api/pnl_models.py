"""Monthly managerial P&L drafts, explicit manual inputs and frozen revisions."""
from datetime import date
from decimal import Decimal
from sqlalchemy import Boolean, Date, Integer, JSON, Numeric, String, UniqueConstraint, Index, event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,Entity


class PnlMonth(Entity,Base):
    __tablename__='pnl_months'
    __table_args__=(UniqueConstraint('tenant_id','month',name='uq_pnl_month'),)
    month:Mapped[date]=mapped_column(Date)
    version:Mapped[int]=mapped_column(Integer,default=1)
    status:Mapped[str]=mapped_column(String(20),default='draft')
    settings:Mapped[dict]=mapped_column(JSON,default=dict)
    closed_snapshot:Mapped[dict|None]=mapped_column(JSON,nullable=True)
    budget_version:Mapped[int]=mapped_column(Integer,default=0)
    forecast_version:Mapped[int]=mapped_column(Integer,default=0,server_default='0')


class PnlManualLine(Entity,Base):
    __tablename__='pnl_manual_lines'
    __table_args__=(UniqueConstraint('tenant_id','month_id','code',name='uq_pnl_manual_line'),)
    month_id:Mapped[str]=mapped_column(String)
    code:Mapped[str]=mapped_column(String(60))
    mode:Mapped[str]=mapped_column(String(20))
    amount:Mapped[Decimal|None]=mapped_column(Numeric(18,2),nullable=True)
    source_note:Mapped[str]=mapped_column(String(1000),default='')
    verified:Mapped[bool]=mapped_column(Boolean,default=False)
    created_by:Mapped[str]=mapped_column(String(200))
    # {account_id: "amount"} — optional split of the manual amount by marketplace account.
    allocation:Mapped[dict|None]=mapped_column(JSON,nullable=True)
    source_proof:Mapped[str|None]=mapped_column(String(64),nullable=True)


class PnlBudgetLine(Entity,Base):
    """Monthly plan per base article; replaced as a whole under PnlMonth.budget_version."""
    __tablename__='pnl_budget_lines'
    __table_args__=(UniqueConstraint('tenant_id','month_id','code',name='uq_pnl_budget_line'),)
    month_id:Mapped[str]=mapped_column(String)
    code:Mapped[str]=mapped_column(String(60))
    amount:Mapped[Decimal]=mapped_column(Numeric(18,2))
    created_by:Mapped[str]=mapped_column(String(200))


class PnlRevision(Entity,Base):
    __tablename__='pnl_revisions'
    __table_args__=(UniqueConstraint('tenant_id','month_id','version',name='uq_pnl_revision'),Index('ix_pnl_revision_month','tenant_id','month_id','created_at'))
    month_id:Mapped[str]=mapped_column(String)
    version:Mapped[int]=mapped_column(Integer)
    action:Mapped[str]=mapped_column(String(20))
    reason:Mapped[str]=mapped_column(String(1000))
    snapshot:Mapped[dict]=mapped_column(JSON)
    fingerprint:Mapped[str]=mapped_column(String(64))
    created_by:Mapped[str]=mapped_column(String(200))


def immutable(*_):raise ValueError('P&L revisions are append-only')
event.listen(PnlRevision,'before_update',immutable)
event.listen(PnlRevision,'before_delete',immutable)


class PnlChange(Entity,Base):
    __tablename__='pnl_changes'
    __table_args__=(UniqueConstraint('tenant_id','month_id','version',name='uq_pnl_change_version'),)
    month_id:Mapped[str]=mapped_column(String)
    version:Mapped[int]=mapped_column(Integer)
    changes:Mapped[list]=mapped_column(JSON)
    created_by:Mapped[str]=mapped_column(String(200))


class PnlPlanRevision(Entity,Base):
    __tablename__='pnl_plan_revisions'
    __table_args__=(UniqueConstraint('tenant_id','month_id','kind','version',name='uq_pnl_plan_revision'),)
    month_id:Mapped[str]=mapped_column(String)
    kind:Mapped[str]=mapped_column(String(20))
    version:Mapped[int]=mapped_column(Integer)
    lines:Mapped[dict]=mapped_column(JSON)
    reason:Mapped[str]=mapped_column(String(1000))
    source_proof:Mapped[str|None]=mapped_column(String(64),nullable=True)
    created_by:Mapped[str]=mapped_column(String(200))


for model in (PnlChange,PnlPlanRevision):
    event.listen(model,'before_update',immutable)
    event.listen(model,'before_delete',immutable)


class PnlArticle(Entity,Base):
    """Reusable company classification; never contains payroll identities."""
    __tablename__='pnl_articles'
    name:Mapped[str]=mapped_column(String(160))
    parent_code:Mapped[str]=mapped_column(String(60))
    active:Mapped[bool]=mapped_column(Boolean,default=True)
    version:Mapped[int]=mapped_column(Integer,default=1)


class PnlCustomLine(Entity,Base):
    """A month's definition is a snapshot, independent of future catalog edits."""
    __tablename__='pnl_custom_lines'
    __table_args__=(UniqueConstraint('tenant_id','month_id','article_id',name='uq_pnl_custom_article'),)
    month_id:Mapped[str]=mapped_column(String)
    article_id:Mapped[str]=mapped_column(String)
    definition:Mapped[dict]=mapped_column(JSON)
    effect:Mapped[str]=mapped_column(String(20))
    position:Mapped[int]=mapped_column(Integer)
    amount:Mapped[Decimal|None]=mapped_column(Numeric(18,2),nullable=True)
    source_note:Mapped[str]=mapped_column(String(1000),default='')
    verified:Mapped[bool]=mapped_column(Boolean,default=False)
    source_proof:Mapped[str|None]=mapped_column(String(64),nullable=True)
    active:Mapped[bool]=mapped_column(Boolean,default=True)
    created_by:Mapped[str]=mapped_column(String(200))
