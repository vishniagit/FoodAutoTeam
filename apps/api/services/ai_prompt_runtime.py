"""Active registry binding for the injected local gateway; no HTTP generation API.

This verifies offline contracts, not production model accuracy. Source ownership
must be checked by the calling domain before supplying literal variable values.
"""
import copy
import re
import math
from dataclasses import dataclass,field
from decimal import Decimal
from typing import Any,ClassVar,Literal,TypedDict,TypeAlias,Protocol,Mapping,Self,cast,runtime_checkable,Iterable
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,create_model,model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Audit
from ..prompt_models import PromptFamily,PromptVersion,PromptEvalRun
from ..security import permissions
from .prompts import digest as prompt_digest,fixtures,validate_schema,validate_output,bounded_json
from .ai_gateway import Gateway,GatewayRequest,GatewayOutcome,ProviderFailure,config_fingerprint,digest

TASK_PERMISSIONS={'review_tagging':'reviews.write','quote_extraction':'suppliers.write',
    'seo_attributes':'content.write','summary':'tasks.read','customer_reply':'reviews.write'}
VARIABLE=re.compile(r'{{\s*([A-Za-z][A-Za-z0-9_]{0,59})\s*}}')
JSONValue:TypeAlias=str|int|float|bool|None|list['JSONValue']|dict[str,'JSONValue']
DataClass:TypeAlias=Literal['public','internal','pd']


class Actor(TypedDict):
    id:str
    tenant_id:str
    roles:list[str]


class BindingMetadata(TypedDict):
    family_id:str
    version_id:str
    prompt_hash:str
    schema_hash:str
    eval_run_id:str
    activation_id:str
    config_fingerprint:str
    fixture_hash:str
    task_code:str
    data_class:DataClass
    evaluation_mode:Literal['offline_contract_only']
    production_accuracy:None


class CheckedGatewayOutcome(Protocol):
    @property
    def call(self)->Mapping[str,JSONValue]: ...
    @property
    def output(self)->BaseModel|None: ...
    @property
    def cached(self)->bool: ...


@runtime_checkable
class LocalFixtureProvider(Protocol):
    name:str
    region:str
    async def invoke(self,request:GatewayRequest,model:str)->object: ...


def text(value:object)->str:
    if not isinstance(value,str):raise HTTPException(409,'Метаданные контракта имеют неверный тип')
    return value


def object_dict(value:object)->dict[str,object]:
    if not isinstance(value,dict) or any(not isinstance(key,str) for key in value):
        raise HTTPException(409,'Метаданные контракта должны быть объектом JSON')
    return {key:child for key,child in value.items()}


def json_value(value:object,depth:int=0)->JSONValue:
    if depth>12:raise ValueError('Метаданные результата слишком глубоко вложены')
    if value is None or isinstance(value,(str,bool,int)):return value
    if isinstance(value,float):
        if not math.isfinite(value):raise ValueError('Метаданные результата должны быть конечными')
        return value
    if isinstance(value,list):return [json_value(child,depth+1) for child in value]
    if isinstance(value,dict):return {key:json_value(child,depth+1) for key,child in object_dict(value).items()}
    raise ValueError('Метаданные результата должны быть JSON')


def checked_outcome(value:object)->CheckedGatewayOutcome:
    if not isinstance(value,GatewayOutcome):raise ValueError('Шлюз вернул неизвестный контракт результата')
    call=object_dict(getattr(value,'call',None))
    json_value(call)
    if not isinstance(call.get('status'),str) or not isinstance(call.get('id'),str):raise ValueError('Отсутствуют статус или идентификатор вызова')
    output:object=getattr(value,'output',None)
    if output is not None and not isinstance(output,BaseModel):raise ValueError('Ответ шлюза не соответствует строгой модели')
    if not isinstance(getattr(value,'cached',None),bool):raise ValueError('Неверный признак кэширования')
    # The imported legacy gateway is skipped by mypy; validate its complete
    # consumed interface before narrowing, without changing the returned object.
    return cast(CheckedGatewayOutcome,value)


class PromptInvocation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    family_id:str=Field(min_length=1,max_length=80)
    expected_version_id:str=Field(min_length=1,max_length=80)
    task_code:str=Field(pattern=r'^[a-z][a-z0-9_]{1,59}$')
    data_class:Literal['public','internal','pd']
    variables:dict[str,str]=Field(default_factory=dict,max_length=20)
    expected_schema_hash:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')
    operation:Literal['complete','chat','extract']='extract'
    estimated_cost:Decimal=Field(gt=0,le=1000000000000,max_digits=18,decimal_places=4)
    allowed_numbers:set[Decimal]=Field(default_factory=set,max_length=500)
    deterministic:bool=Field(default=False,strict=True)
    idempotency_key:str=Field(min_length=8,max_length=120)

    @model_validator(mode='after')
    def bounded(self)->Self:
        if any(not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,59}',key) or len(value)>15000 for key,value in self.variables.items()):
            raise ValueError('Переменные должны иметь известный ключ и ограниченный строковый текст')
        if any(not number.is_finite() for number in self.allowed_numbers):raise ValueError('Числа источника должны быть конечными')
        bounded_json(self.variables,50000)
        return self


@dataclass(frozen=True)
class PromptBinding:
    family_id:str
    version_id:str
    prompt_hash:str
    schema_hash:str
    eval_run_id:str
    activation_id:str
    config_fingerprint:str
    fixture_hash:str
    task_code:str
    data_class:DataClass
    template:str=field(repr=False,compare=False)
    schema:dict[str,object]=field(repr=False,compare=False)

    def metadata(self)->BindingMetadata:
        return {'family_id':self.family_id,'version_id':self.version_id,'prompt_hash':self.prompt_hash,
            'schema_hash':self.schema_hash,'eval_run_id':self.eval_run_id,'activation_id':self.activation_id,
            'config_fingerprint':self.config_fingerprint,'fixture_hash':self.fixture_hash,'task_code':self.task_code,
            'data_class':self.data_class,'evaluation_mode':'offline_contract_only','production_accuracy':None}


def resolve_binding(db:Session,user:Actor,request:PromptInvocation)->PromptBinding:
    required=TASK_PERMISSIONS.get(request.task_code)
    if required is None or required not in permissions(user):raise HTTPException(403,'Недостаточно прав для этой AI-задачи')
    family=db.scalar(select(PromptFamily).where(PromptFamily.tenant_id==user['tenant_id'],PromptFamily.id==request.family_id))
    if family is None:raise HTTPException(404,'Промпт не найден')
    if family.task_code!=request.task_code or family.data_class!=request.data_class:
        raise HTTPException(409,'Задача или класс данных не соответствует зарегистрированному промпту')
    if not family.active_version_id or family.active_version_id!=request.expected_version_id:
        raise HTTPException(409,'Нужна ожидаемая локально активная версия промпта')
    version=db.scalar(select(PromptVersion).where(PromptVersion.tenant_id==user['tenant_id'],
        PromptVersion.family_id==family.id,PromptVersion.id==family.active_version_id))
    if version is None:raise HTTPException(409,'Активная версия отсутствует')
    payload={key:getattr(version,key) for key in ('template','output_schema','examples')}
    payload.update(task_code=family.task_code,data_class=family.data_class)
    try:
        if prompt_digest(payload)!=version.prompt_hash:raise ValueError('Контрольная сумма версии не совпадает')
        validate_schema(version.output_schema);bounded_json(version.output_schema,50000)
        if version.output_schema['type']!='object':raise ValueError('Нужна объектная схема ответа')
        fixture_hash=text(prompt_digest(fixtures()[family.task_code]))
    except (ValueError,TypeError,KeyError) as error:raise HTTPException(409,'Версия промпта повреждена: '+str(error))
    schema_hash=text(digest(version.output_schema))
    if request.expected_schema_hash is not None and request.expected_schema_hash!=schema_hash:
        raise HTTPException(409,'Ожидаемая схема ответа устарела')
    fingerprint=text(config_fingerprint(db,user['tenant_id'],family.task_code,family.data_class))
    latest=db.scalar(select(PromptEvalRun).where(PromptEvalRun.tenant_id==user['tenant_id'],
        PromptEvalRun.prompt_version_id==version.id,PromptEvalRun.config_fingerprint==fingerprint,
        PromptEvalRun.fixture_hash==fixture_hash).order_by(PromptEvalRun.created_at.desc(),PromptEvalRun.id.desc()))
    if latest is None or object_dict(latest.metrics).get('passed') is not True or latest.prompt_hash!=version.prompt_hash:
        raise HTTPException(409,'Нужна последняя успешная проверка текущего промпта и конфигурации')
    # Activation evidence is append-only audit metadata; a new evaluation alone
    # never silently reactivates a changed model configuration.
    audits:Iterable[Audit]=db.scalars(select(Audit).where(Audit.tenant_id==user['tenant_id'],
        Audit.action=='prompt.local_version_activated').order_by(Audit.created_at.desc(),Audit.id.desc()))
    proof=next((row for row in audits
        if object_dict(row.detail).get('family_id')==family.id),None)
    if proof is None or object_dict(proof.detail).get('version_id')!=version.id or object_dict(proof.detail).get('eval_run_id')!=latest.id or object_dict(proof.detail).get('config_fingerprint')!=fingerprint:
        raise HTTPException(409,'Повторно активируйте версию после последней проверки конфигурации')
    return PromptBinding(text(family.id),text(version.id),text(version.prompt_hash),schema_hash,text(latest.id),text(proof.id),
        fingerprint,fixture_hash,request.task_code,request.data_class,text(version.template),copy.deepcopy(object_dict(version.output_schema)))


def render(template:str,variables:Mapping[str,str])->str:
    expected=set(VARIABLE.findall(template))
    if expected!=set(variables):raise HTTPException(422,'Набор переменных не соответствует шаблону')
    if '{{' in VARIABLE.sub('',template) or '}}' in VARIABLE.sub('',template):
        raise HTTPException(422,'Допустимы только буквальные переменные {{name}}')
    rendered=VARIABLE.sub(lambda match:variables[match.group(1)],template)
    if not 1<=len(rendered)<=20000:raise HTTPException(422,'Итоговый текст должен содержать от 1 до 20 000 символов')
    return rendered


class FrozenResponse(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True)
    _schema:ClassVar[dict[str,object]]={}

    @model_validator(mode='before')
    @classmethod
    def exact_contract(cls,value:object)->object:
        validate_output(value,cls._schema)
        return value

    @classmethod
    def model_json_schema(cls,*args:Any,**kwargs:Any)->dict[str,Any]:return copy.deepcopy(cls._schema)

    def model_dump(self,*args:Any,**kwargs:Any)->dict[str,Any]:
        kwargs.setdefault('exclude_unset',True)
        kwargs.setdefault('by_alias',True)
        return super().model_dump(*args,**kwargs)


def response_schema(binding:PromptBinding)->type[FrozenResponse]:
    if digest(binding.schema)!=binding.schema_hash:raise HTTPException(409,'Контрольная сумма схемы изменилась')
    raw_required=binding.schema.get('required',[])
    if not isinstance(raw_required,list) or any(not isinstance(key,str) for key in raw_required):raise HTTPException(409,'Неверные обязательные поля схемы')
    required=set(raw_required)
    # create_model's field-definition ABI is explicitly Any; aliases never
    # collide with its special kwargs and exact_contract validates all values.
    fields:dict[str,Any]={'item_'+str(index):(Any,Field(default=... if key in required else None,alias=key))
        for index,key in enumerate(object_dict(binding.schema.get('properties',{})))}
    model=create_model('FrozenPrompt_'+binding.schema_hash[:16],__base__=FrozenResponse,**fields)
    model._schema=copy.deepcopy(binding.schema)
    return model


@dataclass
class PromptOutcome:
    gateway:CheckedGatewayOutcome
    binding:BindingMetadata


class GuardedProvider:
    name='local_fixture'
    region='local'
    def __init__(self,runtime:'PromptRuntime',user:Actor,request:PromptInvocation,binding:PromptBinding,provider:LocalFixtureProvider)->None:
        self.runtime=runtime;self.user=user;self.request=request;self.binding=binding;self.provider=provider

    async def invoke(self,request:GatewayRequest,model:str)->object:
        try:
            with self.runtime.gateway.sessions() as db:current=resolve_binding(db,self.user,self.request)
            if current!=self.binding:raise HTTPException(409,'Активный контракт изменился до вызова')
        except HTTPException:raise ProviderFailure(Decimal(0),retryable=False) from None
        return await self.provider.invoke(request,model)


class PromptRuntime:
    def __init__(self,gateway:Gateway)->None:self.gateway=gateway

    async def invoke(self,user:Actor,request:PromptInvocation)->PromptOutcome:
        with self.gateway.sessions() as db:binding=resolve_binding(db,user,request)
        text=render(binding.template,request.variables)
        provider=self.gateway.providers.get('local_fixture')
        if not isinstance(provider,LocalFixtureProvider) or provider.name!='local_fixture' or provider.region!='local':
            raise PermissionError('Нужен внедрённый локальный тестовый протокол')
        guarded=Gateway(self.gateway.sessions,{'local_fixture':GuardedProvider(self,user,request,binding,provider)})
        guarded.cache=self.gateway.cache
        gateway_request=GatewayRequest(task_code=binding.task_code,data_class=binding.data_class,operation=request.operation,
            prompt_version=binding.prompt_hash,input_text=text,estimated_cost=request.estimated_cost,
            allowed_numbers=request.allowed_numbers,deterministic=request.deterministic,idempotency_key=request.idempotency_key)
        outcome=checked_outcome(await guarded.invoke(user,gateway_request,response_schema(binding)))
        if outcome.call['status']=='completed':
            # Covers cache dispatch and changes during an awaited fixture call.
            # Billing already recorded by Gateway must not be undone.
            with self.gateway.sessions() as db:current=resolve_binding(db,user,request)
            if current!=binding:raise HTTPException(409,'Активный контракт изменился; стоимость вызова уже учтена')
        return PromptOutcome(outcome,binding.metadata())
