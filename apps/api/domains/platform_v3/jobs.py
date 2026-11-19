"""V25: the top-bar background queue — the person's own jobs in plain words."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ...security import actor, db_session
from ...services import platform_jobs

router = APIRouter(tags=['platform-jobs'])


class JobItem(BaseModel):
    id: str
    source: Literal['ai', 'research', 'sync']
    code: str
    label: str
    result_title: str
    status: Literal['queued', 'running', 'done', 'failed']
    created_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    note: str | None
    href: str | None
    page: str | None
    notice_id: str | None


class JobQueue(BaseModel):
    active: int
    items: list[JobItem]
    as_of: datetime


@router.get('/jobs', response_model=JobQueue)
def jobs(user=Depends(actor), db=Depends(db_session)):
    return platform_jobs.queue(db, user)
