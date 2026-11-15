from datetime import datetime
from pydantic import BaseModel


class SnapshotState(BaseModel):
    computed_at: datetime | None = None
    refreshing: bool = False
