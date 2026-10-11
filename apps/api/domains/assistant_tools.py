"""Explicit read tools, without SQL/LLM selection or business write tools."""
import hashlib
from uuid import uuid4
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from ..models import Audit, SKU, now
from ..security import require, permissions, db_session
from ..services.audit import log
from ..services.knowledge import search, tokens
from .knowledge import readable_rows

router=APIRouter(prefix='/assistant-tools',tags=['assistant-tools'])

class ToolRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    tools:list[Literal['tasks','catalog','knowledge']]=Field(min_length=1,max_length=3)
    query:str=Field(default='',max_length=200)
    limit:int=Field(default=5,ge=1,le=20,strict=True)
    @model_validator(mode='after')
    def bounded(self):
        self.query=self.query.strip()
        if len(set(self.tools))!=len(self.tools):raise ValueError('Инструменты не должны повторяться')
        if {'catalog','knowledge'} & set(self.tools):
            if len(self.query)<2 or not tokens(self.query) or len(tokens(self.query))>20:
                raise ValueError('Введите от 1 до 20 слов запроса')
        return self

@router.post('/run')
def run_tools(body:ToolRequest,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    required={'tasks':'tasks.read','catalog':'catalog.read','knowledge':'tasks.read'}
    if any(required[tool] not in permissions(user) for tool in body.tools):raise HTTPException(403,'Недостаточно прав инструмента')
    # Validate every tool before performing any read or recording the chain.
    results=[]
    for tool in body.tools:
        if tool=='tasks':
            from ..main import visible_tasks
            rows=visible_tasks(db,user)
            result={'source':'/tasks','open':sum(row.status not in ('done','cancelled') for row in rows),
                'overdue':sum(row.status not in ('done','cancelled') and row.due_at.replace(tzinfo=now().tzinfo)<now() for row in rows),
                'no_data':not rows}
            count=len(rows)
        elif tool=='catalog':
            terms=set(tokens(body.query))
            rows=db.scalars(select(SKU).where(SKU.tenant_id==user['tenant_id']).order_by(SKU.code)).all()
            matching=[row for row in rows if terms & set(tokens(row.code+' '+row.name+' '+row.category))]
            # Catalog permission grants SKU metadata; financial fields are excluded.
            result={'source':'/catalog','items':[{'id':row.id,'code':row.code,'name':row.name,'category':row.category,'version':row.version} for row in matching[:body.limit]],
                'no_data':not matching,'truncated':len(matching)>body.limit}
            count=len(result['items'])
        else:
            hits=search(readable_rows(db,user),body.query,body.limit)
            result={'source':'/knowledge/search','items':hits,'no_data':not hits}
            count=len(hits)
        results.append({'tool':tool,'result':result,'count':count})
    trace_id=str(uuid4())
    log(db,user,'assistant.tools_ran',{'trace_id':trace_id,'query_hash':hashlib.sha256(body.query.encode()).hexdigest(),
        'steps':[{'tool':row['tool'],'count':row['count'],'source':row['result']['source']} for row in results],
        'model_called':False,'business_writes':False})
    db.commit()
    return {'trace_id':trace_id,'mode':'explicit_read_tools','model_called':False,'business_writes':False,
        'steps':results,'as_of':now()}

@router.get('/history')
def history(response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    rows=db.scalars(select(Audit).where(Audit.tenant_id==user['tenant_id'],Audit.actor==user['id'],
        Audit.action=='assistant.tools_ran').order_by(Audit.created_at.desc(),Audit.id).limit(20))
    return [{'id':row.id,'created_at':row.created_at,'detail':history_metadata(row.detail)} for row in rows]


def history_metadata(detail):
    detail=detail if isinstance(detail,dict) else {}
    steps=[]
    for step in detail.get('steps',[])[:3] if isinstance(detail.get('steps'),list) else []:
        if not isinstance(step,dict) or step.get('tool') not in {'tasks','catalog','knowledge'}:continue
        count=step.get('count')
        if type(count) is not int or count<0:continue
        tool=step['tool'];steps.append({'tool':tool,'count':count,
            'source':{'tasks':'/tasks','catalog':'/catalog','knowledge':'/knowledge/search'}[tool]})
    trace=detail.get('trace_id')
    return {'trace_id':trace if isinstance(trace,str) and len(trace)<=36 and all(c in '0123456789abcdef-' for c in trace) else None,
        'steps':steps,'model_called':False,'business_writes':False}
