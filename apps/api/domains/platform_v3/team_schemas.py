from datetime import date, datetime
from ...services.attention_rules import AttentionSignal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator


class TeamWeek(BaseModel):
    start: date
    tasks: int


class TeamPerson(BaseModel):
    attention: AttentionSignal | None = None
    id: str
    name: str
    version: int = 1
    can_assign_roles: bool = False
    roles: list[str]
    effective_roles: list[str] = Field(default_factory=list)
    role_names: list[str]
    responsibilities: list[str]
    active: bool
    is_self: bool
    linked: bool
    open_tasks: int
    overdue: int
    weeks: list[TeamWeek]
    awaiting_decision: int = 0
    done_7d: int = 0
    team_median: float | None = None
    load_ratio: float | None = None


class TeamPeople(BaseModel):
    attention: AttentionSignal | None = None
    items: list[TeamPerson]
    as_of: datetime
    week: date
    unassigned: int
    open_tasks: int
    overdue: int
    scope: Literal['visible_tasks']
    reason: str | None


class TeamData(BaseModel):
    data: dict[str, JsonValue]

    @field_validator('data', mode='before')
    @classmethod
    def encoded(cls, value):
        from fastapi.encoders import jsonable_encoder
        return jsonable_encoder(value)


class TeamRoleEdit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1, strict=True)
    roles: list[str] = Field(min_length=1, max_length=9)
