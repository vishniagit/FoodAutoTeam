"""Separately opted-in schedules and immutable weekly delivery references."""
from datetime import date,datetime
from sqlalchemy import Boolean,Date,DateTime,Integer,String,UniqueConstraint,Index,event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,Entity

JobBase=Base

class ForecastQualityJob(Entity,JobBase):
    __tablename__='forecast_quality_jobs'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','scope_hash',name='uq_forecast_quality_job_scope'),
        Index('ix_forecast_quality_job_due','auto_enabled','last_attempt_at','id'))
    sku_id:Mapped[str]=mapped_column(String)
    scope_hash:Mapped[str]=mapped_column(String(64))
    manual_policy_id:Mapped[str]=mapped_column(String)
    auto_enabled:Mapped[bool]=mapped_column(Boolean,default=False)
    weekday:Mapped[int]=mapped_column(Integer,default=0)
    minute:Mapped[int]=mapped_column(Integer,default=540)
    configured_timezone:Mapped[str]=mapped_column(String(100))
    calendar_version:Mapped[int|None]=mapped_column(Integer,nullable=True)
    source_note:Mapped[str]=mapped_column(String(500))
    version:Mapped[int]=mapped_column(Integer,default=1)
    last_attempt_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)

class ForecastQualityJobDelivery(JobBase):
    __tablename__='forecast_quality_job_deliveries'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','scope_hash','week_start',name='uq_forecast_quality_job_week'),
        Index('ix_forecast_quality_job_delivery_history','tenant_id','sku_id','scope_hash','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    sku_id:Mapped[str]=mapped_column(String)
    scope_hash:Mapped[str]=mapped_column(String(64))
    week_start:Mapped[date]=mapped_column(Date)
    job_id:Mapped[str]=mapped_column(String)
    job_version:Mapped[int]=mapped_column(Integer)
    policy_version:Mapped[int]=mapped_column(Integer)
    evidence_id:Mapped[str]=mapped_column(String)
    notification_id:Mapped[str]=mapped_column(String)
    source_hash:Mapped[str]=mapped_column(String(64))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

def immutable(*_):raise ValueError('Weekly job delivery is append-only')
event.listen(ForecastQualityJobDelivery,'before_update',immutable)
event.listen(ForecastQualityJobDelivery,'before_delete',immutable)
