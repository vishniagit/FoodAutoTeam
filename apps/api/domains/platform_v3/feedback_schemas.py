"""P11 preferences and bounded, provider-specific review statistics."""
from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class FeedbackPrefs(BaseModel):
    model_config = ConfigDict(extra='forbid')
    provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all'
    kind: Literal['all', 'review', 'question'] = 'all'
    rating: Literal['all', '1', '2', '3', '4', '5'] = 'all'
    product: str = Field('', max_length=128)
    unanswered: bool = False
    deadline: Literal['all', 'overdue', 'pending'] = 'all'
    since: date | None = None
    until: date | None = None


class RatingPoint(BaseModel):
    day: date
    average: str | None
    count: int


class FeedbackProvider(BaseModel):
    provider: Literal['wb', 'ozon', 'ym']
    count: int
    unanswered: int
    unanswered_share: str | None
    average: str | None
    rating_trend: list[RatingPoint]
