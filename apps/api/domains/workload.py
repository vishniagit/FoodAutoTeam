"""Read-only task workload. Calendar elapsed times are observations, not labour hours."""
from datetime import datetime, timezone
from fastapi import APIRouter

router = APIRouter(prefix='/workload', tags=['workload'])
ACTIVE = {'open', 'in_progress', 'waiting'}


def utc(value: datetime):
    # SQLite returns naive datetimes; persisted timestamps are UTC.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
