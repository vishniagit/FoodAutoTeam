"""Bounded personal table presentation; no marketplace or business data."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field

ColumnId = Annotated[str, Field(min_length=1, max_length=160)]
TableId = Annotated[str, Field(min_length=1, max_length=160, pattern=r'^[\w.:-]+$')]


class TablePinned(BaseModel):
    model_config = ConfigDict(extra='forbid')
    first: bool = True
    actions: bool = True


class TablePreferences(BaseModel):
    model_config = ConfigDict(extra='forbid')
    visible: dict[ColumnId, bool] = Field(default_factory=dict, max_length=200)
    order: list[ColumnId] = Field(default_factory=list, max_length=200)
    widths: dict[ColumnId, Annotated[int, Field(ge=48, le=1200)]] = Field(default_factory=dict, max_length=200)
    pinned: TablePinned = Field(default_factory=TablePinned)
    density: Literal['compact', 'comfort', 'spacious'] | None = None
    wrap: Literal[1, 2] = 1


TableSettings = Annotated[dict[TableId, TablePreferences], Field(max_length=300)]
