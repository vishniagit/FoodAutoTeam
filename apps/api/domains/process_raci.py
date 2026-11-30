"""Explicit immutable RACI evidence; no activation or routing."""
from datetime import date
from typing import Annotated
from fastapi import APIRouter,Depends,Path,Response
from pydantic import BaseModel,ConfigDict,Field,StrictInt
from ..security import db_session,require
from ..services import process_raci as service

router=APIRouter(prefix='/process-raci',tags=['process-raci'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]
Number=Annotated[int,Path(ge=1,le=1000000000)]


class Assignment(BaseModel):
    model_config=ConfigDict(extra='forbid')
    node_id:str=Field(min_length=1,max_length=120)
    R:list[str]=Field(default_factory=list,max_length=10)
    A:str|None=Field(default=None,max_length=40)
    C:list[str]=Field(default_factory=list,max_length=10)
    I:list[str]=Field(default_factory=list,max_length=10)


class Record(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision:StrictInt=Field(ge=0,le=1000000000)
    map_head_version:StrictInt=Field(ge=1,le=1000000000)
    source_hash:str=Field(pattern='^[a-f0-9]{64}$')
    effective_on:date=Field(ge=date(2000,1,1),le=date(2100,12,31))
    source_note:str=Field(min_length=3,max_length=2000)
    assignments:list[Assignment]=Field(max_length=500)
    idempotency_key:str=Field(min_length=3,max_length=100)


def read_source(map_id:Identity,number:Number,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    result=service.source(db,user,map_id,number)
    result['roles']=[{'code':role,'name':name} for role,name in service.ROLES.items()]
    result['unassigned_matrix']=service.matrix(result['nodes'],[])
    latest,state=service.latest_assignment(db,user['tenant_id'],result)
    result['latest_revision_id']=latest.id if latest is not None else None
    result['current_entries']=latest.snapshot['entries'] if latest is not None else result['unassigned_matrix']
    result['saved_assignment_source_state']=state
    response.headers['Cache-Control']='no-store';return result
