"""Opt-in local SKU signal policy and immutable evaluation evidence."""
from datetime import date, datetime
from sqlalchemy import Boolean, Date, DateTime, event, Index, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity, now


class SalesSignalPolicy(Entity, Base):
    __tablename__='sales_signal_policies'
    __table_args__=(UniqueConstraint('tenant_id','sku_id',name='uq_sales_signal_sku'),Index('ix_sales_signal_worker','enabled','last_scan_attempt_at','id'))
    sku_id: Mapped[str]=mapped_column(String)
    version: Mapped[int]=mapped_column(Integer,default=1)
    enabled: Mapped[bool]=mapped_column(Boolean,default=False)
    min_clicks_per_day: Mapped[int]=mapped_column(Integer,default=30)
    max_observation_age_days: Mapped[int]=mapped_column(Integer,default=3)
    min_sales_observed_days: Mapped[int]=mapped_column(Integer,default=14)
    overstock_days: Mapped[int | None]=mapped_column(Integer,nullable=True)
    source_note: Mapped[str]=mapped_column(String(500))
    last_scan_attempt_at: Mapped[datetime | None]=mapped_column(DateTime(timezone=True),nullable=True)


class SalesSignalEvaluation(Base):
    __tablename__='sales_signal_evaluations'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','kind','policy_version','business_date','source_hash',name='uq_sales_signal_evaluation'),Index('ix_sales_signal_history','tenant_id','sku_id','created_at','id'))
    id: Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id: Mapped[str]=mapped_column(String,index=True)
    sku_id: Mapped[str]=mapped_column(String,index=True)
    kind: Mapped[str]=mapped_column(String(40))
    policy_version: Mapped[int]=mapped_column(Integer)
    business_date: Mapped[date]=mapped_column(Date)
    source_hash: Mapped[str]=mapped_column(String(64))
    state: Mapped[str]=mapped_column(String(40))
    snapshot: Mapped[dict]=mapped_column(JSON)
    task_id: Mapped[str | None]=mapped_column(String,nullable=True)
    actor: Mapped[str]=mapped_column(String(200))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)


def immutable(*_):raise ValueError('Sales signal evaluations are append-only')


event.listen(SalesSignalEvaluation,'before_update',immutable)
event.listen(SalesSignalEvaluation,'before_delete',immutable)
