"""Immutable explicit RACI revisions bound to process-map versions."""
from datetime import date,datetime
from uuid import uuid4
from sqlalchemy import CheckConstraint,Date,DateTime,DDL,Index,Integer,JSON,String,UniqueConstraint,event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,now


RACIBase=Base


class ProcessRACIRevision(RACIBase):
    __tablename__='process_raci_revisions'
    __table_args__=(UniqueConstraint('tenant_id','map_version_id','revision',name='uq_process_raci_revision'),
        UniqueConstraint('tenant_id','map_version_id','idempotency_key',name='uq_process_raci_key'),
        CheckConstraint('revision > 0 AND map_number > 0',name='ck_process_raci_versions'),
        CheckConstraint("state IN ('complete','incomplete')",name='ck_process_raci_state'),
        CheckConstraint('length(source_hash)=64 AND length(snapshot_hash)=64 AND length(payload_hash)=64',name='ck_process_raci_hashes'),
        CheckConstraint('length(id) BETWEEN 1 AND 100 AND length(tenant_id) BETWEEN 1 AND 100 AND length(map_id) BETWEEN 1 AND 100 AND length(map_version_id) BETWEEN 1 AND 100 AND length(actor) BETWEEN 1 AND 1024 AND length(source_note) BETWEEN 3 AND 2000 AND length(idempotency_key) BETWEEN 3 AND 100',name='ck_process_raci_text_bounds'),
        Index('ix_process_raci_history','tenant_id','map_version_id','created_at','id'))
    id:Mapped[str]=mapped_column(String(100),primary_key=True,default=lambda:str(uuid4()))
    tenant_id:Mapped[str]=mapped_column(String(100))
    map_id:Mapped[str]=mapped_column(String(100))
    map_version_id:Mapped[str]=mapped_column(String(100))
    map_number:Mapped[int]=mapped_column(Integer)
    revision:Mapped[int]=mapped_column(Integer)
    actor:Mapped[str]=mapped_column(String(1024))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    effective_on:Mapped[date]=mapped_column(Date)
    source_note:Mapped[str]=mapped_column(String(2000))
    source_hash:Mapped[str]=mapped_column(String(64))
    snapshot_hash:Mapped[str]=mapped_column(String(64))
    payload_hash:Mapped[str]=mapped_column(String(64))
    idempotency_key:Mapped[str]=mapped_column(String(100))
    state:Mapped[str]=mapped_column(String(20))
    snapshot:Mapped[dict]=mapped_column(JSON)


def immutable(*_):raise ValueError('RACI revisions are append-only')


event.listen(ProcessRACIRevision,'before_update',immutable)
event.listen(ProcessRACIRevision,'before_delete',immutable)
for operation in ('UPDATE','DELETE'):
    event.listen(ProcessRACIRevision.__table__,'after_create',DDL(f"CREATE TRIGGER process_raci_no_{operation.lower()} BEFORE {operation} ON process_raci_revisions BEGIN SELECT RAISE(ABORT,'RACI revisions are append-only'); END").execute_if(dialect='sqlite'))
event.listen(ProcessRACIRevision.__table__,'after_create',DDL("CREATE TRIGGER process_raci_source_limit BEFORE INSERT ON process_raci_revisions WHEN length(CAST(NEW.snapshot AS BLOB))>2097152 BEGIN SELECT RAISE(ABORT,'RACI snapshot exceeds 2 MiB'); END").execute_if(dialect='sqlite'))
event.listen(ProcessRACIRevision.__table__,'after_create',DDL("""CREATE FUNCTION slim_process_raci_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP!='INSERT' THEN RAISE EXCEPTION 'RACI revisions are append-only'; END IF;
 IF octet_length(NEW.snapshot::text)>2097152 THEN RAISE EXCEPTION 'RACI snapshot exceeds 2 MiB'; END IF;
 RETURN NEW;
END $$""").execute_if(dialect='postgresql'))
event.listen(ProcessRACIRevision.__table__,'after_create',DDL('CREATE TRIGGER process_raci_immutable BEFORE INSERT OR UPDATE OR DELETE ON process_raci_revisions FOR EACH ROW EXECUTE FUNCTION slim_process_raci_guard()').execute_if(dialect='postgresql'))
