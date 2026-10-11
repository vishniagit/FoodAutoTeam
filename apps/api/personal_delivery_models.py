"""Personal internal task delivery and append-only delivery evidence."""
from datetime import datetime
from sqlalchemy import Boolean,DateTime,Integer,String,JSON,UniqueConstraint,Index,CheckConstraint,DDL,event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base

PersonalDeliveryBase=Base

class PersonalDeliveryPolicy(PersonalDeliveryBase):
    __tablename__='personal_delivery_policies'
    __table_args__=(UniqueConstraint('tenant_id','employee_id',name='uq_personal_delivery_employee'),CheckConstraint('version>=1 AND delay_minutes BETWEEN 0 AND 1440',name='ck_personal_delivery_policy'),Index('ix_personal_delivery_policy_tick','enabled','id'))
    id:Mapped[str]=mapped_column(String(100),primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String(100))
    employee_id:Mapped[str]=mapped_column(String(100))
    subject_hash:Mapped[str]=mapped_column(String(64))
    version:Mapped[int]=mapped_column(Integer)
    enabled:Mapped[bool]=mapped_column(Boolean,default=False)
    trusted_roles:Mapped[list]=mapped_column(JSON)
    kinds:Mapped[list]=mapped_column(JSON)
    timezone:Mapped[str]=mapped_column(String(100))
    quiet_start:Mapped[str|None]=mapped_column(String(5),nullable=True)
    quiet_end:Mapped[str|None]=mapped_column(String(5),nullable=True)
    delay_minutes:Mapped[int]=mapped_column(Integer)
    include_unassigned:Mapped[bool]=mapped_column(Boolean)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

class PersonalDelivery(PersonalDeliveryBase):
    __tablename__='personal_deliveries'
    __table_args__=(UniqueConstraint('tenant_id','employee_id','notification_id','source_hash',name='uq_personal_delivery_source'),Index('ix_personal_delivery_page','tenant_id','employee_id','created_at','id'),CheckConstraint("state IN ('pending','available','read','cancelled') AND version>=1",name='ck_personal_delivery_state'))
    id:Mapped[str]=mapped_column(String(100),primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String(100))
    employee_id:Mapped[str]=mapped_column(String(100))
    policy_id:Mapped[str]=mapped_column(String(100))
    policy_version:Mapped[int]=mapped_column(Integer)
    notification_id:Mapped[str]=mapped_column(String(100))
    task_id:Mapped[str]=mapped_column(String(100))
    source_hash:Mapped[str]=mapped_column(String(64))
    source_financial:Mapped[bool]=mapped_column(Boolean)
    source_notification_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    task_version:Mapped[int]=mapped_column(Integer)
    state:Mapped[str]=mapped_column(String(20))
    version:Mapped[int]=mapped_column(Integer)
    available_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    updated_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

class PersonalDeliveryEvent(PersonalDeliveryBase):
    __tablename__='personal_delivery_events'
    __table_args__=(UniqueConstraint('tenant_id','employee_id','idempotency_key',name='uq_personal_delivery_event_key'),Index('ix_personal_delivery_event_page','tenant_id','employee_id','created_at','id'),Index('ix_personal_delivery_policy_head','tenant_id','policy_id','policy_version','action'))
    id:Mapped[str]=mapped_column(String(100),primary_key=True)
    tenant_id:Mapped[str]=mapped_column(String(100))
    employee_id:Mapped[str]=mapped_column(String(100))
    policy_id:Mapped[str]=mapped_column(String(100))
    policy_version:Mapped[int]=mapped_column(Integer)
    delivery_id:Mapped[str|None]=mapped_column(String(100),nullable=True)
    action:Mapped[str]=mapped_column(String(30))
    financial:Mapped[bool]=mapped_column(Boolean)
    idempotency_key:Mapped[str]=mapped_column(String(100))
    request_hash:Mapped[str]=mapped_column(String(64))
    snapshot:Mapped[dict]=mapped_column(JSON)
    snapshot_hash:Mapped[str]=mapped_column(String(64))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

def immutable(*_):raise ValueError('Personal delivery history is append-only')
event.listen(PersonalDeliveryEvent,'before_update',immutable)
event.listen(PersonalDeliveryEvent,'before_delete',immutable)
for verb in ('UPDATE','DELETE'):
    event.listen(PersonalDeliveryEvent.__table__,'after_create',DDL(f"CREATE TRIGGER personal_delivery_events_no_{verb.lower()} BEFORE {verb} ON personal_delivery_events BEGIN SELECT RAISE(ABORT,'Personal delivery history is append-only'); END").execute_if(dialect='sqlite'))
event.listen(PersonalDeliveryEvent.__table__,'after_create',DDL("CREATE TRIGGER personal_delivery_events_size BEFORE INSERT ON personal_delivery_events WHEN length(CAST(NEW.snapshot AS BLOB))>16384 OR json_type(NEW.snapshot,'$.financial') NOT IN ('true','false') OR json_extract(NEW.snapshot,'$.financial') IS NOT NEW.financial BEGIN SELECT RAISE(ABORT,'Personal delivery evidence exceeds bound or classification differs'); END").execute_if(dialect='sqlite'))
event.listen(PersonalDeliveryEvent.__table__,'after_create',DDL("CREATE FUNCTION guard_personal_delivery_event() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'Personal delivery history is append-only'; END IF; IF octet_length(NEW.snapshot::text)>16384 OR json_typeof(NEW.snapshot->'financial') IS DISTINCT FROM 'boolean' OR (NEW.snapshot->>'financial') IS DISTINCT FROM NEW.financial::text THEN RAISE EXCEPTION 'Personal delivery evidence exceeds bound or classification differs'; END IF; RETURN NEW; END $$").execute_if(dialect='postgresql'))
event.listen(PersonalDeliveryEvent.__table__,'after_create',DDL('CREATE TRIGGER personal_delivery_event_guard BEFORE INSERT OR UPDATE OR DELETE ON personal_delivery_events FOR EACH ROW EXECUTE FUNCTION guard_personal_delivery_event()').execute_if(dialect='postgresql'))
