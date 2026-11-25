"""Bounded personal screen layouts and help progress; stored in existing prefs."""
import re
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, AfterValidator
from datetime import datetime
from urllib.parse import urlsplit, parse_qs

Key = Annotated[str, Field(min_length=1, max_length=100, pattern=r'^[a-zA-Z0-9_:-]+$')]


class ScreenBlock(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: Key
    # H17: S = third, M = half, L = large, Full = full on the 12-column grid.
    width: Literal['full', 'large', 'half', 'third'] = 'full'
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
    query = parse_qs(url.query)
    allowed = {'tab', 'period', 'provider'}
    if url.path.startswith('/products/') and query.get('tab') == ['audit']:
        allowed |= {'auditDays', 'auditProvider'}
        if ('auditDays' in query and (len(query['auditDays']) != 1 or
                                    not re.fullmatch(r'[1-9]|[1-8][0-9]|90', query['auditDays'][0])) or
                'auditProvider' in query and query['auditProvider'] not in (['wb'], ['ozon'], ['ym'])):
            raise ValueError('Некорректные фильтры аудита')
    if (url.scheme or url.netloc or url.fragment or '\\' in value or
            not re.fullmatch(r'/(products|tasks|tables|reports|team)/[A-Za-z0-9_%:-]+', url.path) or
            set(query) - allowed):
        raise ValueError('Некорректный путь вкладки')
    return value


ObjectPaths = Annotated[dict[Key, Annotated[str, Field(max_length=400), AfterValidator(object_path)]], Field(max_length=20)]


class PinnedBlock(BaseModel):
    model_config = ConfigDict(extra='forbid')
    block_id: str = Field(min_length=1, max_length=200, pattern=r'^[a-zA-Z0-9_.:-]+$')
    route: str = Field(pattern=r'^/(sales|products|supply|finance|insights|feedback|team|new-products|reports)(/[a-zA-Z0-9_:-]+)?$')
    tab: Key | None = None
    filters: dict[str, str] = Field(default_factory=dict, max_length=12)
    added_at: datetime

    @field_validator('filters')
    @classmethod
    def bounded_filters(cls, value):
        allowed = {'period', 'month', 'months', 'provider', 'category', 'sku', 'sku_id', 'compare', 'dashboard', 'priceTab'}
        if any(key not in allowed or len(item) > 200 for key, item in value.items()):
            raise ValueError('Некорректные фильтры блока')
        return value


def unique_pins(value):
    identities = [(item.block_id, item.route, item.tab) for item in value]
    if len(set(identities)) != len(identities):
        raise ValueError('Блок уже закреплён')
    return value


PinnedBlocks = Annotated[list[PinnedBlock], Field(max_length=12), AfterValidator(unique_pins)]
