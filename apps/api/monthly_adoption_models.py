"""Prepared append-only monthly evidence; not registered until release integration."""
from datetime import date, datetime
from sqlalchemy import Date, DateTime, Index, Integer, JSON, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base


class MonthlySurveyEvidence(Base):
    __tablename__='monthly_survey_evidence'
    __table_args__=(UniqueConstraint('tenant_id','actor','role','business_month','revision',name='uq_monthly_survey_revision'),
        UniqueConstraint('tenant_id','actor','idempotency_key',name='uq_monthly_survey_key'),
        Index('ix_monthly_survey_history','tenant_id','actor','role','business_month','created_at','id'),
        Index('ix_monthly_survey_month','tenant_id','business_month','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    actor:Mapped[str]=mapped_column(String(200))
    role:Mapped[str]=mapped_column(String(50))
    business_month:Mapped[date]=mapped_column(Date)
    timezone:Mapped[str]=mapped_column(String(100))
    calendar_version:Mapped[int|None]=mapped_column(Integer,nullable=True)
    revision:Mapped[int]=mapped_column(Integer)
    previous_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    evidence_hash:Mapped[str]=mapped_column(String(64))
    request_hash:Mapped[str]=mapped_column(String(64))
    idempotency_key:Mapped[str]=mapped_column(String(100))
    evidence:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))


class MonthlyAdoptionReport(Base):
    __tablename__='monthly_adoption_reports'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key',name='uq_monthly_report_key'),
        Index('ix_monthly_report_history','tenant_id','created_at','id'),
        Index('ix_monthly_report_month','tenant_id','business_month','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    actor:Mapped[str]=mapped_column(String(200))
    business_month:Mapped[date]=mapped_column(Date)
    timezone:Mapped[str]=mapped_column(String(100))
    idempotency_key:Mapped[str]=mapped_column(String(100))
    request_hash:Mapped[str]=mapped_column(String(64))
    source_hash:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    source_versions:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))


def immutable(*_):raise ValueError('Monthly adoption evidence is append-only')


for model in (MonthlySurveyEvidence,MonthlyAdoptionReport):
    event.listen(model,'before_update',immutable)
    event.listen(model,'before_delete',immutable)
