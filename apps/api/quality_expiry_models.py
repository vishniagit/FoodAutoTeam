from datetime import date
from sqlalchemy import Integer,JSON,String,Boolean,Date,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,Entity


class QualityExpiryPolicy(Entity,Base):
    __tablename__='quality_expiry_policies'
    __table_args__=(UniqueConstraint('tenant_id'),)
    enabled:Mapped[bool]=mapped_column(Boolean,default=True)
    routes:Mapped[dict]=mapped_column(JSON)
    version:Mapped[int]=mapped_column(Integer,default=1)


class QualityExpiryMilestone(Entity,Base):
    __tablename__='quality_expiry_milestones'
    __table_args__=(UniqueConstraint('tenant_id','document_id','valid_until','threshold'),)
    document_id:Mapped[str]=mapped_column(String,index=True)
    valid_until:Mapped[date]=mapped_column(Date)
    threshold:Mapped[int]=mapped_column(Integer)
    route_role:Mapped[str]=mapped_column(String(40))
    policy_version:Mapped[int]=mapped_column(Integer)
    source_hash:Mapped[str]=mapped_column(String(64))
    evidence:Mapped[dict]=mapped_column(JSON)
    mode:Mapped[str]=mapped_column(String(40))
    task_id:Mapped[str|None]=mapped_column(String,nullable=True)
    event_id:Mapped[str|None]=mapped_column(String,nullable=True)
