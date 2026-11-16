"""Materialize each read, then return its connection before Python aggregation.

These sessions are only for projections: no implicit writes, no streaming SQL
results and no row locks. Snapshot publication uses its own normal transaction.
Source watermarks are checked again before publication to reject a mixed source.
"""
from fastapi import Depends
from sqlalchemy import event
from sqlalchemy.orm import Session

from ..security import db_session


class ProjectionSession(Session):
    def __init__(self, bind, **kwargs):
        super().__init__(bind, expire_on_commit=False, autoflush=False, **kwargs)
        self.info['projection-request'] = object()


@event.listens_for(ProjectionSession, 'before_flush')
def no_projection_writes(db, *_):
    if db.new or db.dirty or db.deleted:
        raise RuntimeError('Projection sessions cannot write')


@event.listens_for(ProjectionSession, 'do_orm_execute', retval=True)
def materialize_read(state):
    if not state.is_select or getattr(state.statement, '_for_update_arg', None) is not None:
        raise RuntimeError('Projection sessions only support unlocked SELECTs')
    result = state.invoke_statement().freeze()
    state.session.commit()
    return result()


def read_session(db=Depends(db_session)):
    # Authentication has finished. Release its read transaction as well, without
    # committing caller work. This dependency is only installed on selected GETs.
    if db.new or db.dirty or db.deleted:
        raise RuntimeError('Projection started with pending changes')
    engine = db.get_bind()
    db.rollback()
    with ProjectionSession(engine) as projection:
        yield projection
