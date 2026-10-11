"""Opt-in scoped policy and immutable manual weekly forecast quality evidence."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Boolean, Date, DateTime, Index, Integer, JSON, Numeric, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity

class ForecastQualityPolicy(Entity, Base):
    __tablename__='forecast_quality_policies'
    __table_args__=(UniqueConstraint('tenant_id','sku_id','scope_hash',name='uq_forecast_quality_policy_scope'),)
    sku_id:Mapped[str]=mapped_column(String)
    scope_hash:Mapped[str]=mapped_column(String(64))
    scope:Mapped[dict]=mapped_column(JSON)
    enabled:Mapped[bool]=mapped_column(Boolean,default=False)
    threshold_pct:Mapped[Decimal]=mapped_column(Numeric(12,4))
    min_samples:Mapped[int]=mapped_column(Integer,default=5)
    source_note:Mapped[str]=mapped_column(String(500))
    version:Mapped[int]=mapped_column(Integer,default=1)

class ForecastQualityEvidence(Base):
    __tablename__='forecast_quality_evidence'
    __table_args__=(UniqueConstraint('tenant_id','actor','idempotency_key',name='uq_forecast_quality_evidence_key'),
        Index('ix_forecast_quality_history','tenant_id','sku_id','scope_hash','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    sku_id:Mapped[str]=mapped_column(String)
    scope_hash:Mapped[str]=mapped_column(String(64))
    scope:Mapped[dict]=mapped_column(JSON)
    basis:Mapped[str]=mapped_column(String(40))
    week_start:Mapped[date]=mapped_column(Date)
    policy_version:Mapped[int]=mapped_column(Integer)
    actor:Mapped[str]=mapped_column(String(200))
    idempotency_key:Mapped[str]=mapped_column(String(100))
    request_hash:Mapped[str]=mapped_column(String(64))
    source_hash:Mapped[str]=mapped_column(String(64))
    preview_hash:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

def immutable(*_):raise ValueError('Forecast quality evidence is append-only')
event.listen(ForecastQualityEvidence,'before_update',immutable)
event.listen(ForecastQualityEvidence,'before_delete',immutable)
