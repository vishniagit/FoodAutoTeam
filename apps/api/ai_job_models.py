from datetime import datetime
from sqlalchemy import DateTime, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base, Entity


class AIJob(Entity, Base):
    """One queued model run. The input is rebuilt from the subject when the job
    runs, so no prompt text is stored; the result is the validated output."""
    __tablename__='ai_jobs'
    __table_args__=(UniqueConstraint('tenant_id','idempotency_key'),Index('ix_ai_jobs_queue','status','created_at'),
                    Index('ix_ai_jobs_subject','tenant_id','task_code','subject_id','created_at'))
    task_code:Mapped[str]=mapped_column(String(60))
    subject_type:Mapped[str]=mapped_column(String(40))
    subject_id:Mapped[str]=mapped_column(String(200))
    requested_by:Mapped[str]=mapped_column(String(200))
    roles:Mapped[list]=mapped_column(JSON,default=list)
    idempotency_key:Mapped[str]=mapped_column(String(120))
    status:Mapped[str]=mapped_column(String(20),default='queued')  # queued|running|done|failed
    attempts:Mapped[int]=mapped_column(Integer,default=0)
    lease_until:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    finished_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    call_id:Mapped[str|None]=mapped_column(String,nullable=True)
    result:Mapped[dict|None]=mapped_column(JSON,nullable=True)
    error:Mapped[str|None]=mapped_column(Text,nullable=True)
    decision:Mapped[str|None]=mapped_column(String(20),nullable=True)  # accepted|rejected
    rating:Mapped[int|None]=mapped_column(Integer,nullable=True)
