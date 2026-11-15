import hashlib
import json
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..models import SKU
from ..workspace_models import ExternalChange
from ..change_models import PriceChange, AdvertisingChange, AdvertisingPolicy
from ..security import db_session, require, permissions
from ..services.audit import log
from ..services.operations import owned, claim, exception_task, resolve_task
from ..services.approval_gates import consume_gate
from ..services.change_reviews import source, current, require_current, percentage, economics_binding, visible_price_sources

router=APIRouter(prefix='/change-reviews',tags=['change-reviews'])
MODELS={'price_change':PriceChange,'advertising_change':AdvertisingChange}


def model_for(kind):
    if kind not in MODELS:raise HTTPException(404,'Тип предпросмотра не найден')
    return MODELS[kind]


def presentation(db,row,user=None):
    keys=('id','title','sku_id','system','before','after','source_snapshot','limits_snapshot','source_note',
        'status','reason','actor','rollback_of','version','created_at')
    result={key:getattr(row,key) for key in keys}
    result.update({'amount':format(row.amount,'.2f'),'baseline_amount':format(row.baseline_amount,'.2f'),
        'change_pct':str(row.change_pct) if row.change_pct is not None else None,'source_current':current(db,row),
        'dry_run':True,'external_writes':0,'margin_verified':False,'applied':False})
    if isinstance(row,AdvertisingChange):result['campaign']=row.campaign
    else:
        result['external_change_id']=row.external_change_id
        result['economics_evidence_id']=row.economics_evidence_id
        result['margin_verified']=bool(row.economics_evidence_id and result['source_current'])
        result['economics_status']=('current_manual_binding' if result['source_current'] else 'stale_manual_binding') if row.economics_evidence_id else 'unverified_legacy_or_policy_disabled'
        result['economics_verified_externally']=False
        result=visible_price_sources(result,user)
    return result


class NewChange(BaseModel):
    model_config=ConfigDict(extra='forbid')
    title:str=Field(min_length=3,max_length=200)
    sku_id:str
    system:Literal['wb','ozon']
    amount:Decimal=Field(ge=0,max_digits=18,decimal_places=2)
    source_note:str=Field(min_length=3,max_length=2000)
    idempotency_key:str=Field(min_length=8,max_length=120)
    campaign:str|None=Field(default=None,max_length=150)
    external_change_id:str|None=None
    economics_evidence_id:str|None=Field(default=None,min_length=1,max_length=100)
    @model_validator(mode='after')
    def valid(self):
        self.title,self.source_note,self.idempotency_key=self.title.strip(),self.source_note.strip(),self.idempotency_key.strip()
        if len(self.title)<3 or len(self.source_note)<3 or len(self.idempotency_key)<8:raise ValueError('Заполните название, источник и ключ создания')
        if self.campaign is not None:
            self.campaign=self.campaign.strip()
            if not self.campaign:raise ValueError('Укажите кампанию')
        return self


def fingerprint(values):
    return hashlib.sha256(json.dumps(values,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def existing(db,model,tenant,key,digest):
    row=db.scalar(select(model).where(model.tenant_id==tenant,model.idempotency_key==key))
    if row and row.request_hash!=digest:raise HTTPException(409,'Ключ создания уже использован для другого предпросмотра')
    return row


def save_new(db,user,row,kind):
    db.add(row)
    try:
        db.flush()
        exception_task(db,user['tenant_id'],'price_change_approve' if kind=='price_change' else 'advertising_change_approve',
            row.id,'Рассмотреть DRY-предпросмотр: '+row.title,'head')
        log(db,user,'change.preview_created',{'id':row.id,'kind':kind,'before':row.before,'after':row.after,
            'source_snapshot':row.source_snapshot,'limits_snapshot':row.limits_snapshot,'dry_run':True,'rollback_of':row.rollback_of})
        db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Предпросмотр с таким ключом уже создан')
    db.refresh(row);return presentation(db,row,user)


@router.get('/policies/advertising')
def advertising_policies(response:Response,user=Depends(require('sales.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return [{key:str(getattr(row,key)) if isinstance(getattr(row,key),Decimal) else getattr(row,key)
        for key in ('sku_id','system','campaign','baseline_budget','budget_ceiling','source_note','version')}
        for row in db.scalars(select(AdvertisingPolicy).where(AdvertisingPolicy.tenant_id==user['tenant_id']))]


class AdvertisingSettings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=0,strict=True)
    sku_id:str
    system:Literal['wb','ozon']
    campaign:str=Field(min_length=1,max_length=150)
    baseline_budget:Decimal=Field(ge=0,max_digits=18,decimal_places=2)
    budget_ceiling:Decimal=Field(gt=0,max_digits=18,decimal_places=2)
    source_note:str=Field(min_length=3,max_length=2000)
    @model_validator(mode='after')
    def valid(self):
        self.campaign,self.source_note=self.campaign.strip(),self.source_note.strip()
        if not self.campaign or len(self.source_note)<3 or self.baseline_budget>self.budget_ceiling:raise ValueError('Базовый дневной бюджет не должен превышать потолок; нужны кампания и источник')
        return self


@router.put('/policies/advertising')
def advertising_policy_save(body:AdvertisingSettings,user=Depends(require('team.write')),db=Depends(db_session)):
    sku=owned(db,SKU,body.sku_id,user['tenant_id'])
    if sku.status=='archived':raise HTTPException(422,'Товар архивный')
    row=db.scalar(select(AdvertisingPolicy).where(AdvertisingPolicy.tenant_id==user['tenant_id'],
        AdvertisingPolicy.sku_id==body.sku_id,AdvertisingPolicy.system==body.system,AdvertisingPolicy.campaign==body.campaign))
    values=body.model_dump(exclude={'version'})
    if row is None:
        if body.version!=0:raise HTTPException(409,'Лимиты изменились; обновите страницу')
        row=AdvertisingPolicy(tenant_id=user['tenant_id'],version=1,**values);db.add(row)
    else:
        result=db.execute(update(AdvertisingPolicy).where(AdvertisingPolicy.id==row.id,AdvertisingPolicy.tenant_id==user['tenant_id'],
            AdvertisingPolicy.version==body.version).values(**values,version=body.version+1),execution_options={'synchronize_session':False})
        if not result.rowcount:raise HTTPException(409,'Лимиты изменились; обновите страницу')
    log(db,user,'advertising.limits_updated',body.model_dump(mode='json'))
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Лимиты уже созданы')
    db.refresh(row)
    return {key:str(getattr(row,key)) if isinstance(getattr(row,key),Decimal) else getattr(row,key) for key in AdvertisingSettings.model_fields}


@router.get('/{kind}')
def listing(kind:str,response:Response,user=Depends(require('sales.read')),db=Depends(db_session)):
    model=model_for(kind);response.headers['Cache-Control']='no-store'
    return [presentation(db,row,user) for row in db.scalars(select(model).where(model.tenant_id==user['tenant_id']).order_by(model.created_at.desc()))]


@router.post('/{kind}',status_code=201)
def create(kind:str,body:NewChange,user=Depends(require('sales.write')),db=Depends(db_session)):
    model=model_for(kind)
    if body.economics_evidence_id and 'finance.read' not in permissions(user):raise HTTPException(403,'Нужен доступ к финансовому расчёту цены')
    if (kind=='advertising_change')!=(body.campaign is not None):raise HTTPException(422,'Рекламному предпросмотру нужна кампания; ценовому — отдельный запрос без кампании')
    if kind=='advertising_change' and body.economics_evidence_id:raise HTTPException(422,'Экономика цены не относится к рекламному бюджету')
    if kind=='advertising_change' and body.external_change_id:raise HTTPException(422,'Прежние ценовые предпросмотры не относятся к рекламе')
    digest=fingerprint(body.model_dump(mode='json',exclude={'economics_evidence_id'} if body.economics_evidence_id is None else set()))
    prior=existing(db,model,user['tenant_id'],body.idempotency_key,digest)
    if prior:return {**presentation(db,prior,user),'unchanged':True}
    snapshot,limits=source(db,user['tenant_id'],body.sku_id,body.system,body.campaign,lock=True)
    if kind=='price_change':
        baseline=Decimal(snapshot['price'])
        if baseline<=0:raise HTTPException(422,'Текущая цена должна быть положительной')
        if body.amount<=0:raise HTTPException(422,'Новая цена должна быть положительной')
        if not Decimal(limits['price_floor'])<=body.amount<=Decimal(limits['price_ceiling']):raise HTTPException(422,'Цена вне коридора SKU')
        if body.external_change_id:
            legacy=owned(db,ExternalChange,body.external_change_id,user['tenant_id'])
            if legacy.operation!='price' or legacy.object_ref!=body.sku_id or legacy.system!=body.system or legacy.before!={'price':format(baseline,'.2f')} or legacy.after!={'price':format(body.amount,'.2f')}:
                raise HTTPException(409,'Исходный DRY-предпросмотр не соответствует текущей цене и запросу')
        binding=economics_binding(db,user['tenant_id'],body.sku_id,body.system,body.amount,body.economics_evidence_id,True)
        if binding:
            if 'finance.read' not in permissions(user):raise HTTPException(403,'Экономическое свидетельство цены требует права финансового чтения')
            snapshot={**snapshot,'economics_binding':binding}
        key='price';extra={'external_change_id':body.external_change_id,'economics_evidence_id':body.economics_evidence_id}
    else:
        baseline=Decimal(limits['baseline_budget'])
        if body.amount>Decimal(limits['budget_ceiling']):raise HTTPException(422,'Дневной бюджет превышает потолок команды')
        key='daily_budget';extra={'campaign':body.campaign}
    if baseline==body.amount:raise HTTPException(422,'Новое значение совпадает с исходным')
    row=model(tenant_id=user['tenant_id'],title=body.title,sku_id=body.sku_id,system=body.system,
        before={key:format(baseline,'.2f')},after={key:format(body.amount,'.2f')},baseline_amount=baseline,
        amount=body.amount,change_pct=percentage(baseline,body.amount),source_snapshot=snapshot,limits_snapshot=limits,
        source_note=body.source_note,actor=user['id'],idempotency_key=body.idempotency_key,request_hash=digest,**extra)
    return save_new(db,user,row,kind)


class Decision(BaseModel):
    version:int=Field(ge=1,strict=True)
    action:Literal['approve','reject']
    reason:str=Field(min_length=3,max_length=2000)


@router.patch('/{kind}/{identity}')
def decision(kind:str,identity:str,body:Decision,user=Depends(require('sales.write')),db=Depends(db_session)):
    model=model_for(kind)
    if not set(user['roles'])&{'head','admin'}:raise HTTPException(403,'Внутреннее решение принимает руководитель')
    row=owned(db,model,identity,user['tenant_id'])
    if row.status!='draft':raise HTTPException(422,'Предпросмотр уже рассмотрен')
    from ..services.decision_duties import check as check_duties
    check_duties(db,user,kind,row.actor,body.reason,row.id)
    if len(body.reason.strip())<3:raise HTTPException(422,'Укажите основание решения')
    if body.action=='approve':
        require_current(db,row)
        consume_gate(db,user,kind,row,'approve_dry_run')
    claim(db,row,body.version);row.status='approved' if body.action=='approve' else 'rejected';row.reason=body.reason.strip()
    resolve_task(db,user['tenant_id'],'price_change_approve' if kind=='price_change' else 'advertising_change_approve',row.id)
    log(db,user,'change.dry_decision',{'id':row.id,'kind':kind,'action':body.action,'reason':row.reason,'applied':False,'external_writes':0})
    db.commit();return presentation(db,row,user)


class Reverse(BaseModel):
    version:int=Field(ge=1,strict=True)
    idempotency_key:str=Field(min_length=8,max_length=120)
    source_note:str=Field(min_length=3,max_length=2000)
    economics_evidence_id:str|None=Field(default=None,min_length=1,max_length=100)


@router.post('/{kind}/{identity}/reverse-preview',status_code=201)
def reverse(kind:str,identity:str,body:Reverse,user=Depends(require('sales.write')),db=Depends(db_session)):
    if body.economics_evidence_id and 'finance.read' not in permissions(user):raise HTTPException(403,'Нужен доступ к финансовому расчёту цены')
    model=model_for(kind);digest=fingerprint({'original_id':identity,**body.model_dump(exclude={'economics_evidence_id'} if body.economics_evidence_id is None else set())})
    prior=existing(db,model,user['tenant_id'],body.idempotency_key,digest)
    if prior:return {**presentation(db,prior,user),'unchanged':True}
    original=owned(db,model,identity,user['tenant_id'])
    if original.version!=body.version:raise HTTPException(409,'Предпросмотр изменился')
    if original.status!='approved' or original.rollback_of:raise HTTPException(422,'Обратный предпросмотр доступен для исходного утверждённого решения')
    require_current(db,original)
    if kind=='price_change' and not Decimal(original.limits_snapshot['price_floor'])<=original.baseline_amount<=Decimal(original.limits_snapshot['price_ceiling']):
        raise HTTPException(422,'Обратная цена выходит за текущий коридор SKU')
    if len(body.source_note.strip())<3:raise HTTPException(422,'Укажите основание обратного предпросмотра')
    snapshot=dict(original.source_snapshot)
    if kind=='price_change':
        binding=economics_binding(db,user['tenant_id'],original.sku_id,original.system,original.baseline_amount,body.economics_evidence_id,True)
        if binding:
            if 'finance.read' not in permissions(user):raise HTTPException(403,'Экономическое свидетельство цены требует права финансового чтения')
            snapshot['economics_binding']=binding
        extras={'external_change_id':None,'economics_evidence_id':body.economics_evidence_id}
    else:
        if body.economics_evidence_id:raise HTTPException(422,'Экономика цены не относится к рекламному бюджету')
        extras={'campaign':original.campaign}
    row=model(tenant_id=user['tenant_id'],title='Обратный предпросмотр: '+original.title[:175],sku_id=original.sku_id,
        system=original.system,before=original.after,after=original.before,source_snapshot=snapshot,
        limits_snapshot=original.limits_snapshot,baseline_amount=original.amount,amount=original.baseline_amount,
        change_pct=percentage(original.amount,original.baseline_amount),source_note=body.source_note.strip(),actor=user['id'],
        rollback_of=original.id,idempotency_key=body.idempotency_key,request_hash=digest,**extras)
    return save_new(db,user,row,kind)
