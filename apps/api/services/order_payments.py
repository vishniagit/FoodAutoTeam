"""Standalone manual internal payment readiness, exact cents and source CAS."""
from ..security import effective_roles
from datetime import date,datetime,timezone,timedelta
from decimal import Decimal,InvalidOperation
from hashlib import sha256
import json
from uuid import UUID,uuid4
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictInt,StrictStr,field_validator,model_validator
from sqlalchemy import select,update,delete,func,cast,String,LargeBinary,case
from sqlalchemy.orm import load_only
from ..security import permissions
from ..workspace_models import PurchaseOrder,CashEntry
from ..order_payment_models import OrderPaymentPlan as Plan,OrderPaymentStage as Stage,OrderPaymentEvidence as Evidence
from zoneinfo import ZoneInfo

MAX_UNITS=999999999999999999
MAX_EVIDENCE=10000
STATES=('approved','in_transit','received')

def now():return datetime.now(timezone.utc)
def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
def digest(value):return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def money(units):return f'{units//100}.{units%100:02d}'
def cents(value):
    if isinstance(value,(float,bool)):raise ValueError('Exact decimal string required')
    try:number=Decimal(value)
    except (InvalidOperation,ValueError,TypeError):raise ValueError('Invalid money') from None
    scaled=number*100
    if not number.is_finite() or number<=0 or scaled!=scaled.to_integral_value() or scaled>MAX_UNITS:raise ValueError('Positive exact cents within bounds required')
    return int(scaled)
def read_right(user):return 'finance.read' in permissions(user) or 'buyer' in effective_roles(user) and 'procurement.read' in permissions(user)
def authorize(user,write=None):
    if not read_right(user):raise HTTPException(403,'Нет доступа к внутренним денежным обязательствам')
    allowed=bool(permissions(user)&{'procurement.order.write','finance.write'}) if write=='terms' else 'finance.write' in permissions(user)
    if write and not allowed:raise HTTPException(403,'Нет права менять этот этап платёжного плана')

def valid_ref(value):
    value=value.strip()
    if len(value)<3 or any(ord(c)<32 for c in value) or any(part in value.casefold() for part in ('://','www.','?','@','bearer','password','api_key','secret','token=')):raise ValueError('Plain human reference without credentials required')
    return value
class BaseInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:StrictInt=Field(ge=0,le=2147483646)
    order_version:StrictInt=Field(ge=1,le=2147483647)
    idempotency_key:StrictStr
    source_ref:StrictStr=Field(min_length=3,max_length=200)
    source_note:StrictStr=Field(min_length=3,max_length=500)
    @field_validator('idempotency_key')
    @classmethod
    def uuid(cls,value):
        try:return str(UUID(value))
        except ValueError:raise ValueError('UUID required') from None
    @field_validator('source_ref')
    @classmethod
    def reference(cls,value):return valid_ref(value)
    @field_validator('source_note')
    @classmethod
    def note(cls,value):
        value=value.strip()
        if len(value)<3 or any(ord(c)<32 for c in value):raise ValueError('Plain source note required')
        return value
class StageInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    stage_id:StrictStr=Field(pattern='^[a-zA-Z0-9_.-]{1,60}$')
    label:StrictStr=Field(min_length=3,max_length=200)
    due_on:date
    amount:Decimal
    cash_entry_id:StrictStr|None=Field(default=None,min_length=1,max_length=128)
    cash_source_hash:StrictStr|None=Field(default=None,pattern='^[0-9a-f]{64}$')
    @model_validator(mode='after')
    def link_pair(self):
        if bool(self.cash_entry_id)!=bool(self.cash_source_hash):raise ValueError('Cash ID and exact source hash must be supplied together')
        return self
    @field_validator('amount',mode='before')
    @classmethod
    def exact(cls,value):return Decimal(money(cents(value)))
    @field_validator('due_on',mode='before')
    @classmethod
    def dates(cls,value):
        if type(value) is date:return value
        if isinstance(value,str) and len(value)==10:
            try:return date.fromisoformat(value)
            except ValueError:pass
        raise ValueError('ISO date required')
    @field_validator('due_on')
    @classmethod
    def bounds(cls,value):
        if not date(2000,1,1)<=value<=date(2100,12,31):raise ValueError('Unsupported date')
        return value
class TermsInput(BaseInput):stages:list[StageInput]=Field(min_length=1,max_length=20)
class ActionInput(BaseInput):pass
class PaymentInput(BaseInput):
    stage_id:StrictStr=Field(pattern='^[a-zA-Z0-9_.-]{1,60}$')
    amount:Decimal
    paid_on:date
    @field_validator('amount',mode='before')
    @classmethod
    def exact(cls,value):return Decimal(money(cents(value)))
    @field_validator('paid_on',mode='before')
    @classmethod
    def dates(cls,value):return StageInput.dates(value)

def order(db,user,identity,lock=False,version=None):
    if lock:
        claim=db.execute(update(PurchaseOrder).where(PurchaseOrder.tenant_id==user['tenant_id'],PurchaseOrder.id==identity,PurchaseOrder.version==version)
            .values(version=PurchaseOrder.version,updated_at=PurchaseOrder.updated_at),execution_options={'synchronize_session':False})
        if claim.rowcount!=1:
            if not db.scalar(select(PurchaseOrder.id).where(PurchaseOrder.tenant_id==user['tenant_id'],PurchaseOrder.id==identity)):raise HTTPException(404,'Заказ не найден')
            raise HTTPException(409,'Версия заказа изменилась')
    row=db.scalar(select(PurchaseOrder).options(load_only(PurchaseOrder.id,PurchaseOrder.tenant_id,PurchaseOrder.version,PurchaseOrder.supplier_id,PurchaseOrder.sku_id,PurchaseOrder.quantity,PurchaseOrder.unit_cost,PurchaseOrder.status,PurchaseOrder.expected_on,PurchaseOrder.approved_by,raiseload=True))
        .where(PurchaseOrder.tenant_id==user['tenant_id'],PurchaseOrder.id==identity).execution_options(populate_existing=True))
    if row is None:raise HTTPException(404,'Заказ не найден')
    try:total=cents(row.unit_cost)*row.quantity
    except (ValueError,ArithmeticError):raise HTTPException(409,'Недопустимое денежное основание заказа') from None
    if type(row.quantity) is not int or row.quantity<=0 or total>MAX_UNITS:raise HTTPException(409,'Заказ превышает поддерживаемую сумму')
    return row,total

def order_hash(row,total):return digest({'id':row.id,'version':row.version,'supplier_id':row.supplier_id,'sku_id':row.sku_id,'quantity':row.quantity,'total_units':total,'status':row.status,'expected_on':str(row.expected_on),'approved_by':row.approved_by})
def plan(db,user,identity,by_order=False):
    query=select(Plan).where(Plan.tenant_id==user['tenant_id'],Plan.order_id==identity if by_order else Plan.id==identity)
    row=db.scalar(query.execution_options(populate_existing=True))
    return row

def stage_rows(db,user,identity):
    rows=list(db.scalars(select(Stage).where(Stage.tenant_id==user['tenant_id'],Stage.plan_id==identity).order_by(Stage.stage_id).limit(21)))
    if not 1<=len(rows)<=20 or len({r.stage_id for r in rows})!=len(rows) or any(not 0<r.amount_units<=MAX_UNITS for r in rows):raise HTTPException(409,'Недопустимый график платежей')
    return rows

def payments(db,user,identity):
    rows=db.execute(select(Evidence.payment_stage_id,Evidence.payment_units).where(Evidence.tenant_id==user['tenant_id'],Evidence.plan_id==identity,Evidence.action=='payment').limit(MAX_EVIDENCE+1)).all()
    if len(rows)>MAX_EVIDENCE or any(not isinstance(value,int) or not 0<value<=MAX_UNITS or not key for key,value in rows):raise HTTPException(409,'Недопустимые или слишком большие источники оплат')
    totals={}
    for key,value in rows:totals[key]=totals.get(key,0)+value
    if sum(totals.values())>MAX_UNITS:raise HTTPException(409,'Сумма оплат превышает границы')
    return totals

def cash_snapshot(row):return {'id':row.id,'day':row.day.isoformat(),'amount':str(row.amount),'label':row.label,'actual':row.actual}
def cash(db,user,identity,lock=False):
    if lock:db.execute(update(CashEntry).where(CashEntry.tenant_id==user['tenant_id'],CashEntry.id==identity).values(updated_at=CashEntry.updated_at),execution_options={'synchronize_session':False})
    return db.scalar(select(CashEntry).where(CashEntry.tenant_id==user['tenant_id'],CashEntry.id==identity).execution_options(populate_existing=True))
def link_hash(db,user,stage,lock=False):
    if stage.cash_entry_id is None:return None
    row=cash(db,user,stage.cash_entry_id,lock)
    if row is None:raise HTTPException(404,'Ручная строка ДДС не найдена')
    if row.actual or row.day!=stage.due_on or row.amount!=-Decimal(money(cents(stage.amount))):raise HTTPException(422,'Связь ДДС требует совпадения плановой даты и полной суммы выбытия')
    actual=digest(cash_snapshot(row))
    if stage.cash_source_hash!=actual:raise HTTPException(409,'Выбранная строка ДДС изменилась; перечитайте источник')
    return actual

def snapshot(row,stages,paid):return {'plan_id':row.id,'order_id':row.order_id,'order_version':row.order_version,'order_hash':row.order_hash,'version':row.version,'status':row.status,'total_units':row.total_units,'source_ref':row.source_ref,'source_note':row.source_note,
    'stages':[{'stage_id':s.stage_id,'label':s.label,'due_on':s.due_on.isoformat(),'amount_units':s.amount_units,'cash_entry_id':s.cash_entry_id,'cash_source_hash':s.cash_source_hash} for s in stages],
    'paid_units_by_stage':dict(sorted(paid.items())),'bank_execution':False,'payment_authorization':False,'company_approval':False,'currency':'RUB'}
def payload(row):return {'plan_id':row.plan_id,'sequence':row.sequence,'action':row.action,'order_version':row.order_version,'actor_hash':row.actor_hash,'request_hash':row.request_hash,'previous_hash':row.previous_hash,'snapshot':row.snapshot,'payment_stage_id':row.payment_stage_id,'payment_units':row.payment_units,'payment_on':row.payment_on.isoformat() if row.payment_on else None,'created_at':utc(row.created_at).isoformat()}
def source_current(db,user,row):
    current,total=order(db,user,row.order_id)
    return current.version==row.order_version and current.status in STATES and order_hash(current,total)==row.order_hash

def present(db,user,row):
    stages=stage_rows(db,user,row.id);paid=payments(db,user,row.id)
    if sum(s.amount_units for s in stages)!=row.total_units or any(paid.get(s.stage_id,0)>s.amount_units for s in stages) or set(paid)-{s.stage_id for s in stages}:raise HTTPException(409,'График расходится с оплатами')
    tail=bounded_evidence(db,select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.plan_id==row.id,Evidence.sequence==row.version))
    if tail is None or tail.fingerprint!=row.head_hash or tail.snapshot.get('plan')!=snapshot(row,stages,paid):raise HTTPException(409,'Текущий план расходится с основанием')
    items=[]
    for stage in stages:
        link_current=None
        if stage.cash_entry_id and 'finance.read' in permissions(user):
            entry=cash(db,user,stage.cash_entry_id)
            link_current=bool(entry and digest(cash_snapshot(entry))==stage.cash_source_hash)
        actual=paid.get(stage.stage_id,0)
        items.append({'stage_id':stage.stage_id,'label':stage.label,'due_on':str(stage.due_on),'amount':money(stage.amount_units),'paid':money(actual),'remaining':money(stage.amount_units-actual),'state':'paid' if actual==stage.amount_units else 'partial' if actual else 'planned','cash_entry_id':stage.cash_entry_id if 'finance.read' in permissions(user) else None,'cash_source_hash':stage.cash_source_hash if 'finance.read' in permissions(user) else None,'cash_link_current':link_current,'cash_link_visible':'finance.read' in permissions(user)})
    return {'id':row.id,'order_id':row.order_id,'order_version':row.order_version,'version':row.version,'status':row.status,'total':money(row.total_units),'paid':money(sum(paid.values())),'stages':items,'source_ref':row.source_ref,'source_note':row.source_note,'source_current':source_current(db,user,row),'created_at':utc(row.created_at).isoformat(),'updated_at':utc(row.updated_at).isoformat(),'currency':'RUB','internal_readiness_only':True,'bank_execution':False,'company_approval':False}

def bounded_evidence(db,query):
    text=cast(Evidence.snapshot,String);length=func.octet_length(text) if db.get_bind().dialect.name=='postgresql' else func.length(cast(text,LargeBinary))
    raw=db.execute(query.with_only_columns(Evidence.id,case((length<=32768,Evidence.snapshot),else_=None).label('bounded'))).first()
    if raw is None:return None
    if not isinstance(raw.bounded,dict):raise HTTPException(409,'Основание свидетельства недоступно')
    row=db.scalar(query.options(load_only(Evidence.id,Evidence.tenant_id,Evidence.plan_id,Evidence.sequence,Evidence.action,Evidence.order_version,Evidence.actor_hash,Evidence.idempotency_key,Evidence.request_hash,Evidence.previous_hash,Evidence.fingerprint,Evidence.payment_stage_id,Evidence.payment_units,Evidence.payment_on,Evidence.created_at,raiseload=True)))
    from sqlalchemy.orm.attributes import set_committed_value
    set_committed_value(row,'snapshot',raw.bounded)
    if digest(payload(row))!=row.fingerprint:raise HTTPException(409,'Основание свидетельства повреждено')
    return row

def evidence_present(db,user,row):
    current=plan(db,user,row.plan_id)
    if current is None:raise HTTPException(404,'План не найден')
    visible=json.loads(json.dumps(row.snapshot))
    if 'finance.read' not in permissions(user):
        for stage in visible.get('plan',{}).get('stages',[]):stage.pop('cash_entry_id',None);stage.pop('cash_source_hash',None)
        if row.action!='terms':
            visible.pop('event_source_ref',None);visible.pop('event_source_note',None)
            if visible.get('payment'):visible['payment'].pop('source_ref',None);visible['payment'].pop('source_note',None)
    return {'id':row.id,'plan_id':row.plan_id,'sequence':row.sequence,'action':row.action,'order_version':row.order_version,'snapshot':visible,'frozen_plan':{'version':visible['plan']['version'],'status':visible['plan']['status'],'total':money(visible['plan']['total_units']),'source_ref':visible['plan']['source_ref'],'source_note':visible['plan']['source_note'],'stages':[{'stage_id':stage['stage_id'],'label':stage['label'],'due_on':stage['due_on'],'amount':money(stage['amount_units'])} for stage in visible['plan']['stages']]},'payment':{'stage_id':row.payment_stage_id,'amount':money(row.payment_units),'paid_on':str(row.payment_on)} if row.action=='payment' else None,'created_at':utc(row.created_at).isoformat(),'immutable':True,'source_current':source_current(db,user,current) and current.version==row.sequence,'bank_execution':False,'payment_authorization':False}

def save(db,user,order_id,body,action):
    authorize(user,'terms' if action=='terms' else 'finance')
    if action=='terms' and any(stage.cash_entry_id for stage in body.stages) and 'finance.read' not in permissions(user):raise HTTPException(403,'Связи ручного ДДС доступны только с finance.read')
    request_hash=digest({'actor':user['id'],'order':order_id,'action':action,'body':body.model_dump(mode='json')})
    def original():return bounded_evidence(db,select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.idempotency_key==body.idempotency_key))
    previous_request=original()
    if previous_request:
        if previous_request.request_hash!=request_hash:raise HTTPException(409,'Ключ запроса занят другими параметрами')
        return {**evidence_present(db,user,previous_request),'unchanged':True}
    source,total=order(db,user,order_id,True,body.order_version)
    if source.status not in STATES:raise HTTPException(422,'Нужен ранее утверждённый заказ')
    previous_request=original()
    if previous_request:
        if previous_request.request_hash!=request_hash:raise HTTPException(409,'Ключ запроса занят другими параметрами')
        return {**evidence_present(db,user,previous_request),'unchanged':True}
    row=plan(db,user,order_id,True)
    if (row.version if row else 0)!=body.version:raise HTTPException(409,'Версия платёжного плана изменилась')
    if row and row.version>=2147483646:raise HTTPException(409,'Достигнута граница версии')
    prior=bounded_evidence(db,select(Evidence).where(Evidence.tenant_id==user['tenant_id'],Evidence.plan_id==row.id).order_by(Evidence.sequence.desc()).limit(1)) if row else None
    stages=stage_rows(db,user,row.id) if row else []
    if row and (prior is None or prior.sequence!=row.version or prior.fingerprint!=row.head_hash or prior.snapshot.get('plan')!=snapshot(row,stages,payments(db,user,row.id))):raise HTTPException(409,'План расходится с неизменяемым основанием')
    paid=payments(db,user,row.id) if row else {}
    event_payment=None
    if action=='terms':
        if len({s.stage_id for s in body.stages})!=len(body.stages):raise HTTPException(422,'Повтор этапа оплаты')
        new={s.stage_id:s for s in body.stages}
        if sum(cents(s.amount) for s in body.stages)!=total:raise HTTPException(422,'Сумма этапов должна точно равняться сумме заказа')
        if set(paid)-set(new) or any(amount>cents(new[key].amount) for key,amount in paid.items()):raise HTTPException(422,'Нельзя удалить или уменьшить уже оплаченный этап')
        if 'finance.read' not in permissions(user) and any(stage.cash_entry_id and (stage.stage_id not in new or new[stage.stage_id].cash_entry_id!=stage.cash_entry_id) for stage in stages):raise HTTPException(403,'Изменение существующей связи ДДС требует finance.read')
        # Stable sorted CashEntry locks after Order; unique declared links close cross-order races.
        hashes={s.stage_id:link_hash(db,user,s,True) for s in sorted(body.stages,key=lambda s:s.cash_entry_id or '')}
        if row is None:
            row=Plan(id=str(uuid4()),tenant_id=user['tenant_id'],order_id=order_id,order_version=source.version,order_hash=order_hash(source,total),version=0,status='draft',total_units=total,source_ref=body.source_ref,source_note=body.source_note,head_hash='',created_at=now(),updated_at=now());db.add(row);db.flush()
        db.execute(delete(Stage).where(Stage.tenant_id==user['tenant_id'],Stage.plan_id==row.id))
        stages=[Stage(id=str(uuid4()),tenant_id=user['tenant_id'],plan_id=row.id,stage_id=s.stage_id,label=s.label,due_on=s.due_on,amount_units=cents(s.amount),cash_entry_id=s.cash_entry_id,cash_source_hash=hashes[s.stage_id]) for s in sorted(body.stages,key=lambda s:s.stage_id)]
        db.add_all(stages);row.status='draft';row.order_version=source.version;row.order_hash=order_hash(source,total);row.total_units=total;row.source_ref=body.source_ref;row.source_note=body.source_note
    else:
        if row is None:raise HTTPException(404,'План ещё не задан')
        if row.order_version!=source.version or row.order_hash!=order_hash(source,total):raise HTTPException(409,'Основание заказа изменилось; обновите условия')
        if action=='confirm':
            if row.status!='draft':raise HTTPException(422,'Подтверждается только черновик готовности')
            for stage in stages:
                if stage.cash_entry_id:
                    entry=cash(db,user,stage.cash_entry_id,True)
                    if not entry or digest(cash_snapshot(entry))!=stage.cash_source_hash:raise HTTPException(409,'Связанная строка ДДС изменилась')
            row.status='ready'
        elif action=='cancel':
            if row.status=='cancelled':raise HTTPException(422,'План уже отменён')
            row.status='cancelled'
        elif action=='payment':
            if row.status!='ready':raise HTTPException(422,'Нет подтверждённой внутренней готовности')
            stage=next((s for s in stages if s.stage_id==body.stage_id),None)
            if stage is None:raise HTTPException(404,'Этап не найден')
            if not date(2000,1,1)<=body.paid_on<=now().astimezone(ZoneInfo('Europe/Moscow')).date():raise HTTPException(422,'Факт оплаты не может быть из будущего')
            value=cents(body.amount)
            if value>stage.amount_units-paid.get(stage.stage_id,0):raise HTTPException(422,'Оплата превышает остаток этапа')
            event_payment={'stage_id':stage.stage_id,'amount_units':value,'paid_on':str(body.paid_on),'source_ref':body.source_ref,'source_note':body.source_note,'basis':'manually_reported_unverified_payment'}
        else:raise HTTPException(404,'Действие не поддерживается')
    row.version+=1;row.updated_at=now()
    entry=Evidence(id=str(uuid4()),tenant_id=user['tenant_id'],plan_id=row.id,sequence=row.version,action=action,order_version=source.version,actor_hash=sha256((user['tenant_id']+'|'+user['id']).encode()).hexdigest(),idempotency_key=body.idempotency_key,request_hash=request_hash,previous_hash=prior.fingerprint if prior else None,
        snapshot={'plan':snapshot(row,stages,{**paid,event_payment['stage_id']:paid.get(event_payment['stage_id'],0)+event_payment['amount_units']} if event_payment else paid),'event_source_ref':body.source_ref,'event_source_note':body.source_note,'payment':event_payment},payment_stage_id=event_payment['stage_id'] if event_payment else None,payment_units=event_payment['amount_units'] if event_payment else None,payment_on=body.paid_on if event_payment else None,created_at=now())
    entry.fingerprint=digest(payload(entry));row.head_hash=entry.fingerprint;db.add(entry);db.flush()
    return {**evidence_present(db,user,entry),'unchanged':False}


def calendar(db,user,start,opening=None):
    if 'finance.read' not in permissions(user):raise HTTPException(403,'Календарь ДДС требует finance.read')
    if start.weekday()!=0:raise HTTPException(422,'Начало календаря должно быть понедельником')
    if not date(2000,1,1)<=start<=date(2099,9,30):raise HTTPException(422,'Неподдерживаемое окно календаря')
    end=start+timedelta(weeks=13)
    raw_cash=db.scalars(select(CashEntry).where(CashEntry.tenant_id==user['tenant_id'],CashEntry.actual.is_(False),CashEntry.day>=start,CashEntry.day<end).order_by(CashEntry.day,CashEntry.id).limit(10001)).all()
    plans=list(db.scalars(select(Plan).where(Plan.tenant_id==user['tenant_id'],Plan.status=='ready').order_by(Plan.id).limit(1001)))
    if len(raw_cash)>10000 or len(plans)>1000:raise HTTPException(409,'Источники календаря превышают поддерживаемые границы')
    details=[];warnings=[];suppressed=set()
    views=calendar_views(db,user,plans,start,end)
    for view in views:
        if not view['source_current']:
            warnings.append({'plan_id':view['id'],'reason':'stale_order_source'});continue
        for stage in view['stages']:
            due=stage['due_on']
            if not start<=due<end:continue
            if stage['cash_entry_id'] and not stage['cash_link_current']:
                warnings.append({'plan_id':view['id'],'stage_id':stage['stage_id'],'reason':'stale_declared_cash_link'});continue
            if stage['cash_entry_id']:suppressed.add(stage['cash_entry_id'])
            remaining=stage['remaining_units']
            if remaining:details.append({'id':view['id']+':'+stage['stage_id'],'day':due,'label':stage['label'],'amount_units':-remaining,'basis':'confirmed_internal_remaining_obligation','plan_id':view['id'],'cash_entry_id':stage['cash_entry_id']})
    for entry in raw_cash:
        if entry.id in suppressed:continue
        if not entry.amount.is_finite() or entry.amount*100!=(entry.amount*100).to_integral_value() or abs(entry.amount)*100>MAX_UNITS:raise HTTPException(409,'Недопустимая сумма ручной строки ДДС')
        details.append({'id':entry.id,'day':entry.day,'label':entry.label,'amount_units':int(entry.amount*100),'basis':'existing_manual_planned_cash','plan_id':None,'cash_entry_id':entry.id})
    balance=None
    if opening is not None:
        if isinstance(opening,(float,bool)):raise HTTPException(422,'Начальный остаток задаётся точной строкой')
        try:scaled=Decimal(opening)*100
        except (InvalidOperation,TypeError,ValueError):raise HTTPException(422,'Недопустимый начальный остаток') from None
        if not scaled.is_finite() or scaled!=scaled.to_integral_value() or abs(scaled)>MAX_UNITS:raise HTTPException(422,'Недопустимый начальный остаток')
        balance=int(scaled)
    weeks=[]
    for index in range(13):
        day=start+timedelta(weeks=index);items=[item for item in details if day<=item['day']<day+timedelta(days=7)]
        movement=sum(item['amount_units'] for item in items)
        if balance is not None:balance+=movement
        weeks.append({'week':str(day),'movement':signed_money(movement),'balance':signed_money(balance) if balance is not None and not warnings else None,'gap':balance<0 if balance is not None and not warnings else None,
            'entries':[{**{key:value for key,value in item.items() if key not in ('amount_units','day')},'day':str(item['day']),'amount':signed_money(item['amount_units'])} for item in items]})
    return {'weeks':weeks,'start':str(start),'until':str(end),'currency':'RUB','as_of':now().isoformat(),'source_warnings':warnings,'complete':not warnings,'balance_missing_reason':'incomplete_sources' if warnings else 'opening_balance_not_supplied' if opening is None else None,
        'suppressed_declared_manual_entries':len(suppressed),'actual_payments_included':False,'external_writes':0,'limitations':['Только заявленные внутренние планы и ручные строки ДДС; банковские данные не подтверждены.','Непривязанные ручные строки могут описывать то же обязательство: автоматического сопоставления нет.','Связь ручной строки заявлена явно, проверяется по хэшу; у CashEntry нет версии.']}

def signed_money(value):return ('-' if value<0 else '')+money(abs(value))


def calendar_views(db,user,plans,start,end):
    """Fixed SQL batch count, caps before snapshot transfer/JSON decode."""
    if not plans:return []
    tenant=user['tenant_id'];ids=[row.id for row in plans]
    stages=list(db.scalars(select(Stage).where(Stage.tenant_id==tenant,Stage.plan_id.in_(ids)).order_by(Stage.plan_id,Stage.stage_id).limit(20001)))
    if len(stages)>20000:raise HTTPException(409,'Слишком большой график платежей')
    indexed={identity:[] for identity in ids}
    for stage in stages:indexed[stage.plan_id].append(stage)
    paid={identity:{} for identity in ids}
    facts=db.execute(select(Evidence.plan_id,Evidence.payment_stage_id,Evidence.payment_units).where(Evidence.tenant_id==tenant,Evidence.plan_id.in_(ids),Evidence.action=='payment').limit(MAX_EVIDENCE+1)).all()
    if len(facts)>MAX_EVIDENCE:raise HTTPException(409,'Слишком большая история фактов оплаты')
    for identity,key,value in facts:
        if not key or type(value) is not int or not 0<value<=MAX_UNITS:raise HTTPException(409,'Некорректное денежное свидетельство')
        paid[identity][key]=paid[identity].get(key,0)+value
    text_value=cast(Evidence.snapshot,String)
    size=func.octet_length(text_value) if db.get_bind().dialect.name=='postgresql' else func.length(cast(text_value,LargeBinary))
    tail_query=select(Evidence).join(Plan,(Plan.id==Evidence.plan_id)&(Plan.tenant_id==Evidence.tenant_id)&(Plan.version==Evidence.sequence)).where(Evidence.tenant_id==tenant,Evidence.plan_id.in_(ids))
    source_count,source_bytes=db.execute(tail_query.with_only_columns(func.count(Evidence.id),func.sum(size))).one()
    if source_count!=len(plans) or source_bytes is None or source_bytes>2097152:raise HTTPException(409,'Основания календаря отсутствуют или превышают2MiB')
    tail_fields=(Evidence.id,Evidence.tenant_id,Evidence.plan_id,Evidence.sequence,Evidence.action,Evidence.order_version,Evidence.actor_hash,Evidence.idempotency_key,Evidence.request_hash,Evidence.previous_hash,Evidence.fingerprint,Evidence.payment_stage_id,Evidence.payment_units,Evidence.payment_on,Evidence.created_at)
    tail_rows=db.execute(tail_query.options(load_only(*tail_fields,raiseload=True)).add_columns(case((size<=32768,Evidence.snapshot),else_=None))).all()
    from sqlalchemy.orm.attributes import set_committed_value
    tails={}
    for entry,value in tail_rows:
        if not isinstance(value,dict):raise HTTPException(409,'Некорректный снимок календаря')
        set_committed_value(entry,'snapshot',value)
        if digest(payload(entry))!=entry.fingerprint:raise HTTPException(409,'Снимок календаря повреждён')
        tails[entry.plan_id]=entry
    orders={row.id:row for row in db.scalars(select(PurchaseOrder).options(load_only(PurchaseOrder.id,PurchaseOrder.tenant_id,PurchaseOrder.version,PurchaseOrder.supplier_id,PurchaseOrder.sku_id,PurchaseOrder.quantity,PurchaseOrder.unit_cost,PurchaseOrder.status,PurchaseOrder.expected_on,PurchaseOrder.approved_by,raiseload=True)).where(PurchaseOrder.tenant_id==tenant,PurchaseOrder.id.in_({row.order_id for row in plans})))}
    linked_ids={stage.cash_entry_id for stage in stages if stage.cash_entry_id and start<=stage.due_on<end}
    cash_rows={row.id:row for row in db.scalars(select(CashEntry).where(CashEntry.tenant_id==tenant,CashEntry.id.in_(linked_ids)))} if linked_ids else {}
    result=[]
    for row in plans:
        own=indexed[row.id];totals=paid[row.id];tail=tails[row.id]
        if not 1<=len(own)<=20 or len({stage.stage_id for stage in own})!=len(own) or any(not 0<stage.amount_units<=MAX_UNITS for stage in own) or sum(stage.amount_units for stage in own)!=row.total_units or set(totals)-{stage.stage_id for stage in own} or any(totals.get(stage.stage_id,0)>stage.amount_units for stage in own):raise HTTPException(409,'План календаря расходится с оплатами')
        if tail.fingerprint!=row.head_hash or tail.snapshot.get('plan')!=snapshot(row,own,totals):raise HTTPException(409,'План календаря расходится с основанием')
        order_row=orders.get(row.order_id);current=False
        if order_row is not None:
            try:total=cents(order_row.unit_cost)*order_row.quantity
            except (ValueError,ArithmeticError):raise HTTPException(409,'Некорректное денежное основание заказа') from None
            if total>MAX_UNITS:raise HTTPException(409,'Сумма заказа выше границы')
            current=order_row.version==row.order_version and order_row.status in STATES and order_hash(order_row,total)==row.order_hash
        result.append({'id':row.id,'source_current':current,'stages':[{'stage_id':stage.stage_id,'label':stage.label,'due_on':stage.due_on,'remaining_units':stage.amount_units-totals.get(stage.stage_id,0),'cash_entry_id':stage.cash_entry_id,
            'cash_link_current':bool(stage.cash_entry_id in cash_rows and digest(cash_snapshot(cash_rows[stage.cash_entry_id]))==stage.cash_source_hash) if stage.cash_entry_id else None} for stage in own]})
    return result
