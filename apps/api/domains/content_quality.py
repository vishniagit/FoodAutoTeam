from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..content_quality_models import ContentRequirement, ContentModeration
from ..workspace_models import ContentCard
from ..security import db_session, require
from ..services.audit import log
from ..services.content_quality import FACT_SOURCES, check_card
from ..services.operations import owned, claim, exception_task, resolve_task

router = APIRouter(prefix='/content-quality', tags=['content-quality'])


class RequirementInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=0, strict=True)
    channel: Literal['WB', 'Ozon']
    category: str = Field(min_length=1, max_length=200)
    enabled: bool = Field(default=False, strict=True)
    require_active_sku: bool = Field(default=True, strict=True)
    required_attributes: list[str] = Field(default_factory=list, max_length=50)
    allowed_values: dict[str, list[str]] = Field(default_factory=dict, max_length=50)
    fact_sources: dict[str, str] = Field(default_factory=dict, max_length=50)
    source_note: str = Field(min_length=3, max_length=2000)

    @model_validator(mode='after')
    def valid(self):
        self.category, self.source_note = self.category.strip(), self.source_note.strip()
        keys = self.required_attributes + list(self.allowed_values) + list(self.fact_sources)
        if not self.category or len(self.source_note)<3 or any(not key.strip() or key!=key.strip() or len(key)>100 for key in keys):
            raise ValueError('Заполните категорию, источник и названия атрибутов без краевых пробелов')
        if len(set(self.required_attributes)) != len(self.required_attributes): raise ValueError('Атрибуты повторяются')
        if any(source not in FACT_SOURCES for source in self.fact_sources.values()): raise ValueError('Неизвестный источник факта')
        if any(not values or len(values)>100 or len(set(values))!=len(values) or any(not value.strip() or len(value)>500 for value in values) for values in self.allowed_values.values()):
            raise ValueError('Справочник: 1–100 уникальных непустых значений на атрибут')
        if self.enabled and set(self.required_attributes)-set(self.allowed_values)-set(self.fact_sources):
            raise ValueError('Для обязательного атрибута укажите источник или допустимые значения')
        return self


def policy_dict(row):
    return {key: getattr(row, key) for key in RequirementInput.model_fields}


@router.get('/requirements')
def requirements(response: Response, user=Depends(require('content.read')), db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return {'rows': [policy_dict(row) for row in db.scalars(select(ContentRequirement).where(
        ContentRequirement.tenant_id==user['tenant_id']))], 'fact_sources': sorted(FACT_SOURCES),
        'basis': 'manual_team_rules', 'marketplace_api_validated': False}


@router.put('/requirements')
def save_requirement(body: RequirementInput, user=Depends(require('team.write')), db=Depends(db_session)):
    row=db.scalar(select(ContentRequirement).where(ContentRequirement.tenant_id==user['tenant_id'],
        ContentRequirement.channel==body.channel,ContentRequirement.category==body.category))
    values=body.model_dump(exclude={'version'})
    if row is None:
        if body.version!=0: raise HTTPException(409,'Правила изменились; обновите страницу')
        row=ContentRequirement(tenant_id=user['tenant_id'],version=1,**values);db.add(row)
    else:
        result=db.execute(update(ContentRequirement).where(ContentRequirement.tenant_id==user['tenant_id'],
            ContentRequirement.id==row.id,ContentRequirement.version==body.version).values(**values,version=body.version+1),
            execution_options={'synchronize_session':False})
        if not result.rowcount: raise HTTPException(409,'Правила изменились; обновите страницу')
    log(db,user,'content.requirement_updated',body.model_dump(mode='json'))
    try: db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Правила уже созданы; обновите страницу')
    db.refresh(row)
    return policy_dict(row)


@router.get('/cards/{card_id}')
def readiness(card_id:str,response:Response,user=Depends(require('content.read')),db=Depends(db_session)):
    card=owned(db,ContentCard,card_id,user['tenant_id'])
    response.headers['Cache-Control']='no-store'
    row=db.scalar(select(ContentModeration).where(ContentModeration.tenant_id==user['tenant_id'],ContentModeration.card_id==card.id))
    moderation=None if row is None else {key:getattr(row,key) for key in ('version','card_version','status','reference','reason','source_note','actor','updated_at')}
    if moderation: moderation['current']=row.card_version==card.version
    return {**check_card(db,user['tenant_id'],card),'moderation':moderation}


class ModerationInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=0,strict=True)
    card_version:int=Field(ge=1,strict=True)
    status:Literal['in_review','accepted','rejected']
    reference:str=Field(min_length=1,max_length=300)
    source_note:str=Field(min_length=3,max_length=2000)
    reason:str=Field(default='',max_length=2000)
    @model_validator(mode='after')
    def valid(self):
        self.reference,self.source_note,self.reason=self.reference.strip(),self.source_note.strip(),self.reason.strip()
        if not self.reference or len(self.source_note)<3: raise ValueError('Заполните ссылку/номер и источник ручного наблюдения')
        if self.status=='rejected' and not self.reason: raise ValueError('Укажите причину отказа')
        return self


@router.put('/cards/{card_id}/moderation')
def moderation_save(card_id:str,body:ModerationInput,user=Depends(require('content.write')),db=Depends(db_session)):
    card=owned(db,ContentCard,card_id,user['tenant_id'])
    if card.version!=body.card_version: raise HTTPException(409,'Карточка изменилась; обновите страницу')
    if card.status!='approved': raise HTTPException(422,'Сначала утвердите карточку внутри команды')
    row=db.scalar(select(ContentModeration).where(ContentModeration.tenant_id==user['tenant_id'],
        ContentModeration.card_id==card.id).with_for_update())
    values=body.model_dump(exclude={'version'})
    if row is None:
        if body.version!=0: raise HTTPException(409,'Наблюдение изменилось; обновите страницу')
        row=ContentModeration(tenant_id=user['tenant_id'],card_id=card.id,actor=user['id'],**values);db.add(row)
    else:
        claim(db,row,body.version)
        for key,value in values.items():setattr(row,key,value)
        row.actor=user['id']
    if body.status=='rejected': exception_task(db,user['tenant_id'],'moderation_rejected',card.id,'Исправить отклонённую карточку: '+card.title,'marketplace_manager')
    else: resolve_task(db,user['tenant_id'],'moderation_rejected',card.id)
    log(db,user,'content.moderation_recorded',{'card_id':card.id,**body.model_dump(),'manual':True,'published':False})
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Наблюдение уже создано; обновите страницу')
    db.refresh(row)
    return {'version':row.version,'status':row.status,'manual':True,'published':False,'external_writes':0}
