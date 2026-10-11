"""Internal payment readiness; never a bank authorization."""
from datetime import datetime,date
from sqlalchemy import String,Integer,BigInteger,Date,DateTime,JSON,UniqueConstraint,Index,event
from sqlalchemy.orm import Mapped,mapped_column

from .models import Base
PaymentBase=Base

class OrderPaymentPlan(PaymentBase):
    __tablename__='order_payment_plans'
    __table_args__=(UniqueConstraint('tenant_id','order_id',name='uq_order_payment_plan'),Index('ix_order_payment_plan_page','tenant_id','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    order_id:Mapped[str]=mapped_column(String)
    order_version:Mapped[int]=mapped_column(Integer)
    order_hash:Mapped[str]=mapped_column(String(64))
    version:Mapped[int]=mapped_column(Integer)
    status:Mapped[str]=mapped_column(String(20))
    total_units:Mapped[int]=mapped_column(BigInteger)
    source_ref:Mapped[str]=mapped_column(String(200))
    source_note:Mapped[str]=mapped_column(String(500))
    head_hash:Mapped[str]=mapped_column(String(64))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

class OrderPaymentStage(PaymentBase):
    __tablename__='order_payment_stages'
    __table_args__=(UniqueConstraint('tenant_id','plan_id','stage_id',name='uq_payment_stage'),UniqueConstraint('tenant_id','cash_entry_id',name='uq_payment_declared_cash_link'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    plan_id:Mapped[str]=mapped_column(String,index=True)
    stage_id:Mapped[str]=mapped_column(String(60))
    label:Mapped[str]=mapped_column(String(200))
    due_on:Mapped[date]=mapped_column(Date)
    amount_units:Mapped[int]=mapped_column(BigInteger)
    cash_entry_id:Mapped[str|None]=mapped_column(String,nullable=True)
    cash_source_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)

class OrderPaymentEvidence(PaymentBase):
    __tablename__='order_payment_evidence'
    __table_args__=(UniqueConstraint('tenant_id','plan_id','sequence',name='uq_payment_evidence_sequence'),UniqueConstraint('tenant_id','idempotency_key',name='uq_order_payment_request'),Index('ix_order_payment_evidence_page','tenant_id','plan_id','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    plan_id:Mapped[str]=mapped_column(String)
    sequence:Mapped[int]=mapped_column(Integer)
    action:Mapped[str]=mapped_column(String(20))
    order_version:Mapped[int]=mapped_column(Integer)
    actor_hash:Mapped[str]=mapped_column(String(64))
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    previous_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    payment_stage_id:Mapped[str|None]=mapped_column(String(60),nullable=True)
    payment_units:Mapped[int|None]=mapped_column(BigInteger,nullable=True)
    payment_on:Mapped[date|None]=mapped_column(Date,nullable=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

def immutable(*_):raise ValueError('Internal payment evidence is append-only')
event.listen(OrderPaymentEvidence,'before_update',immutable)
event.listen(OrderPaymentEvidence,'before_delete',immutable)
