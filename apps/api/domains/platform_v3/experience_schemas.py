"""Bounded personal screen layouts and help progress; stored in existing prefs."""
import re
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, AfterValidator
from urllib.parse import urlsplit, parse_qs

Key = Annotated[str, Field(min_length=1, max_length=100, pattern=r'^[a-zA-Z0-9_:-]+$')]


class ScreenBlock(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: Key
    width: Literal['full', 'half', 'third'] = 'full'
    hidden: bool = False
    collapsed: bool = False


class ScreenLayout(BaseModel):
    model_config = ConfigDict(extra='forbid')
    blocks: list[ScreenBlock] = Field(default_factory=list, max_length=80)

    @field_validator('blocks')
    @classmethod
    def unique_blocks(cls, blocks):
        if len({block.id for block in blocks}) != len(blocks):
            raise ValueError('Повтор блока в раскладке')
        return blocks


Layouts = Annotated[dict[Key, ScreenLayout], Field(max_length=80)]
HelpProgress = Annotated[dict[Key, Literal['done', 'skipped']], Field(max_length=40)]


def object_path(value):
    url = urlsplit(value)
    if (url.scheme or url.netloc or url.fragment or '\\' in value or
            not re.fullmatch(r'/(products|tasks|tables|reports|team)/[A-Za-z0-9_%:-]+', url.path) or
            set(parse_qs(url.query)) - {'tab', 'period', 'provider'}):
        raise ValueError('Некорректный путь вкладки')
    return value


ObjectPaths = Annotated[dict[Key, Annotated[str, Field(max_length=400), AfterValidator(object_path)]], Field(max_length=20)]
