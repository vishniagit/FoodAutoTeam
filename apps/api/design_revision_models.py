"""Append-only design project evidence and immutable image assets."""
from datetime import datetime
from uuid import uuid4
from sqlalchemy import CheckConstraint, DateTime, DDL, Index, Integer, JSON, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from .models import Base,now
from .workspace_models import DesignAsset


DesignRevisionBase=Base


class DesignProjectRevision(Base):
    __tablename__ = 'design_project_revisions'
    __table_args__ = (
        UniqueConstraint('tenant_id','project_id','project_version',name='uq_design_project_revision_version'),
        CheckConstraint('project_version > 0',name='ck_design_revision_version'),
        CheckConstraint("action IN ('observed_current','created','edited','submitted','approved','rejected')",name='ck_design_revision_action'),
        CheckConstraint("action != 'observed_current' OR (actor IS NULL AND event_at IS NULL)",name='ck_design_revision_observed_unknown'),
        CheckConstraint("source_state IN ('available','insufficient_sources')",name='ck_design_revision_source'),
        CheckConstraint('length(snapshot_hash)=64 AND length(chain_hash)=64',name='ck_design_revision_hashes'),
        CheckConstraint('length(id) BETWEEN 1 AND 100 AND length(tenant_id) BETWEEN 1 AND 100 AND length(project_id) BETWEEN 1 AND 100 AND (actor IS NULL OR length(actor) BETWEEN 1 AND 1024)',name='ck_design_revision_refs'),
        Index('ix_design_revision_history','tenant_id','project_id','captured_at','id'),
    )
    id: Mapped[str] = mapped_column(String(100),primary_key=True,default=lambda:str(uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(100))
    project_id: Mapped[str] = mapped_column(String(100))
    project_version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(30))
    actor: Mapped[str|None] = mapped_column(String(1024),nullable=True)
    event_at: Mapped[datetime|None] = mapped_column(DateTime(timezone=True),nullable=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
    source_state: Mapped[str] = mapped_column(String(30))
    source_reasons: Mapped[list] = mapped_column(JSON)
    snapshot: Mapped[dict] = mapped_column(JSON)
    snapshot_hash: Mapped[str] = mapped_column(String(64))
    previous_hash: Mapped[str|None] = mapped_column(String(64),nullable=True)
    chain_hash: Mapped[str] = mapped_column(String(64))


def immutable(*_):
    raise ValueError('Design project revisions are append-only')


event.listen(DesignProjectRevision,'before_update',immutable)
event.listen(DesignProjectRevision,'before_delete',immutable)
event.listen(DesignAsset,'before_update',immutable)
event.listen(DesignAsset,'before_delete',immutable)
for operation in ('UPDATE','DELETE'):
    event.listen(DesignAsset.__table__,'after_create',DDL(f"CREATE TRIGGER design_asset_no_{operation.lower()} BEFORE {operation} ON design_assets BEGIN SELECT RAISE(ABORT,'Design assets are append-only'); END").execute_if(dialect='sqlite'))
event.listen(DesignAsset.__table__,'after_create',DDL("CREATE FUNCTION slim_design_asset_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Design assets are append-only'; END $$").execute_if(dialect='postgresql'))
event.listen(DesignAsset.__table__,'after_create',DDL('CREATE TRIGGER design_asset_immutable BEFORE UPDATE OR DELETE ON design_assets FOR EACH ROW EXECUTE FUNCTION slim_design_asset_guard()').execute_if(dialect='postgresql'))
event.listen(DesignProjectRevision.__table__,'after_create',DDL("""
CREATE TRIGGER design_revision_no_update BEFORE UPDATE ON design_project_revisions
BEGIN SELECT RAISE(ABORT,'Design project revisions are append-only'); END
""").execute_if(dialect='sqlite'))
event.listen(DesignProjectRevision.__table__,'after_create',DDL("""
CREATE TRIGGER design_revision_no_delete BEFORE DELETE ON design_project_revisions
BEGIN SELECT RAISE(ABORT,'Design project revisions are append-only'); END
""").execute_if(dialect='sqlite'))
event.listen(DesignProjectRevision.__table__,'after_create',DDL("""
CREATE TRIGGER design_revision_snapshot_limit BEFORE INSERT ON design_project_revisions
WHEN length(CAST(NEW.snapshot AS BLOB)) > 65536 OR length(CAST(NEW.source_reasons AS BLOB)) > 2048
BEGIN SELECT RAISE(ABORT,'Design revision snapshot exceeds 64 KiB'); END
""").execute_if(dialect='sqlite'))
event.listen(DesignProjectRevision.__table__,'after_create',DDL("""
CREATE FUNCTION slim_design_revision_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP != 'INSERT' THEN RAISE EXCEPTION 'Design project revisions are append-only'; END IF;
 IF octet_length(NEW.snapshot::text)>65536 OR octet_length(NEW.source_reasons::text)>2048 THEN RAISE EXCEPTION 'Design revision snapshot exceeds source limits'; END IF;
 RETURN NEW;
END $$
""").execute_if(dialect='postgresql'))
event.listen(DesignProjectRevision.__table__,'after_create',DDL("""
CREATE TRIGGER design_revision_immutable BEFORE INSERT OR UPDATE OR DELETE ON design_project_revisions
FOR EACH ROW EXECUTE FUNCTION slim_design_revision_guard()
""").execute_if(dialect='postgresql'))
