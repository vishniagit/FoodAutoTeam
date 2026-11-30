"""Manual scoped quality API; no scheduling or external messages."""
from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator
from ..services import forecast_quality as pure
from ..services.scoped_forecast import Scope

router=APIRouter(prefix='/forecast-quality',tags=['forecast-quality'])

class DemandScope(BaseModel):
    model_config=ConfigDict(extra='forbid')
    channel:Literal['WB','Ozon']|None=None
    manual_account_label:str|None=Field(None,min_length=1,max_length=100)
    @model_validator(mode='after')
    def valid(self):
        pure.scope_data(Scope(**self.model_dump()));return self

class PolicyInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    scope:DemandScope=Field(default_factory=DemandScope)
    version:StrictInt=Field(ge=0,le=2147483646)
    enabled:StrictBool=False
    threshold_pct:Decimal=Field(default=Decimal('30'),ge=0,le=100000,max_digits=10,decimal_places=4)
    min_samples:StrictInt=Field(default=5,ge=1,le=7)
    source_note:str=Field(min_length=3,max_length=500)
    @field_validator('threshold_pct',mode='before')
    @classmethod
    def exact(cls,value):
        if not isinstance(value,(str,Decimal)):raise ValueError('Use an exact decimal string')
        return pure.decimal(value,4,Decimal('100000'))
    @field_validator('source_note')
    @classmethod
    def note(cls,value):
        value=value.strip();pure.text(value,500)
        if len(value)<3:raise ValueError('Source note required')
        return value

class PreviewInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    scope:DemandScope=Field(default_factory=DemandScope)
    basis:Literal['weekly_forecast','rolling_backtest']='weekly_forecast'

class RecordInput(PreviewInput):
    policy_version:StrictInt=Field(ge=1,le=2147483647)
    week_start:date
    preview_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    idempotency_key:str=Field(min_length=8,max_length=100,pattern=r'^[A-Za-z0-9_.:-]+$')
    @field_validator('week_start')
    @classmethod
    def monday(cls,value):
        pure.day(value)
        if value.weekday()!=0:raise ValueError('Closed week starts on Monday')
        return value
