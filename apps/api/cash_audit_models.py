"""Private append-only versions of cash operations; never copied to public audit."""
from sqlalchemy import CheckConstraint,Integer,JSON,String,UniqueConstraint,event
from sqlalchemy.orm import Mapped,mapped_column
from .models import Base,Entity


class CashEntryRevision(Entity,Base):
    __tablename__='cash_entry_revisions'
    __table_args__=(UniqueConstraint('tenant_id','entry_id','entry_version',name='uq_cash_entry_revision'),
                   CheckConstraint('entry_version > 0',name='ck_cash_entry_revision_version'))
    entry_id:Mapped[str]=mapped_column(String)
    entry_version:Mapped[int]=mapped_column(Integer)
    snapshot:Mapped[dict]=mapped_column(JSON)
    actor_hash:Mapped[str]=mapped_column(String(64))


def immutable(*_):
    raise ValueError('Cash entry revisions are append-only')


event.listen(CashEntryRevision,'before_update',immutable)
event.listen(CashEntryRevision,'before_delete',immutable)
