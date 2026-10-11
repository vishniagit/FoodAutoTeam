"""Append-only observed task facts, registered in the application metadata."""
from datetime import datetime
from sqlalchemy import BigInteger,DateTime,Integer,String,Index,UniqueConstraint,event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base

TaskFactBase=Base

class TaskTransitionFact(TaskFactBase):
    __tablename__='task_transition_facts'
    __table_args__=(UniqueConstraint('tenant_id','task_id','new_version',name='uq_task_transition_version'),
        Index('ix_task_transition_task','tenant_id','task_id','new_version'),
        Index('ix_task_transition_time','tenant_id','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    task_id:Mapped[str]=mapped_column(String)
    kind:Mapped[str]=mapped_column(String(20))
    task_role:Mapped[str|None]=mapped_column(String(40),nullable=True)
    task_type_code:Mapped[str|None]=mapped_column(String(80),nullable=True)
    from_status:Mapped[str|None]=mapped_column(String(30),nullable=True)
    to_status:Mapped[str]=mapped_column(String(30))
    old_version:Mapped[int]=mapped_column(Integer)
    new_version:Mapped[int]=mapped_column(Integer)
    event_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    mode:Mapped[str]=mapped_column(String(30))
    source_kind:Mapped[str]=mapped_column(String(80))
    actor_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    previous_id:Mapped[str|None]=mapped_column(String,nullable=True)
    previous_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    interval_start_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    interval_basis:Mapped[str]=mapped_column(String(30))
    duration_us:Mapped[int|None]=mapped_column(BigInteger,nullable=True)
    unknown_reason:Mapped[str|None]=mapped_column(String(80),nullable=True)

def immutable(*_):raise ValueError('Task transition facts are append-only')
event.listen(TaskTransitionFact,'before_update',immutable)
event.listen(TaskTransitionFact,'before_delete',immutable)
