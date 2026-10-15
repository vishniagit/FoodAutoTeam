from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..cost_models import LotCost, LotCostRevision
from ..models import now
from ..workspace_models import Receipt
from ..security import db_session, require
from ..services.audit import log
from ..services.operations import claim, owned
from ..services.lot_costs import assert_versions, basis_current, calculate, lot_basis
from zoneinfo import ZoneInfo

router = APIRouter(prefix='/lot-costs', tags=['lot-costs'])


class Charge(BaseModel):
    kind: Literal['freight','duty','tax','certification']
    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    source_ref: str = Field(min_length=3, max_length=500)

    @field_validator('source_ref')
    @classmethod
    def source(cls, value):
        value=value.strip()
        if len(value)<3: raise ValueError('Укажите документ или источник суммы')
        return value


class CostInput(BaseModel):
    receipt_id: str
    receipt_version: int = Field(ge=1)
    order_version: int = Field(ge=1)
    currency: Literal['RUB'] = 'RUB'
    effective_on: date
    base_cost_source: str = Field(min_length=3, max_length=500)
    charges: list[Charge] = Field(default_factory=list, max_length=50)
    note: str = Field(default='', max_length=2000)

    @field_validator('base_cost_source')
    @classmethod
    def source(cls, value):
        value=value.strip()
        if len(value)<3: raise ValueError('Укажите источник закупочной цены')
        return value

    @field_validator('effective_on')
    @classmethod
    def known_date(cls, value):
        if value>now().astimezone(ZoneInfo('Europe/Moscow')).date(): raise ValueError('Фактическая себестоимость не может иметь будущую дату')
        return value


class CostUpdate(CostInput):
    version: int = Field(ge=1)


class Finalize(BaseModel):
    version: int = Field(ge=1)
    receipt_version: int = Field(ge=1)
    order_version: int = Field(ge=1)


def presentation(db, row):
    return {**{k:getattr(row,k) for k in ('id','receipt_id','currency','effective_on','base_cost_source','charges','note','basis','calculation','status','version','creator','finalized_by','finalized_at','created_at')},
        'total_cost':str(row.total_cost), 'unit_cost':str(row.unit_cost), 'basis_current':basis_current(db,row.tenant_id,row),
        'posting_policy':'manual_provenance_only'}


def record_revision(db,row,user):
    db.flush()
    snapshot={k:getattr(row,k) for k in ('receipt_id','currency','base_cost_source','charges','note','basis','calculation','status','version')}
    snapshot.update(effective_on=row.effective_on.isoformat(),finalized_by=row.finalized_by,
        finalized_at=row.finalized_at.isoformat() if row.finalized_at else None)
    db.add(LotCostRevision(tenant_id=row.tenant_id,cost_id=row.id,version=row.version,actor=user['id'],snapshot=snapshot))


@router.get('')
def list_costs(response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return [presentation(db,row) for row in db.scalars(select(LotCost).where(LotCost.tenant_id==user['tenant_id']).order_by(LotCost.created_at.desc()))]


@router.get('/options')
def options(response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    saved={row.receipt_id:row.id for row in db.scalars(select(LotCost).where(LotCost.tenant_id==user['tenant_id']))}
    result=[]
    for receipt in db.scalars(select(Receipt).where(Receipt.tenant_id==user['tenant_id'])):
        try:
            _,_,basis=lot_basis(db,user['tenant_id'],receipt.id)
            result.append({**basis,'existing_cost_id':saved.get(receipt.id),'quarantined':receipt.quarantined})
        except HTTPException: continue
    response.headers['Cache-Control']='no-store'
    return result


@router.get('/{identity}/history')
def history(identity:str,response:Response,user=Depends(require('finance.read')),db=Depends(db_session)):
    owned(db,LotCost,identity,user['tenant_id'])
    response.headers['Cache-Control']='no-store'
    return [{k:getattr(row,k) for k in ('version','actor','snapshot','created_at')} for row in db.scalars(select(LotCostRevision)
        .where(LotCostRevision.tenant_id==user['tenant_id'],LotCostRevision.cost_id==identity).order_by(LotCostRevision.version))]


def values(db,user,body):
    _,_,basis=lot_basis(db,user['tenant_id'],body.receipt_id,lock=True)
    assert_versions(basis,body.receipt_version,body.order_version)
    charges=[c.model_dump(mode='json') for c in body.charges]
    calculation=calculate(basis,charges)
    return {'receipt_id':body.receipt_id,'currency':body.currency,'effective_on':body.effective_on,
        'base_cost_source':body.base_cost_source,'charges':charges,'note':body.note.strip(),'basis':basis,
        'calculation':calculation,'total_cost':Decimal(calculation['total_cost']),'unit_cost':Decimal(calculation['unit_cost_rounded'])}


@router.post('',status_code=201)
def create(body:CostInput,user=Depends(require('finance.write')),db=Depends(db_session)):
    if db.scalar(select(LotCost.id).where(LotCost.tenant_id==user['tenant_id'],LotCost.receipt_id==body.receipt_id)):
        raise HTTPException(409,'Себестоимость этой партии уже зарегистрирована')
    data=values(db,user,body)
    row=LotCost(tenant_id=user['tenant_id'],creator=user['id'],**data);db.add(row)
    try:
        db.flush();record_revision(db,row,user);log(db,user,'lot_cost.created',{'id':row.id,'receipt_id':row.receipt_id,'total_cost':str(row.total_cost),'basis':row.basis,'version':row.version});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Себестоимость этой партии уже зарегистрирована')
    return presentation(db,row)


@router.put('/{identity}')
def edit(identity:str,body:CostUpdate,user=Depends(require('finance.write')),db=Depends(db_session)):
    # Cost is always locked before basis in edit/finalize; create doesn't lock existing costs.
    row=owned(db,LotCost,identity,user['tenant_id'])
    if row.status!='draft': raise HTTPException(422,'Зафиксированная себестоимость неизменяема')
    if body.receipt_id!=row.receipt_id: raise HTTPException(422,'Нельзя перенести расчёт на другую партию')
    data=values(db,user,body)
    claim(db,row,body.version)
    for key,value in data.items():setattr(row,key,value)
    record_revision(db,row,user)
    log(db,user,'lot_cost.updated',{'id':row.id,'version':row.version,'total_cost':str(row.total_cost),'basis':row.basis})
    db.commit();return presentation(db,row)


@router.post('/{identity}/finalize')
def finalize(identity:str,body:Finalize,user=Depends(require('finance.write')),db=Depends(db_session)):
    row=owned(db,LotCost,identity,user['tenant_id'])
    if row.status!='draft': raise HTTPException(422,'Себестоимость уже зафиксирована')
    _,_,basis=lot_basis(db,user['tenant_id'],row.receipt_id,lock=True)
    assert_versions(basis,body.receipt_version,body.order_version)
    if not basis_current(db,user['tenant_id'],row): raise HTTPException(409,'База расчёта изменилась; пересохраните черновик')
    if calculate(row.basis,row.charges)!=row.calculation: raise HTTPException(409,'Расчёт не совпадает с сохранённой базой')
    claim(db,row,body.version)
    row.status='finalized';row.finalized_by=user['id'];row.finalized_at=now()
    record_revision(db,row,user)
    log(db,user,'lot_cost.finalized',{'id':row.id,'version':row.version,'total_cost':str(row.total_cost),'basis':row.basis})
    db.commit();return presentation(db,row)
