"""Injected provider adapters, transactional budgets, metadata-only persistence.

Adapters (the local fixture, services/ai_codex) are passed in by the caller and
must match the route's provider and region. Cache is ephemeral process memory;
the gateway writes no input or generated text to the database.
"""
import asyncio
import contextvars
import hashlib
import json
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Protocol
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field,field_validator
from sqlalchemy import select, update
from ..ai_models import AIRouteConfig,AIBudget,AIMonthLedger,AICall,AIBudgetAlert
from . import ai_global
from ..models import Notification,now
from .ai_policy import numbers_from_source, foreign_numbers,Route,permitted_route
from .supplier_research_contracts import TASK as SUPPLIER_TASK
from .supplier_offer_contracts import AI_TASKS as PRIVATE_SUPPLIER_TASKS, QUOTE_TASK

Q=Decimal('.0001')
# Seconds the route allows one attempt; a provider with its own clock (Codex) stops a little earlier,
# so its timeout is a retryable failure rather than an uncertain one.
ATTEMPT_TIMEOUT=contextvars.ContextVar('ai_attempt_timeout',default=None)


def grounder(task_code):
    """Task-specific number grounding instead of the plain «numbers from the facts» check."""
    if task_code=='idea_market_research':
        from .idea_market_research import ground
        return ground
    return None


def correction(task_code,invented):
    if task_code=='idea_market_research':
        from .idea_market_research import correction as market
        return market(invented)
    return ('\n\nПредыдущий ответ отклонён: в нём числа, которых нет в фактах: '+', '.join(invented[:12])+
            '. Перепиши ответ, используя только числа из фактов в том же виде; новых чисел не добавляй.')


def units(value):
    result=Decimal(value)*10000
    if not result.is_finite() or result!=result.to_integral_value():raise ValueError('Стоимость должна быть точной до 0,0001 рубля')
    return int(result)


def amount(value):return Decimal(value)*Q


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


def user_key(identity):return hashlib.sha256(identity.encode()).hexdigest()


def route_config(db,tenant,task_code,data_class):
    row=db.scalar(select(AIRouteConfig).where(AIRouteConfig.tenant_id==tenant,
        AIRouteConfig.task_code==task_code,AIRouteConfig.data_class==data_class))
    return {key:str(getattr(row,key)) if isinstance(getattr(row,key),Decimal) else getattr(row,key)
        for key in ('task_code','data_class','provider','model','region','enabled','timeout_seconds','retries','version')} if row else {
        'task_code':task_code,'data_class':data_class,'provider':'local_fixture','model':'local-test','region':'local',
        'enabled':False,'timeout_seconds':'1.00','retries':0,'version':0}


def config_fingerprint(db,tenant,task_code,data_class):return digest(route_config(db,tenant,task_code,data_class))


class GatewayRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    task_code:str=Field(pattern=r'^[a-z][a-z0-9_]{1,59}$')
    data_class:Literal['public','internal','pd']
    operation:Literal['complete','chat','extract','embed','image']='extract'
    prompt_version:str=Field(pattern=r'^[A-Za-z0-9._-]{1,100}$')
    input_text:str=Field(min_length=1,max_length=20000)
    estimated_cost:Decimal=Field(gt=0,le=1000000000000,max_digits=18,decimal_places=4)
    allowed_numbers:set[Decimal]=Field(default_factory=set,max_length=500)
    deterministic:bool=False
    idempotency_key:str=Field(min_length=8,max_length=120)

    @field_validator('allowed_numbers')
    @classmethod
    def finite_source_numbers(cls,values):
        if any(not value.is_finite() for value in values):raise ValueError('Числа источника должны быть конечными')
        return values


class ProviderResult(BaseModel):
    model_config=ConfigDict(extra='forbid')
    payload:dict
    cost:Decimal=Field(ge=0,le=1000000000000,max_digits=18,decimal_places=4)
    tokens:int=Field(default=0,ge=0,le=100000000,strict=True)


class ProviderProtocol(Protocol):
    name:str
    region:str
    async def invoke(self,request:GatewayRequest,model:str)->ProviderResult: ...


class ProviderFailure(Exception):
    """Explicit final billing for a failed attempt; arbitrary exceptions are uncertain."""
    def __init__(self,cost=Decimal('0'),retryable=False):
        self.cost=ProviderResult(payload={},cost=cost).cost
        self.retryable=retryable


def scopes(task,key):return [('tenant','*'),('task',task),('user',key)]


def lock_budgets(db,tenant,task,key,month):
    pairs=[]
    # A shared tenant budget lock serializes creation of all monthly counters.
    for scope,scope_key in scopes(task,key):
        budget=db.scalar(select(AIBudget).where(AIBudget.tenant_id==tenant,AIBudget.scope==scope,
            AIBudget.scope_key==scope_key).with_for_update().execution_options(populate_existing=True))
        if budget is None:raise HTTPException(409,'Задайте месячные AI-бюджеты организации, задачи и пользователя')
        ledger=db.scalar(select(AIMonthLedger).where(AIMonthLedger.tenant_id==tenant,AIMonthLedger.scope==scope,
            AIMonthLedger.scope_key==scope_key,AIMonthLedger.month==month).with_for_update().execution_options(populate_existing=True))
        if ledger is None:
            ledger=AIMonthLedger(tenant_id=tenant,scope=scope,scope_key=scope_key,month=month,spent=Decimal(0),reserved=Decimal(0),spent_units=0,reserved_units=0)
            db.add(ledger);db.flush()
        pairs.append((budget,ledger))
    return pairs


def reserve(db,user,request,config,schema_hash,cache_key,reserve_cost=None):
    reserve_cost=request.estimated_cost if reserve_cost is None else reserve_cost
    reserve_units=units(reserve_cost)
    route=db.scalar(select(AIRouteConfig).where(AIRouteConfig.tenant_id==user['tenant_id'],
        AIRouteConfig.task_code==request.task_code,AIRouteConfig.data_class==request.data_class)
        .with_for_update().execution_options(populate_existing=True))
    if route is None or route_config(db,user['tenant_id'],request.task_code,request.data_class)!=config:
        raise HTTPException(409,'Маршрут AI изменился до резервирования; повторите проверку')
    month=now().strftime('%Y-%m');key=user_key(user['id'])
    fingerprint=digest({'input_hash':digest(request.input_text),'task':request.task_code,'class':request.data_class,
        'operation':request.operation,'prompt':request.prompt_version,'schema':schema_hash,'config':config,
        'estimate':request.estimated_cost,'allowed_numbers':sorted(str(value) for value in request.allowed_numbers),
        'deterministic':request.deterministic,'user_key':key})
    existing=db.scalar(select(AICall).where(AICall.tenant_id==user['tenant_id'],AICall.idempotency_key==request.idempotency_key))
    if existing:
        if existing.request_hash!=fingerprint:raise HTTPException(409,'Ключ уже использован для другого AI-запроса')
        return existing,False
    pairs=lock_budgets(db,user['tenant_id'],request.task_code,key,month)
    # Recheck after locking: a concurrent identical request may just have committed.
    existing=db.scalar(select(AICall).where(AICall.tenant_id==user['tenant_id'],AICall.idempotency_key==request.idempotency_key))
    if existing:
        if existing.request_hash!=fingerprint:raise HTTPException(409,'Ключ уже использован для другого AI-запроса')
        return existing,False
    for budget,ledger in pairs:
        changed=db.execute(update(AIMonthLedger).where(AIMonthLedger.id==ledger.id,AIMonthLedger.tenant_id==user['tenant_id'],
            AIMonthLedger.spent_units+AIMonthLedger.reserved_units+reserve_units<=budget.monthly_limit_units)
            .values(reserved_units=AIMonthLedger.reserved_units+reserve_units,version=AIMonthLedger.version+1),
            execution_options={'synchronize_session':False})
        if not changed.rowcount:raise HTTPException(409,'AI-бюджет исчерпан с учётом резервов')
        db.refresh(ledger);ledger.reserved=amount(ledger.reserved_units)
    row=AICall(tenant_id=user['tenant_id'],idempotency_key=request.idempotency_key,request_hash=fingerprint,
        input_hash=digest(request.input_text),cache_key=cache_key,user_key=key,task_code=request.task_code,
        data_class=request.data_class,operation=request.operation,provider=config['provider'],model=config['model'],
        prompt_version=request.prompt_version,schema_hash=schema_hash,route_version=config['version'],month=month,
        reservation=reserve_cost,reservation_units=reserve_units)
    db.add(row);db.flush();return row,True


def metadata(row):
    result={key:str(getattr(row,key)) if isinstance(getattr(row,key),Decimal) else getattr(row,key)
        for key in ('id','task_code','data_class','operation','provider','model','prompt_version','schema_hash',
            'input_hash','user_key','month','reservation','actual_cost','incurred_cost','tokens','latency_ms','attempts','status','failure_code')}
    result.update(reservation=str(amount(row.reservation_units)),actual_cost=str(amount(row.actual_cost_units)),incurred_cost=str(amount(row.incurred_cost_units)))
    return result


def settle(db,tenant,identity,cost,status,tokens=0,attempts=0,latency_ms=0,failure_code=None):
    initial=db.scalar(select(AICall).where(AICall.tenant_id==tenant,AICall.id==identity))
    if initial is None:raise HTTPException(404,'Вызов не найден')
    pairs=lock_budgets(db,tenant,initial.task_code,initial.user_key,initial.month)
    row=db.scalar(select(AICall).where(AICall.tenant_id==tenant,AICall.id==identity).with_for_update().execution_options(populate_existing=True))
    if row.status in {'completed','failed'}:
        if row.actual_cost_units==units(cost) and row.status==status:return row
        raise HTTPException(409,'Стоимость вызова уже закрыта другим результатом')
    cost_units=units(cost)
    if cost_units<row.incurred_cost_units:raise HTTPException(422,'Итоговая стоимость не может быть ниже известной стоимости попыток')
    for budget,ledger in pairs:
        changed=db.execute(update(AIMonthLedger).where(AIMonthLedger.id==ledger.id,AIMonthLedger.tenant_id==tenant,
            AIMonthLedger.reserved_units>=row.reservation_units).values(reserved_units=AIMonthLedger.reserved_units-row.reservation_units,
                spent_units=AIMonthLedger.spent_units+cost_units,version=AIMonthLedger.version+1),execution_options={'synchronize_session':False})
        if not changed.rowcount:raise HTTPException(409,'Резерв вызова не согласован со счётчиками')
        db.refresh(ledger)
        ledger.spent=amount(ledger.spent_units);ledger.reserved=amount(ledger.reserved_units)
        if budget.monthly_limit_units>0 and Decimal(ledger.spent_units)>=Decimal(budget.monthly_limit_units)*Decimal('.8'):
            old=db.scalar(select(AIBudgetAlert).where(AIBudgetAlert.tenant_id==tenant,AIBudgetAlert.scope==budget.scope,
                AIBudgetAlert.scope_key==budget.scope_key,AIBudgetAlert.month==row.month))
            if old is None:
                db.add(AIBudgetAlert(tenant_id=tenant,scope=budget.scope,scope_key=budget.scope_key,month=row.month))
                db.add(Notification(tenant_id=tenant,kind='ai.budget80',object_ref=f'{budget.scope}:{budget.scope_key}:{row.month}',
                    role='head',title='Локальный AI-протокол: учтено не менее 80% месячного бюджета'))
    row.actual_cost=cost;row.incurred_cost=cost;row.status=status;row.tokens=tokens;row.attempts=attempts;row.latency_ms=latency_ms
    row.actual_cost_units=cost_units;row.incurred_cost_units=cost_units
    row.failure_code='cost_overrun' if cost_units>row.reservation_units else failure_code
    return row


@dataclass
class GatewayOutcome:
    call:dict
    output:BaseModel|None
    cached:bool=False


class Gateway:
    def __init__(self,session_factory,providers:dict[str,ProviderProtocol]):
        self.sessions=session_factory;self.providers=providers;self.cache={}

    async def invoke(self,user,request:GatewayRequest,schema:type[BaseModel]):
        if schema.model_config.get('extra')!='forbid':raise ValueError('Ответ должен использовать строгую схему extra=forbid')
        schema_hash=digest(schema.model_json_schema())
        with self.sessions() as db:
            if not ai_global.is_enabled(db, user['tenant_id']):
                raise PermissionError(ai_global.OFF)
            config=route_config(db,user['tenant_id'],request.task_code,request.data_class)
        permitted_route(Route(config['provider'],config['region'],config['enabled']),request.data_class)
        supplier_web = request.task_code == SUPPLIER_TASK
        if supplier_web and (config['provider'], config['region'], request.data_class) != ('codex', 'foreign', 'public'):
            raise PermissionError('Поиск поставщиков использует публичный маршрут Codex')
        if request.task_code in PRIVATE_SUPPLIER_TASKS and (config['region'], request.data_class) != ('local', 'internal'):
            raise PermissionError('Конфиденциальные КП обрабатываются только локальным провайдером')
        # PP1's adapter owns both phases inside one reservation and deadline.
        retries = 0 if supplier_web else config['retries']
        provider=self.providers.get(config['provider'])
        # Only an injected adapter whose name and region match the route may run.
        if not provider or provider.name!=config['provider'] or provider.region!=config['region']:
            raise PermissionError('Провайдер маршрута не подключён на сервере')
        cache_key=digest({'tenant':user['tenant_id'],'user':user_key(user['id']),'task':request.task_code,
            'class':request.data_class,'operation':request.operation,'config':config,'prompt':request.prompt_version,
            'schema':schema_hash,'input':digest(request.input_text),'allowed':sorted(str(v) for v in request.allowed_numbers)})
        with self.sessions() as db:
            cached=request.deterministic and request.data_class=='public' and cache_key in self.cache
            row,fresh=reserve(db,user,request,config,schema_hash,cache_key,Decimal(0) if cached else None);db.commit();identity=row.id
            if not fresh:
                output=self.cache.get(cache_key) if row.status=='completed' else None
                return GatewayOutcome(metadata(row),schema.model_validate(output,strict=True) if output is not None else None,output is not None)
        # A cache hit is audited as a zero-cost call, with the same scoped limits.
        if request.deterministic and request.data_class=='public' and cache_key in self.cache:
            output=schema.model_validate(self.cache[cache_key],strict=True)
            with self.sessions() as db:
                row=settle(db,user['tenant_id'],identity,Decimal(0),'completed');db.commit()
                return GatewayOutcome(metadata(row),output,True)
        cost=Decimal(0);tokens=0;output=None;status='failed';failure='provider_failure';started=time.monotonic();attempts=0
        ground=grounder(request.task_code);best=None
        for index in range(retries+1):
            attempts=index+1
            allowance=((request.estimated_cost-cost)/(retries+1-index)).quantize(Q,rounding='ROUND_DOWN')
            if allowance<=0:failure='insufficient_attempt_reserve';break
            try:
                with self.sessions() as db:
                    if not ai_global.is_enabled(db, user['tenant_id']):
                        failure='global_off';break
                    fresh=route_config(db,user['tenant_id'],request.task_code,request.data_class)
                if fresh!=config:failure='route_changed';break
                attempt_request=request.model_copy(update={'estimated_cost':allowance})
                token=ATTEMPT_TIMEOUT.set(float(config['timeout_seconds']))
                try:result=await asyncio.wait_for(provider.invoke(attempt_request,config['model']),timeout=float(config['timeout_seconds']))
                finally:ATTEMPT_TIMEOUT.reset(token)
                if not isinstance(result,ProviderResult):raise RuntimeError('Provider billing contract mismatch')
                try:result=ProviderResult.model_validate(result.model_dump(),strict=True)
                except Exception:raise RuntimeError('Provider billing contract invalid') from None
                cost+=result.cost;tokens+=result.tokens
                if result.cost>allowance:failure='provider_cost_limit_exceeded';break
                try:
                    if request.task_code == QUOTE_TASK:
                        output=schema.model_validate_json(json.dumps(result.payload),strict=True)
                    else:
                        output=schema.model_validate(result.payload,strict=True)
                except (ValueError,TypeError):
                    failure='output_validation_failed';break
                if ground is not None:
                    # Items without a returned source are dropped with a note; a large loss asks for one corrective attempt
                    # and the cleaned report stays as the fallback.
                    output,invented,again=ground(output,request.allowed_numbers)
                    if again and index<retries and cost<request.estimated_cost:
                        best=output;output=None;failure='output_validation_failed'
                        note=correction(request.task_code,invented)
                        request=request.model_copy(update={'input_text':(request.input_text[:20000-len(note)]+note)})
                        continue
                elif not supplier_web and request.task_code != QUOTE_TASK and request.operation in {'complete','chat','extract'}:
                    invented=foreign_numbers(json.dumps(output.model_dump(mode='json'),ensure_ascii=False),request.allowed_numbers)
                    if invented:
                        output=None;failure='output_validation_failed'
                        # One corrective attempt: tell the model which numbers are not in the data.
                        if index<retries and cost<request.estimated_cost:
                            note=correction(request.task_code,invented)
                            request=request.model_copy(update={'input_text':(request.input_text[:20000-len(note)]+note)})
                            continue
                        break
                status='completed';failure=None;break
            except ProviderFailure as error:
                cost+=error.cost
                if error.cost>allowance:failure='provider_cost_limit_exceeded';break
                if error.retryable and index<retries and cost<request.estimated_cost:continue
                break
            except Exception:
                if best is not None:
                    # The corrective attempt did not finish; the cleaned first report stands.
                    output,status,failure=best,'completed',None;break
                # A timeout or unknown exception cannot prove zero billing.
                with self.sessions() as db:
                    row=db.scalar(select(AICall).where(AICall.tenant_id==user['tenant_id'],AICall.id==identity).with_for_update())
                    row.status='uncertain';row.incurred_cost=cost;row.incurred_cost_units=units(cost);row.tokens=tokens;row.attempts=attempts
                    row.failure_code='billing_uncertain';row.latency_ms=int((time.monotonic()-started)*1000);db.commit()
                    return GatewayOutcome(metadata(row),None)
        if status!='completed' and best is not None and failure not in {'provider_cost_limit_exceeded','route_changed'}:
            output,status,failure=best,'completed',None
        with self.sessions() as db:
            row=settle(db,user['tenant_id'],identity,cost,status,tokens,attempts,int((time.monotonic()-started)*1000),failure);db.commit()
            if status=='completed' and request.deterministic and request.data_class=='public':
                if len(self.cache)>=128:self.cache.pop(next(iter(self.cache)))
                self.cache[cache_key]=output.model_dump()
            return GatewayOutcome(metadata(row),output if status=='completed' else None)
