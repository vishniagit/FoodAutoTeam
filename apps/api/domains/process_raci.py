"""Explicit immutable RACI evidence; no activation or routing."""
from datetime import date
from typing import Annotated
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Response
from pydantic import BaseModel,ConfigDict,Field,StrictInt
from sqlalchemy import select
from ..raci_models import ProcessRACIRevision as Revision
from ..security import db_session,require
from ..services import process_raci as service
from .paged_lists import page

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


@router.get('/{map_id}/versions/{number}/source')
def read_source(map_id:Identity,number:Number,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    result=service.source(db,user,map_id,number)
    result['roles']=[{'code':role,'name':name} for role,name in service.ROLES.items()]
    result['unassigned_matrix']=service.matrix(result['nodes'],[])
    latest,state=service.latest_assignment(db,user['tenant_id'],result)
    result['latest_revision_id']=latest.id if latest is not None else None
    result['current_entries']=latest.snapshot['entries'] if latest is not None else result['unassigned_matrix']
    result['saved_assignment_source_state']=state
    response.headers['Cache-Control']='no-store';return result


@router.post('/{map_id}/versions/{number}/revisions',status_code=201)
def record(map_id:Identity,number:Number,body:Record,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    row,unchanged=service.record(db,user,map_id,number,body.model_dump(mode='json'))
    db.commit()
    result=service.metadata(row,service.source(db,user,map_id,number));result['unchanged']=unchanged
    response.headers['Cache-Control']='no-store';return result


@router.get('/{map_id}/versions/{number}/revisions/page')
def history(map_id:Identity,number:Number,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(require('tasks.read')),db=Depends(db_session)):
    current=service.source(db,user,map_id,number)
    query=select(Revision).where(Revision.tenant_id==user['tenant_id'],Revision.map_version_id==current['map_version_id'])
    # load_only prevents per-record JSON snapshots in a 25-row history list.
    from sqlalchemy.orm import load_only
    query=query.options(load_only(*(getattr(Revision,key) for key in (*service.META,'payload_hash'))))
    return page(db,user,'process-raci-history',query,Revision,{'map_id':map_id,'number':str(number)},limit,cursor,
        lambda rows:[service.metadata(row,current) for row in rows],response)


@router.get('/{map_id}/versions/{number}/revisions/{revision_id}')
def detail(map_id:Identity,number:Number,revision_id:Identity,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    current=service.source(db,user,map_id,number)
    row=db.scalar(select(Revision).where(Revision.id==revision_id,Revision.tenant_id==user['tenant_id'],Revision.map_version_id==current['map_version_id'],service.byte_length(db,Revision.snapshot)<=service.MAX_BYTES))
    if row is None:raise HTTPException(404,'Снимок RACI не найден или превышает допустимый размер')
    result=service.metadata(row,current)
    result['integrity']='verified' if service.valid_snapshot(row) else 'invalid'
    result['snapshot']=row.snapshot if result['integrity']=='verified' else None
    response.headers['Cache-Control']='no-store';return result
