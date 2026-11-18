"""Human recorded comparisons: descriptive rates, no randomisation or traffic delivery."""
from ..security import effective_roles
import hashlib
import json
from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..experiment_models import ContentExperiment
from ..workspace_models import ContentCard
from ..security import actor, permissions, require, db_session
from ..services.audit import log
from ..services.operations import owned, claim
from ..services.content_quality import require_ready

router=APIRouter(prefix='/content-experiments',tags=['content-experiments'])


def reader(user=Depends(actor)):
    if not permissions(user)&{'content.read','sales.read'}:raise HTTPException(403,'Нет права читать контент или продажи')
    return user


def snapshot(card):
    return {key:getattr(card,key) for key in ('id','version','sku_id','channel','title','description','facts','status')}


def variants_current(db,tenant,variants,lock=False):
    rows=[]
    for variant in sorted(variants,key=lambda value:value['id']):
        query=select(ContentCard).where(ContentCard.tenant_id==tenant,ContentCard.id==variant['id'])
        card=db.scalar(query.with_for_update() if lock else query)
        if card is None or snapshot(card)!=variant:return False
        rows.append(card)
    return len(rows)==2


def locked_experiment(db,tenant,identity):
    row=db.scalar(select(ContentExperiment).where(ContentExperiment.tenant_id==tenant,ContentExperiment.id==identity))
    if row is None:raise HTTPException(404,'Сравнение не найдено')
    current=variants_current(db,tenant,row.variants,lock=True)
    row=db.scalar(select(ContentExperiment).where(ContentExperiment.tenant_id==tenant,
        ContentExperiment.id==identity).with_for_update().execution_options(populate_existing=True))
    return row,current


def presentation(db,row):
    observations=row.observations or {}
    rates={}
    for label in ('A','B'):
        data=observations.get(label)
        rates[label]=None if not data else {**data,
            'ctr_pct':str((Decimal(data['clicks'])*100/Decimal(data['impressions'])).quantize(Decimal('.01'))) if data['impressions'] else None,
            'order_conversion_pct':str((Decimal(data['orders'])*100/Decimal(data['clicks'])).quantize(Decimal('.01'))) if data['clicks'] else None}
    enough=all(observations.get(label,{}).get('impressions',0)>=row.minimum_impressions for label in ('A','B'))
    return {**{key:getattr(row,key) for key in ('id','sku_id','channel','title','period_start','period_end',
        'minimum_impressions','variants','observations','status','winner','reason','version')},
        'variants_current':variants_current(db,row.tenant_id,row.variants),'rates':rates,'minimum_exposure_met':enough,
        'analysis_basis':'descriptive_manual_counts','statistical_significance':None,
        'randomisation_verified':False,'causal_effect_verified':False,'external_writes':0,'traffic_managed':False}


class Create(BaseModel):
    model_config=ConfigDict(extra='forbid')
    title:str=Field(min_length=3,max_length=200)
    card_a_id:str
    card_b_id:str
    period_start:date
    period_end:date
    minimum_impressions:int=Field(default=100,ge=1,le=100000000,strict=True)
    idempotency_key:str=Field(min_length=8,max_length=120)
    @model_validator(mode='after')
    def valid(self):
        self.title=self.title.strip()
        if len(self.title)<3 or self.card_a_id==self.card_b_id:raise ValueError('Укажите название и две разные карточки')
        if self.period_end<self.period_start or (self.period_end-self.period_start).days>365:raise ValueError('Период: от 1 до 366 календарных дней')
        return self


@router.get('')
def listing(response:Response,user=Depends(reader),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return [presentation(db,row) for row in db.scalars(select(ContentExperiment).where(
        ContentExperiment.tenant_id==user['tenant_id']).order_by(ContentExperiment.created_at.desc()))]


@router.get('/options')
def options(response:Response,user=Depends(reader),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return [{key:getattr(card,key) for key in ('id','sku_id','channel','title','status','version')}
        for card in db.scalars(select(ContentCard).where(ContentCard.tenant_id==user['tenant_id'],
            ContentCard.status=='approved').order_by(ContentCard.title,ContentCard.id))]


@router.post('',status_code=201)
def create(body:Create,user=Depends(require('content.write')),db=Depends(db_session)):
    fingerprint=hashlib.sha256(json.dumps(body.model_dump(mode='json'),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    existing=db.scalar(select(ContentExperiment).where(ContentExperiment.tenant_id==user['tenant_id'],ContentExperiment.idempotency_key==body.idempotency_key))
    if existing:
        if existing.request_hash!=fingerprint:raise HTTPException(409,'Ключ уже использован для другого сравнения')
        return {**presentation(db,existing),'unchanged':True}
    cards={identity:owned(db,ContentCard,identity,user['tenant_id']) for identity in sorted((body.card_a_id,body.card_b_id))}
    a,b=cards[body.card_a_id],cards[body.card_b_id]
    if a.status!='approved' or b.status!='approved':raise HTTPException(422,'Оба варианта должны быть утверждены')
    if a.sku_id!=b.sku_id or a.channel!=b.channel:raise HTTPException(422,'Варианты должны относиться к одному SKU и одной площадке')
    require_ready(db,user['tenant_id'],a);require_ready(db,user['tenant_id'],b)
    row=ContentExperiment(tenant_id=user['tenant_id'],sku_id=a.sku_id,channel=a.channel,request_hash=fingerprint,
        variants=[snapshot(a),snapshot(b)],**body.model_dump(exclude={'card_a_id','card_b_id'}))
    db.add(row)
    try:
        db.flush()
        log(db,user,'content.experiment_created',{'id':row.id,'variants':row.variants,'external_writes':0})
        db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Для SKU и площадки уже есть активное сравнение либо ключ создания')
    db.refresh(row)
    return presentation(db,row)


class Action(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=1,strict=True)
    action:Literal['start','complete','cancel']
    winner:Literal['A','B','tie','inconclusive']|None=None
    reason:str=Field(default='',max_length=2000)


@router.patch('/{identity}')
def action(identity:str,body:Action,user=Depends(require('content.write')),db=Depends(db_session)):
    row,current=locked_experiment(db,user['tenant_id'],identity)
    if body.action!='start' and not effective_roles(user)&{'head','admin'}:raise HTTPException(403,'Завершение или отмену фиксирует руководитель')
    if row.status in {'completed','cancelled'}:raise HTTPException(422,'Сравнение уже закрыто')
    if body.action=='start':
        if row.status!='draft':raise HTTPException(422,'Сравнение уже начато')
        if not current:raise HTTPException(409,'Вариант изменился; создайте новое сравнение')
    else:
        if len(body.reason.strip())<3:raise HTTPException(422,'Укажите основание решения')
        if body.action=='complete':
            if row.status!='running':raise HTTPException(422,'Сравнение ещё не начато')
            if not current:raise HTTPException(409,'Вариант изменился; результаты нельзя отнести к замороженным версиям')
            if body.winner is None:raise HTTPException(422,'Выберите результат, включая недостаточность данных')
            if body.winner!='inconclusive' and not presentation(db,row)['minimum_exposure_met']:raise HTTPException(422,'Для обоих вариантов не достигнут минимум показов; допустим результат «недостаточно данных»')
    claim(db,row,body.version)
    row.status={'start':'running','complete':'completed','cancel':'cancelled'}[body.action]
    row.winner=body.winner if body.action=='complete' else None;row.reason=body.reason.strip()
    log(db,user,'content.experiment_action',{'id':row.id,**body.model_dump(),'external_writes':0})
    db.commit();return presentation(db,row)


class Counts(BaseModel):
    model_config=ConfigDict(extra='forbid')
    impressions:int=Field(ge=0,le=1000000000,strict=True)
    clicks:int=Field(ge=0,le=1000000000,strict=True)
    orders:int=Field(ge=0,le=1000000000,strict=True)
    @model_validator(mode='after')
    def valid(self):
        if self.clicks>self.impressions or self.orders>self.clicks:raise ValueError('Заказы ≤ клики ≤ показы')
        return self


class Observation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=1,strict=True)
    period_start:date
    period_end:date
    A:Counts
    B:Counts
    source_note:str=Field(min_length=3,max_length=2000)
    comparability_note:str=Field(min_length=3,max_length=2000)
    @model_validator(mode='after')
    def valid(self):
        self.source_note,self.comparability_note=self.source_note.strip(),self.comparability_note.strip()
        if len(self.source_note)<3 or len(self.comparability_note)<3:raise ValueError('Укажите источник и условия сопоставимости')
        return self


@router.put('/{identity}/observations')
def observations(identity:str,body:Observation,user=Depends(require('sales.write')),db=Depends(db_session)):
    row,current=locked_experiment(db,user['tenant_id'],identity)
    if row.status!='running':raise HTTPException(422,'Наблюдения доступны только для начатого сравнения')
    if not current:raise HTTPException(409,'Версия варианта изменилась')
    if body.period_start!=row.period_start or body.period_end!=row.period_end:raise HTTPException(422,'Оба варианта измеряются за одинаковый запланированный период')
    if body.period_end>date.today():raise HTTPException(422,'Период наблюдений ещё не завершён')
    claim(db,row,body.version)
    row.observations=body.model_dump(mode='json',exclude={'version'})
    log(db,user,'content.experiment_observed',{'id':row.id,**row.observations,'manual':True})
    db.commit();return presentation(db,row)
