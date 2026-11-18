from decimal import Decimal
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,ConfigDict,Field,model_validator
from sqlalchemy import select,update
from sqlalchemy.exc import IntegrityError
from ..ai_models import AIRouteConfig,AIBudget,AIMonthLedger,AICall
from ..models import now
from ..workspace_models import Employee
from ..security import require,permissions,db_session,ROLES
from ..services.ai_gateway import route_config,user_key,metadata,settle,amount,units
from ..services.ai_policy import Route,permitted_route
from ..services.audit import log

router=APIRouter(prefix='/ai-gateway',tags=['ai-gateway'])


def present(row,fields):
    return {key:str(getattr(row,key)) if isinstance(getattr(row,key),Decimal) else getattr(row,key) for key in fields}


@router.get('')
def overview(response:Response,user=Depends(require('notifications.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    key=user_key(user['id']);admin='team.write' in permissions(user);month=now().strftime('%Y-%m')
    budgets=select(AIBudget).where(AIBudget.tenant_id==user['tenant_id'])
    calls=select(AICall).where(AICall.tenant_id==user['tenant_id'],AICall.month==month)
    if not admin:
        budgets=budgets.where(AIBudget.scope=='user',AIBudget.scope_key==key);calls=calls.where(AICall.user_key==key)
    usage=[]
    for budget in db.scalars(budgets):
        ledger=db.scalar(select(AIMonthLedger).where(AIMonthLedger.tenant_id==user['tenant_id'],
            AIMonthLedger.scope==budget.scope,AIMonthLedger.scope_key==budget.scope_key,AIMonthLedger.month==month))
        usage.append({**present(budget,('scope','scope_key','monthly_limit','version')),
            'monthly_limit':str(amount(budget.monthly_limit_units)),
            'spent':str(amount(ledger.spent_units) if ledger else Decimal(0)),'reserved':str(amount(ledger.reserved_units) if ledger else Decimal(0))})
    routes=[route_config(db,user['tenant_id'],row.task_code,row.data_class) for row in db.scalars(select(AIRouteConfig).where(AIRouteConfig.tenant_id==user['tenant_id']))]
    users=[{'key':key,'label':'Текущий вход'}]
    if admin:
        users.extend({'key':user_key(row.subject),'label':row.name} for row in db.scalars(select(Employee).where(
            Employee.tenant_id==user['tenant_id'],Employee.active.is_(True),Employee.subject.is_not(None))) if row.subject and user_key(row.subject)!=key)
        from ..local_account_models import LocalAccount
        known = {u['key'] for u in users}
        for account in db.scalars(select(LocalAccount).where(LocalAccount.tenant_id == user['tenant_id'], LocalAccount.active.is_(True))):
            account_key = user_key('local:'+account.id)
            if account_key not in known:
                users.append({'key': account_key, 'label': ', '.join(ROLES.get(r, r) for r in account.roles) or 'Участник команды'})
                known.add(account_key)
    from ..services.ai_jobs import TASKS
    names = {u['key']: u['label'] for u in users}
    names[key] = ', '.join(ROLES.get(r, r) for r in user['roles']) or 'Текущий вход'
    users[0]['label'] = names[key]
    for item in usage:
        if item['scope'] == 'user' and item['scope_key'] not in names:
            label = 'Участник команды (вход отключён)'
            users.append({'key': item['scope_key'], 'label': label})
            names[item['scope_key']] = label
    for item in usage:
        item['scope_label'] = ('Организация' if item['scope'] == 'tenant' else
            TASKS[item['scope_key']].label if item['scope'] == 'task' and item['scope_key'] in TASKS else
            'ИИ-функция' if item['scope'] == 'task' else names.get(item['scope_key'], 'Участник команды (вход отключён)'))
    return {'month':month,'current_user_key':key,'budget_users':users,'budgets':usage,'routes':routes,
        'calls':[metadata(row) for row in db.scalars(calls.order_by(AICall.created_at.desc()).limit(100))],
        'scope':'tenant' if admin else 'own_user','external_providers_enabled':any(row['enabled'] and row['provider']!='local_fixture' for row in routes),'external_writes':0,
        'generation_endpoint_available':False,'cost_basis':'injected_local_fixture_or_manual_reconciliation',
        'cache_basis':'bounded_ephemeral_process_memory_no_database_payloads'}


class RouteInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=0,strict=True)
    task_code:str=Field(pattern=r'^[a-z][a-z0-9_]{1,59}$')
    data_class:Literal['public','internal','pd']
    provider:Literal['local_fixture','codex','disabled_external']='local_fixture'
    model:str=Field(default='local-test',pattern=r'^[A-Za-z0-9._-]{1,100}$')
    region:Literal['local','ru','foreign']='local'
    enabled:bool=Field(default=False,strict=True)
    timeout_seconds:Decimal=Field(default=Decimal('1'),ge=Decimal('.01'),le=900,max_digits=5,decimal_places=2)  # IR23: web research needs ~420 s
    retries:int=Field(default=0,ge=0,le=2,strict=True)
    @model_validator(mode='after')
    def valid(self):
        if self.data_class=='pd' and self.region=='foreign':raise ValueError('Маршрут PD в зарубежный регион запрещён политикой проекта')
        if self.provider=='codex' and self.region!='foreign':raise ValueError('Codex работает через OpenAI: регион маршрута — зарубежный')
        if self.provider=='local_fixture' and self.region!='local':raise ValueError('Локальный тестовый протокол работает только в регионе local')
        if self.enabled and self.provider=='disabled_external':raise ValueError('Этот внешний адаптер не подключён')
        if self.provider!='codex' and self.timeout_seconds>30:raise ValueError('Время ожидания — не больше 30 секунд')
        return self


@router.put('/routes')
def route_save(body:RouteInput,user=Depends(require('team.write')),db=Depends(db_session)):
    row=db.scalar(select(AIRouteConfig).where(AIRouteConfig.tenant_id==user['tenant_id'],AIRouteConfig.task_code==body.task_code,AIRouteConfig.data_class==body.data_class))
    values=body.model_dump(exclude={'version'})
    if row is None:
        if body.version!=0:raise HTTPException(409,'Маршрут изменился')
        row=AIRouteConfig(tenant_id=user['tenant_id'],version=1,**values);db.add(row)
    else:
        changed=db.execute(update(AIRouteConfig).where(AIRouteConfig.tenant_id==user['tenant_id'],AIRouteConfig.id==row.id,
            AIRouteConfig.version==body.version).values(**values,version=body.version+1),execution_options={'synchronize_session':False})
        if not changed.rowcount:raise HTTPException(409,'Маршрут изменился')
    log(db,user,'ai.route_configured',body.model_dump(mode='json'))
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Маршрут уже создан')
    return route_config(db,user['tenant_id'],body.task_code,body.data_class)


class BudgetInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=0,strict=True)
    scope:Literal['tenant','task','user']
    scope_key:str=Field(min_length=1,max_length=100)
    monthly_limit:Decimal=Field(ge=0,le=1000000000000,max_digits=18,decimal_places=4)
    @model_validator(mode='after')
    def valid(self):
        import re
        valid=self.scope_key=='*' if self.scope=='tenant' else bool(re.fullmatch(r'[a-z][a-z0-9_]{1,59}',self.scope_key)) if self.scope=='task' else bool(re.fullmatch(r'[a-f0-9]{64}',self.scope_key))
        if not valid:raise ValueError('Ключ бюджета: организация *, задача — код, пользователь — безопасный ключ из шлюза')
        return self


@router.put('/budgets')
def budget_save(body:BudgetInput,user=Depends(require('team.write')),db=Depends(db_session)):
    row=db.scalar(select(AIBudget).where(AIBudget.tenant_id==user['tenant_id'],AIBudget.scope==body.scope,
        AIBudget.scope_key==body.scope_key).with_for_update().execution_options(populate_existing=True))
    ledger=db.scalar(select(AIMonthLedger).where(AIMonthLedger.tenant_id==user['tenant_id'],AIMonthLedger.scope==body.scope,
        AIMonthLedger.scope_key==body.scope_key,AIMonthLedger.month==now().strftime('%Y-%m')))
    if ledger and ledger.spent_units+ledger.reserved_units>units(body.monthly_limit):raise HTTPException(409,'Лимит ниже уже учтённых затрат и резервов текущего месяца')
    if row is None:
        if body.version!=0:raise HTTPException(409,'Бюджет изменился')
        row=AIBudget(tenant_id=user['tenant_id'],**body.model_dump(exclude={'version'}),monthly_limit_units=units(body.monthly_limit),version=1);db.add(row)
    else:
        changed=db.execute(update(AIBudget).where(AIBudget.id==row.id,AIBudget.tenant_id==user['tenant_id'],AIBudget.version==body.version)
            .values(monthly_limit=body.monthly_limit,monthly_limit_units=units(body.monthly_limit),version=body.version+1),execution_options={'synchronize_session':False})
        if not changed.rowcount:raise HTTPException(409,'Бюджет изменился')
    log(db,user,'ai.budget_configured',body.model_dump(mode='json'))
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Бюджет уже создан')
    db.refresh(row);return {**present(row,('scope','scope_key','monthly_limit','version')),'monthly_limit':str(amount(row.monthly_limit_units))}


class ProtocolCheck(BaseModel):
    model_config=ConfigDict(extra='forbid')
    task_code:str=Field(pattern=r'^[a-z][a-z0-9_]{1,59}$')
    data_class:Literal['public','internal','pd']


@router.post('/protocol-check')
def protocol_check(body:ProtocolCheck,user=Depends(require('notifications.read')),db=Depends(db_session)):
    config=route_config(db,user['tenant_id'],body.task_code,body.data_class)
    try:
        permitted_route(Route(config['provider'],config['region'],config['enabled']),body.data_class)
        allowed=config['provider']=='local_fixture' and config['region']=='local'
    except (PermissionError,ValueError):allowed=False
    return {'policy_allows_local_fixture':allowed,'route_version':config['version'],'provider_invoked':False,
        'runtime_injection_required':True,'external_calls':0,'input_text_accepted':False,'generated':False}


class Reconcile(BaseModel):
    model_config=ConfigDict(extra='forbid')
    actual_cost:Decimal=Field(ge=0,le=1000000000000,max_digits=18,decimal_places=4)
    source_note:str=Field(min_length=3,max_length=2000)


@router.post('/calls/{identity}/reconcile')
def reconcile(identity:str,body:Reconcile,user=Depends(require('team.write')),db=Depends(db_session)):
    row=db.scalar(select(AICall).where(AICall.tenant_id==user['tenant_id'],AICall.id==identity))
    if row is None:raise HTTPException(404,'Вызов не найден')
    if row.status not in {'uncertain','failed'}:raise HTTPException(422,'Ручная сверка предназначена для неопределённой стоимости')
    if len(body.source_note.strip())<3:raise HTTPException(422,'Укажите основание сверки стоимости')
    result=settle(db,user['tenant_id'],identity,body.actual_cost,'failed',row.tokens,row.attempts,row.latency_ms,'manually_reconciled')
    log(db,user,'ai.cost_reconciled',{'call_id':identity,'actual_cost':str(body.actual_cost),'source_note':body.source_note.strip()})
    db.commit();return metadata(result)
