"""Unregistered v55 manual financial interpretation routes."""
from datetime import date
from typing import Literal,Annotated
from uuid import UUID
from fastapi import APIRouter,Path
from pydantic import BaseModel,ConfigDict,Field,StrictInt,field_validator,model_validator
from ..services import finance_mapping as calculation

router=APIRouter(prefix='/finance-mapping',tags=['manual-finance-mapping'])
Channel=Literal['WB','Ozon','1C','manual']
Identity=Annotated[str,Path(min_length=1,max_length=100)]


class Input(BaseModel):model_config=ConfigDict(extra='forbid')
class Rule(Input):
    source_article:str=Field(min_length=1,max_length=80)
    article_code:Literal['revenue','returns','commission','logistics','storage','penalty','ads','cost','compensation','other']
    allocation:Literal['row_sku','account_only','revenue_proportional']


class Configure(Input):
    channel:Channel
    account:str=Field(min_length=1,max_length=120)
    version:StrictInt=Field(ge=0,le=1000000000)
    rules:list[Rule]=Field(min_length=1,max_length=100)
    source_note:str=Field(min_length=3,max_length=2000)
    idempotency_key:UUID

    @field_validator('account','source_note')
    @classmethod
    def text(cls,value):
        if not calculation.text(value,2000):raise ValueError('Нужен точный непустой текст без крайних пробелов или управляющих символов')
        return value

    @model_validator(mode='after')
    def valid_rules(self):
        calculation.rules([row.model_dump() for row in self.rules]);return self


class Batch(Input):
    id:str=Field(min_length=1,max_length=100)
    revision:StrictInt=Field(ge=1,le=1000000000)
    payload_hash:str=Field(pattern='^[a-f0-9]{64}$')


class Preview(Input):
    policy_id:str=Field(min_length=1,max_length=100)
    policy_version:StrictInt=Field(ge=1,le=1000000000)
    start:date=Field(ge=date(2000,1,1),le=date(2100,12,31))
    end:date=Field(ge=date(2000,1,1),le=date(2100,12,31))
    source_batches:list[Batch]=Field(min_length=1,max_length=20)

    @model_validator(mode='after')
    def bounded_period(self):
        if self.start>self.end or (self.end-self.start).days>365:raise ValueError('Нужен период до 366 дней')
        if len({row.id for row in self.source_batches})!=len(self.source_batches):raise ValueError('Выберите разные источники')
        return self


class Capture(Preview):
    source_hash:str=Field(pattern='^[a-f0-9]{64}$')
    preview_hash:str=Field(pattern='^[a-f0-9]{64}$')
    source_note:str=Field(min_length=3,max_length=2000)
    idempotency_key:UUID

    @field_validator('source_note')
    @classmethod
    def note(cls,value):return Configure.text(value)
