"""Version-bound launch requests with permanent tenant code reservations."""
from datetime import datetime
from sqlalchemy import DateTime,Integer,JSON,String,UniqueConstraint,Index,event,inspect
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,now


LaunchBase=Base


class SKULaunchRequest(LaunchBase):
    __tablename__='sku_launch_requests'
    __table_args__=(UniqueConstraint('tenant_id','internal_code',name='uq_launch_reserved_code'),
        UniqueConstraint('tenant_id','idea_id','idea_version',name='uq_launch_approved_idea'),
        UniqueConstraint('tenant_id','idempotency_key',name='uq_launch_request_key'),
        Index('ix_launch_page','tenant_id','created_at','id'))
    id:Mapped[str]=mapped_column(String(36),primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String)
    idea_id:Mapped[str]=mapped_column(String)
    idea_version:Mapped[int]=mapped_column(Integer)
    internal_code:Mapped[str]=mapped_column(String(64))
    actor:Mapped[str]=mapped_column(String)
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    source_hash:Mapped[str]=mapped_column(String(64))
    grounds:Mapped[dict]=mapped_column(JSON)
    product:Mapped[dict]=mapped_column(JSON)
    status:Mapped[str]=mapped_column(String(30),default='pending')
    version:Mapped[int]=mapped_column(Integer,default=1)
    sku_id:Mapped[str|None]=mapped_column(String,nullable=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)


class SKULaunchEvidence(LaunchBase):
    __tablename__='sku_launch_evidence'
    __table_args__=(UniqueConstraint('tenant_id','request_id','version',name='uq_launch_event_version'),
        UniqueConstraint('tenant_id','idempotency_key',name='uq_launch_event_key'),
        Index('ix_launch_history','tenant_id','request_id','created_at','id'))
    id:Mapped[str]=mapped_column(String(36),primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String)
    request_id:Mapped[str]=mapped_column(String(36))
    version:Mapped[int]=mapped_column(Integer)
    action:Mapped[str]=mapped_column(String(30))
    actor:Mapped[str]=mapped_column(String)
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    previous_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)


def immutable(*_):raise ValueError('SKU launch evidence is append-only')


def frozen_grounds(_,__,row):
    state=inspect(row)
    if any(state.attrs[key].history.has_changes() for key in ('id','tenant_id','idea_id','idea_version','internal_code','actor','idempotency_key','request_hash','source_hash','grounds','product','created_at')):
        raise ValueError('SKU launch grounds are immutable')


event.listen(SKULaunchRequest,'before_update',frozen_grounds)
event.listen(SKULaunchRequest,'before_delete',immutable)
event.listen(SKULaunchEvidence,'before_update',immutable)
event.listen(SKULaunchEvidence,'before_delete',immutable)
