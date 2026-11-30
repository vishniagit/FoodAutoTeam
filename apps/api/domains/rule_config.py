"""Explicit versioned internal rule configuration."""
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter,Path
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictInt,field_validator

router=APIRouter(prefix='/automation-config',tags=['automation-config'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]


class Configure(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=1,le=1000000000)
    enabled:StrictBool
    threshold:StrictInt=Field(ge=1,le=1000000)
    schedule_minutes:StrictInt=Field(ge=0,le=10080)
    source_note:str=Field(min_length=3,max_length=2000)
    idempotency_key:UUID

    @field_validator('source_note')
    @classmethod
    def meaningful(cls,value):
        if len(value.strip())<3 or any(ord(c)<32 and c not in '\n\r\t' for c in value):raise ValueError('Укажите понятное основание настройки')
        return value
