from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..onboarding_models import OnboardingConfirmation
from ..models import now
from ..security import db_session, require, permissions
from ..services.audit import log
from ..services.onboarding import MANUAL, report

router=APIRouter(prefix='/onboarding',tags=['onboarding'])


@router.get('')
def readiness(response:Response,user=Depends(require('team.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return report(db,user['tenant_id'],bool(user.get('demo')),details='team.write' in permissions(user))


class ConfirmationInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=0,strict=True)
    status:Literal['pending','confirmed','rejected']
    source_note:str=Field(min_length=3,max_length=2000)
    evidence_note:str=Field(min_length=3,max_length=4000)
    observed_on:date
    expires_on:date|None=None
    @model_validator(mode='after')
    def valid(self):
        self.source_note,self.evidence_note=self.source_note.strip(),self.evidence_note.strip()
        if len(self.source_note)<3 or len(self.evidence_note)<3:raise ValueError('Укажите источник и результат ручной проверки')
        if self.observed_on>now().date():raise ValueError('Проверка не может быть датирована будущим (дата UTC)')
        if self.expires_on and self.expires_on<self.observed_on:raise ValueError('Срок подтверждения должен быть не раньше даты проверки')
        return self


@router.put('/confirmations/{key}')
def save(key:str,body:ConfirmationInput,user=Depends(require('team.write')),db=Depends(db_session)):
    if key not in MANUAL:raise HTTPException(404,'Пункт подтверждения не найден')
    row=db.scalar(select(OnboardingConfirmation).where(OnboardingConfirmation.tenant_id==user['tenant_id'],OnboardingConfirmation.key==key))
    values=body.model_dump(exclude={'version'})
    if row is None:
        if body.version!=0:raise HTTPException(409,'Подтверждение изменилось; обновите список')
        row=OnboardingConfirmation(tenant_id=user['tenant_id'],key=key,version=1,actor=user['id'],**values);db.add(row)
    else:
        changed=db.execute(update(OnboardingConfirmation).where(OnboardingConfirmation.id==row.id,
            OnboardingConfirmation.tenant_id==user['tenant_id'],OnboardingConfirmation.version==body.version)
            .values(**values,actor=user['id'],version=body.version+1),execution_options={'synchronize_session':False})
        if not changed.rowcount:raise HTTPException(409,'Подтверждение изменилось; обновите список')
    log(db,user,'onboarding.confirmation_recorded',{'key':key,'new_version':body.version+1,**body.model_dump(mode='json'),'automatically_verified':False})
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Подтверждение уже создано; обновите список')
    db.refresh(row)
    return {'key':key,'version':row.version,'status':row.status,'automatically_verified':False}
