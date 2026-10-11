from datetime import datetime
from sqlalchemy import DateTime,Integer,JSON,String,UniqueConstraint,Index
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,Entity


class QueueSettings(Entity,Base):
    __tablename__='queue_settings'
    __table_args__=(UniqueConstraint('tenant_id'),)
    batch_size:Mapped[int]=mapped_column(Integer,default=100)
    max_attempts:Mapped[int]=mapped_column(Integer,default=5)
    max_requeues:Mapped[int]=mapped_column(Integer,default=3)
    retry_seconds:Mapped[int]=mapped_column(Integer,default=30)
    retry_cap_seconds:Mapped[int]=mapped_column(Integer,default=300)
    heartbeat_stale_seconds:Mapped[int]=mapped_column(Integer,default=90)
    version:Mapped[int]=mapped_column(Integer,default=1)


class QueueDelivery(Entity,Base):
    __tablename__='queue_deliveries'
    __table_args__=(UniqueConstraint('tenant_id','event_id'),)
    event_id:Mapped[str]=mapped_column(String,index=True)
    state:Mapped[str]=mapped_column(String(20),default='pending')
    attempts:Mapped[int]=mapped_column(Integer,default=0)
    total_attempts:Mapped[int]=mapped_column(Integer,default=0)
    next_attempt_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    last_error_code:Mapped[str]=mapped_column(String(40),default='')
    last_requeue_key:Mapped[str]=mapped_column(String(100),default='')
    last_requeue_fingerprint:Mapped[str]=mapped_column(String(64),default='')
    requeues:Mapped[int]=mapped_column(Integer,default=0)
    version:Mapped[int]=mapped_column(Integer,default=1)


class WorkerCycle(Entity,Base):
    __tablename__='worker_cycles'
    __table_args__=(Index('ix_worker_cycles_tenant_started','tenant_id','started_at'),)
    started_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    finished_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    status:Mapped[str]=mapped_column(String(20),default='running')
    error_code:Mapped[str]=mapped_column(String(40),default='')
    summary:Mapped[dict]=mapped_column(JSON,default=dict)
