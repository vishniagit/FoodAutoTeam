"""Individual access policy declarations and immutable evidence."""
from datetime import datetime
from sqlalchemy import String,Integer,JSON,DateTime,UniqueConstraint,Index,event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base
AccessPolicyBase=Base
class AccessPolicy(AccessPolicyBase):
    __tablename__='access_policies'
    __table_args__=(UniqueConstraint('tenant_id','subject_hash',name='uq_access_policy_subject'),Index('ix_access_policies_page','tenant_id','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    subject_hash:Mapped[str]=mapped_column(String(64))
    version:Mapped[int]=mapped_column(Integer)
    configuration:Mapped[dict]=mapped_column(JSON)
    configuration_hash:Mapped[str]=mapped_column(String(64))
    identity_source:Mapped[dict]=mapped_column(JSON)
    source_ref:Mapped[str]=mapped_column(String(200))
    source_note:Mapped[str]=mapped_column(String(2000))
    head_hash:Mapped[str]=mapped_column(String(64))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
class AccessPolicyEvidence(AccessPolicyBase):
    __tablename__='access_policy_evidence'
    __table_args__=(UniqueConstraint('tenant_id','policy_id','version',name='uq_access_policy_evidence_version'),UniqueConstraint('tenant_id','idempotency_key',name='uq_access_policy_evidence_request'),Index('ix_access_policy_history_page','tenant_id','policy_id','created_at','id'))
    id:Mapped[str]=mapped_column(String,primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String,index=True)
    policy_id:Mapped[str]=mapped_column(String)
    subject_hash:Mapped[str]=mapped_column(String(64))
    version:Mapped[int]=mapped_column(Integer)
    idempotency_key:Mapped[str]=mapped_column(String(36))
    request_hash:Mapped[str]=mapped_column(String(64))
    previous_hash:Mapped[str|None]=mapped_column(String(64),nullable=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    actor_hash:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
def immutable(*args):raise ValueError('Access policy evidence is append-only')
event.listen(AccessPolicyEvidence,'before_update',immutable)
event.listen(AccessPolicyEvidence,'before_delete',immutable)
