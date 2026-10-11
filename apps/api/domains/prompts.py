import json
from typing import Any,Literal
from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,ConfigDict,Field,model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..prompt_models import PromptFamily,PromptVersion,PromptEvalRun
from ..security import actor,db_session,permissions,require
from ..services.operations import owned,claim
from ..services.audit import log
from ..services.prompts import fixtures,digest,validate_schema,evaluate,model_fingerprint,bounded_json

router=APIRouter(prefix='/prompts',tags=['prompts'])


class BoundedInput(BaseModel):
    model_config=ConfigDict(extra='forbid')

    @model_validator(mode='before')
    @classmethod
    def finite_json(cls,value):
        # Do not echo invalid NaN/Infinity into FastAPI's JSON error response.
        try:bounded_json(value,100000)
        except (ValueError,TypeError) as error:raise HTTPException(422,str(error))
        return value


class VersionInput(BoundedInput):
    template:str=Field(min_length=10,max_length=20000)
    output_schema:dict[str,Any]
    examples:list[dict[str,Any]]=Field(default_factory=list,max_length=10)

    @model_validator(mode='after')
    def valid(self):
        if len(self.template.strip())<10:raise ValueError('Введите содержательный шаблон')
        validate_schema(self.output_schema)
        bounded_json(self.output_schema,50000);bounded_json(self.examples,20000)
        if self.output_schema['type']!='object':raise ValueError('Ответ должен быть JSON-объектом')
        return self


class FamilyInput(VersionInput):
    code:str=Field(min_length=3,max_length=80,pattern=r'^[a-z][a-z0-9_]{2,79}$')
    task_code:str
    data_class:Literal['public','internal','pd']='internal'
    title:str=Field(min_length=3,max_length=200)

    @model_validator(mode='after')
    def task(self):
        if self.task_code not in fixtures():raise ValueError('Нет локального контрактного набора для этой задачи')
        if len(self.title.strip())<3:raise ValueError('Введите название')
        self.title=self.title.strip();return self


class NewVersion(VersionInput):
    version:int=Field(ge=1,strict=True)


class EvalInput(BoundedInput):
    synthetic:Literal[True]
    provided_outputs:dict[str,dict[str,Any]]=Field(default_factory=dict,max_length=30)

    @model_validator(mode='after')
    def bounded(self):
        bounded_json(self.provided_outputs,50000)
        return self


class Activate(BoundedInput):
    version:int=Field(ge=1,strict=True)
    prompt_version_id:str
    eval_run_id:str


def payload(family,body):
    return {'task_code':family.task_code,'data_class':family.data_class,'template':body.template,'output_schema':body.output_schema,'examples':body.examples}


def version_dict(row):
    return {key:getattr(row,key) for key in ('id','family_id','revision','template','output_schema','examples','prompt_hash','creator','created_at')}


def eval_dict(row):
    return {key:getattr(row,key) for key in ('id','prompt_version_id','prompt_hash','config_fingerprint','fixture_hash','metrics','cases','actor','created_at')}


def active_valid(db,family):
    if not family.active_version_id:return False
    version=db.scalar(select(PromptVersion).where(PromptVersion.tenant_id==family.tenant_id,PromptVersion.family_id==family.id,PromptVersion.id==family.active_version_id))
    if not version:return False
    fingerprint=model_fingerprint(db,family.tenant_id,family.task_code,family.data_class)
    fixture_hash=digest(fixtures()[family.task_code])
    latest=db.scalar(select(PromptEvalRun).where(PromptEvalRun.tenant_id==family.tenant_id,PromptEvalRun.prompt_version_id==version.id,
        PromptEvalRun.config_fingerprint==fingerprint,PromptEvalRun.fixture_hash==fixture_hash).order_by(PromptEvalRun.created_at.desc(),PromptEvalRun.id.desc()))
    return bool(latest and latest.metrics['passed'] and latest.prompt_hash==version.prompt_hash and digest(payload(family,version))==version.prompt_hash)


def family_dict(db,row):
    return {**{key:getattr(row,key) for key in ('id','code','task_code','data_class','title','latest_revision','active_version_id','version')},
        'active_contract_current':active_valid(db,row),'evaluation_policy':'offline_contract_only','production_model_validated':False}


@router.get('/tasks')
def tasks(user=Depends(require('tasks.read'))):
    return [{'task_code':code,'title':suite['title'],'cases':len(suite['cases']),'fixture_hash':digest(suite),'schema':suite['schema'] if 'team.write' in permissions(user) else None,
        'synthetic':True} for code,suite in fixtures().items()]


@router.get('')
def families(response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return [family_dict(db,row) for row in db.scalars(select(PromptFamily).where(PromptFamily.tenant_id==user['tenant_id']).order_by(PromptFamily.code))]


@router.post('',status_code=201)
def create(body:FamilyInput,user=Depends(require('team.write')),db=Depends(db_session)):
    family=PromptFamily(tenant_id=user['tenant_id'],code=body.code,task_code=body.task_code,data_class=body.data_class,title=body.title)
    db.add(family)
    try:
        db.flush();row=PromptVersion(tenant_id=family.tenant_id,family_id=family.id,revision=1,creator=user['id'],
            template=body.template,output_schema=body.output_schema,examples=body.examples,prompt_hash=digest(payload(family,body)))
        db.add(row);db.flush();log(db,user,'prompt.created',{'family_id':family.id,'version_id':row.id,'prompt_hash':row.prompt_hash});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Код промпта уже зарегистрирован')
    return {'family':family_dict(db,family),'prompt_version':version_dict(row)}


@router.get('/{family_id}/versions')
def versions(family_id:str,response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    owned(db,PromptFamily,family_id,user['tenant_id']);response.headers['Cache-Control']='no-store'
    return [version_dict(row) for row in db.scalars(select(PromptVersion).where(PromptVersion.tenant_id==user['tenant_id'],PromptVersion.family_id==family_id).order_by(PromptVersion.revision))]


@router.post('/{family_id}/versions',status_code=201)
def append_version(family_id:str,body:NewVersion,user=Depends(require('team.write')),db=Depends(db_session)):
    family=owned(db,PromptFamily,family_id,user['tenant_id']);claim(db,family,body.version);family.latest_revision+=1
    row=PromptVersion(tenant_id=family.tenant_id,family_id=family.id,revision=family.latest_revision,creator=user['id'],
        template=body.template,output_schema=body.output_schema,examples=body.examples,prompt_hash=digest(payload(family,body)))
    db.add(row);db.flush();log(db,user,'prompt.version_appended',{'family_id':family.id,'version_id':row.id,'revision':row.revision,'prompt_hash':row.prompt_hash});db.commit()
    return {'family':family_dict(db,family),'prompt_version':version_dict(row)}


@router.get('/{family_id}/evals')
def evals(family_id:str,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    owned(db,PromptFamily,family_id,user['tenant_id'])
    ids=select(PromptVersion.id).where(PromptVersion.family_id==family_id,PromptVersion.tenant_id==user['tenant_id'])
    response.headers['Cache-Control']='no-store'
    return [eval_dict(row) for row in db.scalars(select(PromptEvalRun).where(PromptEvalRun.tenant_id==user['tenant_id'],PromptEvalRun.prompt_version_id.in_(ids)).order_by(PromptEvalRun.created_at.desc()))]


@router.post('/versions/{version_id}/evaluate',status_code=201)
def run_eval(version_id:str,body:EvalInput,user=Depends(require('team.write')),db=Depends(db_session)):
    version=owned(db,PromptVersion,version_id,user['tenant_id']);family=owned(db,PromptFamily,version.family_id,user['tenant_id'])
    if digest(payload(family,version))!=version.prompt_hash:raise HTTPException(409,'Контрольная сумма версии не совпадает')
    try:metrics,cases,fixture_hash=evaluate(family.task_code,version.output_schema,body.provided_outputs)
    except ValueError as error:raise HTTPException(422,str(error))
    fingerprint=model_fingerprint(db,user['tenant_id'],family.task_code,family.data_class)
    metrics['provided_outputs_hash']=digest(body.provided_outputs)
    row=PromptEvalRun(tenant_id=user['tenant_id'],prompt_version_id=version.id,prompt_hash=version.prompt_hash,
        config_fingerprint=fingerprint,fixture_hash=fixture_hash,metrics=metrics,cases=cases,actor=user['id'])
    db.add(row);db.flush();log(db,user,'prompt.contract_evaluated',{'version_id':version.id,'eval_run_id':row.id,'passed':metrics['passed'],'config_fingerprint':fingerprint});db.commit()
    return eval_dict(row)


@router.post('/{family_id}/activate')
def activate(family_id:str,body:Activate,user=Depends(require('team.write')),db=Depends(db_session)):
    family=owned(db,PromptFamily,family_id,user['tenant_id'])
    version=db.scalar(select(PromptVersion).where(PromptVersion.tenant_id==user['tenant_id'],PromptVersion.family_id==family.id,PromptVersion.id==body.prompt_version_id))
    run=db.scalar(select(PromptEvalRun).where(PromptEvalRun.tenant_id==user['tenant_id'],PromptEvalRun.id==body.eval_run_id,PromptEvalRun.prompt_version_id==body.prompt_version_id))
    if not version or not run:raise HTTPException(404,'Версия или проверка не найдена')
    fingerprint=model_fingerprint(db,user['tenant_id'],family.task_code,family.data_class);fixture_hash=digest(fixtures()[family.task_code])
    latest=db.scalar(select(PromptEvalRun).where(PromptEvalRun.tenant_id==user['tenant_id'],PromptEvalRun.prompt_version_id==version.id,
        PromptEvalRun.config_fingerprint==fingerprint,PromptEvalRun.fixture_hash==fixture_hash).order_by(PromptEvalRun.created_at.desc(),PromptEvalRun.id.desc()))
    if not run.metrics['passed'] or run.prompt_hash!=version.prompt_hash or run.config_fingerprint!=fingerprint or run.fixture_hash!=fixture_hash or latest is None or latest.id!=run.id or digest(payload(family,version))!=version.prompt_hash:
        raise HTTPException(409,'Нужна последняя успешная локальная проверка текущей версии и конфигурации модели')
    claim(db,family,body.version);family.active_version_id=version.id
    log(db,user,'prompt.local_version_activated',{'family_id':family.id,'version_id':version.id,'eval_run_id':run.id,'config_fingerprint':fingerprint});db.commit()
    return family_dict(db,family)
