from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select,update
from sqlalchemy.exc import IntegrityError
from ..retention_models import RetentionPolicy,RetentionExecution
from ..security import require,db_session
from ..services.retention import policy_dict,preview,present,execute,execution_dict
from ..services.audit import log

router=APIRouter(prefix='/retention',tags=['retention'])

@router.get('')
def overview(response:Response,user=Depends(require('audit.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    row=db.scalar(select(RetentionPolicy).where(RetentionPolicy.tenant_id==user['tenant_id']))
    return {'policy':policy_dict(row),'resource':'finished_worker_cycles','automatic_cleanup':False,
        'executions':[execution_dict(item) for item in db.scalars(select(RetentionExecution).where(RetentionExecution.tenant_id==user['tenant_id']).order_by(RetentionExecution.created_at.desc()).limit(30))]}

class PolicyInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=0,strict=True)
    enabled:bool=Field(strict=True)
    days:int=Field(ge=7,le=3650,strict=True)
    batch_size:int=Field(ge=1,le=1000,strict=True)

@router.put('/policy')
def configure(body:PolicyInput,user=Depends(require('automation.write')),db=Depends(db_session)):
    row=db.scalar(select(RetentionPolicy).where(RetentionPolicy.tenant_id==user['tenant_id']).with_for_update())
    values=body.model_dump(exclude={'version'})
    if row is None:
        if body.version!=0:raise HTTPException(409,'Настройки изменились')
        row=RetentionPolicy(tenant_id=user['tenant_id'],version=1,**values);db.add(row)
    else:
        changed=db.execute(update(RetentionPolicy).where(RetentionPolicy.tenant_id==user['tenant_id'],RetentionPolicy.id==row.id,
            RetentionPolicy.version==body.version).values(**values,version=body.version+1),execution_options={'synchronize_session':False})
        if not changed.rowcount:raise HTTPException(409,'Настройки изменились')
    log(db,user,'retention.configured',{**values,'version':body.version+1,'resource':'finished_worker_cycles','automatic_cleanup':False})
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Настройки уже созданы')
    db.refresh(row);return policy_dict(row)

@router.post('/preview')
def plan(user=Depends(require('audit.read')),db=Depends(db_session)):
    row=preview(db,user['tenant_id']);db.commit();return present(row)

class ExecuteInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=1,strict=True)
    policy_version:int=Field(ge=0,strict=True)
    idempotency_key:str=Field(min_length=8,max_length=100,pattern=r'^[A-Za-z0-9._:-]+$')

@router.post('/plans/{identity}/execute')
def remove(identity:str,body:ExecuteInput,user=Depends(require('automation.write')),db=Depends(db_session)):
    try:
        row=execute(db,user,identity,body.version,body.policy_version,body.idempotency_key)
        db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'План уже выполнен; повторите запрос с исходным ключом')
    return execution_dict(row)
