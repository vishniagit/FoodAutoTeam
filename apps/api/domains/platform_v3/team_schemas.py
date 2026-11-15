from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, JsonValue, field_validator


class TeamWeek(BaseModel):
    start: date
    tasks: int


class TeamPerson(BaseModel):
    id: str
    name: str
    roles: list[str]
    role_names: list[str]
    responsibilities: list[str]
    active: bool
    is_self: bool
    linked: bool
    open_tasks: int
    overdue: int
    weeks: list[TeamWeek]


class TeamPeople(BaseModel):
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
