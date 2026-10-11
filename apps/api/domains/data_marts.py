"""Tenant-local immutable analytical snapshots, not an external BI warehouse."""
import hashlib
import json
from types import SimpleNamespace
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..analytics_models import AnalyticsSnapshot, DataSourceFreshness
from ..models import SKU, now
from ..cost_models import LotCost
from ..workspace_models import FinanceLine, ImportBatch, SalesDay, PurchaseOrder, Receipt, Supplier
from ..security import actor, db_session, permissions
from ..services.audit import log
from ..services.data_marts import build_pnl, build_sales, build_procurement
from .finance import ARTICLES

router=APIRouter(prefix='/data-marts',tags=['data-marts'])
KINDS={'pnl':('finance','P&L по SKU'),'sales':('sales','Продажи по дням'),'procurement':('procurement','Заказы и приёмка')}
SOURCES={'finance_reports':(ImportBatch,'finance','Финансовые отчёты'), 'finance_lines':(FinanceLine,'finance','Нормализованные финансовые строки'),
    'sales_history':(SalesDay,'sales','История продаж'), 'purchase_orders':(PurchaseOrder,'procurement','Заказы поставщикам'),
    'receipts':(Receipt,'procurement','Приёмка партий'), 'lot_costs':(LotCost,'finance','Ручная себестоимость партий'),
    'catalog':(SKU,'catalog','Справочник SKU'),'suppliers':(Supplier,'suppliers','Поставщики')}
FIELDS={'finance_reports':('id','stream','source_key','revision','row_count','payload_hash','updated_at'),
    'finance_lines':('id','batch_id','source_id','sku_id','day','channel','account','article','amount','quantity','updated_at'),
    'sales_history':('id','sku_id','day','channel','account','units','stock','revenue','ad_spend','clicks','updated_at'),
    'purchase_orders':('id','sku_id','supplier_id','quantity','expected_on','status','version','updated_at'),
    'receipts':('id','order_id','received','defective','remaining','quarantined','version','updated_at'),
    'catalog':('id','code','name','version','updated_at'),'suppliers':('id','name','version','updated_at')}
DEPENDENCIES={'pnl':('finance_reports','finance_lines','catalog'),'sales':('sales_history','catalog'),
    'procurement':('purchase_orders','receipts','catalog','suppliers')}
CALCULATION_VERSION=1


def utc(value):
    if value.tzinfo is None:value=value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def serial(value):
    if isinstance(value,datetime):return utc(value).isoformat()
    if isinstance(value,(date,Decimal)):return str(value)
    return value


def check_kind(kind,user,write=False):
    if kind not in KINDS:raise HTTPException(404,'Витрина не найдена')
    if KINDS[kind][0]+('.write' if write else '.read') not in permissions(user):raise HTTPException(403)


def query_source(db,tenant,key):
    model=SOURCES[key][0]
    query=select(model).where(model.tenant_id==tenant)
    if key=='finance_reports':query=query.where(ImportBatch.stream.like('finance:%'))
    return db.scalars(query.order_by(model.id)).all()


def source_state(db,tenant,key,rows):
    saved=db.scalar(select(DataSourceFreshness).where(DataSourceFreshness.tenant_id==tenant,DataSourceFreshness.source_key==key))
    updated=max((utc(row.updated_at) for row in rows),default=None)
    days=[getattr(row,'day',None) for row in rows]
    if key=='lot_costs':days=[row.effective_on for row in rows]
    latest_day=max((day for day in days if day is not None),default=None)
    declared=utc(saved.declared_as_of) if saved and saved.declared_as_of else None
    interval=saved.expected_interval_hours if saved else None
    # A user-declared as-of is explicit evidence, never a replacement for row presence.
    anchor=declared
    if not rows:state='missing'
    elif interval is None or anchor is None:state='unknown'
    else:state='fresh' if (now()-anchor).total_seconds()<=interval*3600 else 'stale'
    return {'key':key,'title':SOURCES[key][2],'row_count':len(rows),'max_updated_at':serial(updated),
        'latest_business_day':serial(latest_day),'declared_as_of':serial(declared),'expected_interval_hours':interval,
        'freshness_status':state,'version':saved.version if saved else 0,'source_note':saved.source_note if saved else None,
        'as_of_policy':'manual_declaration_separate_from_database_write_time'}


class Period(BaseModel):
    kind:str
    start:date
    end:date

    @model_validator(mode='after')
    def valid(self):
        if self.start>self.end or (self.end-self.start).days>366:raise ValueError('Период: начало не позже конца, максимум 367 календарных дней')
        return self


class FreshnessInput(BaseModel):
    version:int=Field(ge=0)
    expected_interval_hours:int|None=Field(default=None,ge=1,le=8760)
    declared_as_of:datetime|None=None
    source_note:str=Field(min_length=3,max_length=2000)

    @model_validator(mode='after')
    def valid(self):
        self.source_note=self.source_note.strip()
        if len(self.source_note)<3:raise ValueError('Укажите основание отметки свежести')
        if self.declared_as_of:
            if self.declared_as_of.tzinfo is None or self.declared_as_of.utcoffset() is None:raise ValueError('Дата должна содержать часовой пояс')
            self.declared_as_of=utc(self.declared_as_of)
            if self.declared_as_of>now():raise ValueError('Отметка свежести не может быть в будущем')
        return self


def collect(db,tenant,period):
    raw={key:query_source(db,tenant,key) for key in DEPENDENCIES[period.kind]}
    if period.kind=='pnl':
        raw['finance_lines']=[r for r in raw['finance_lines'] if period.start<=r.day<=period.end]
        ids={r.batch_id for r in raw['finance_lines']}
        raw['finance_reports']=[r for r in raw['finance_reports'] if r.id in ids]
    elif period.kind=='sales':raw['sales_history']=[r for r in raw['sales_history'] if period.start<=r.day<=period.end]
    else:
        raw['purchase_orders']=[r for r in raw['purchase_orders'] if period.start<=r.expected_on<=period.end]
        ids={r.id for r in raw['purchase_orders']}
        raw['receipts']=[r for r in raw['receipts'] if r.order_id in ids]
    sources=[source_state(db,tenant,key,rows) for key,rows in raw.items()]
    inputs={key:[{field:serial(getattr(row,field)) for field in FIELDS[key]} for row in rows] for key,rows in raw.items()}
    # Clock-based freshness_status is derived at read time and never part of deterministic identity.
    digest=input_digest(inputs,sources)
    return raw,inputs,sources,digest


def input_digest(inputs,sources):
    frozen_sources=[{k:v for k,v in source.items() if k!='freshness_status'} for source in sources]
    return hashlib.sha256(json.dumps({'inputs':inputs,'sources':frozen_sources},sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def validate_frozen(row):
    raw={}
    for key,rows in row.inputs.items():
        raw[key]=[]
        for source in rows:
            values=dict(source)
            for field in ('amount','revenue','ad_spend'):
                if field in values:values[field]=Decimal(values[field])
            for field in ('day','expected_on'):
                if field in values:values[field]=date.fromisoformat(values[field])
            raw[key].append(SimpleNamespace(**values))
    return {'input_hash_valid':input_digest(row.inputs,row.sources)==row.input_hash,
        'calculation_valid':calculate_result(raw,row.kind)==row.result,'calculation_version':row.calculation_version}


def calculate_result(raw,kind):
    skus={row.id:row for row in raw['catalog']}
    if kind=='pnl':
        result=build_pnl(raw['finance_lines'],skus,ARTICLES)
        batch_ids={r.id for r in raw['finance_reports']}
        for line in raw['finance_lines']:
            if line.batch_id not in batch_ids:
                result['unmatched'].append({'id':line.id,'article':line.article,'amount':str(line.amount),'reason':'Исходный отчёт отсутствует в организации'})
        if result['unmatched']:result['complete']=False
    elif kind=='sales':result=build_sales(raw['sales_history'],skus)
    else:result=build_procurement(raw['purchase_orders'],raw['receipts'],skus,{row.id:row for row in raw['suppliers']})
    # Missing observations are unavailable, not measured zeros.
    if not result['rows']:
        result['totals']={key:None for key in result['totals']};result['availability']='no_data'
    else:result['availability']='observed_rows_only'
    return json.loads(json.dumps(result,default=serial,ensure_ascii=False))


def present(db,row,detail=False):
    _,_,current_sources,digest=collect(db,row.tenant_id,Period(kind=row.kind,start=row.start,end=row.end))
    result={**{k:getattr(row,k) for k in ('id','kind','start','end','calculation_version','input_hash','creator','created_at')},
        'result':row.result,'sources':row.sources,'current_sources':current_sources,'inputs_current':digest==row.input_hash,
        'storage_policy':'local_database_snapshot','financial_posting':False}
    if detail:result['inputs']=row.inputs
    return result


@router.get('/types')
def kinds(user=Depends(actor)):
    return [{'kind':kind,'title':title,'can_generate':domain+'.write' in permissions(user)} for kind,(domain,title) in KINDS.items() if domain+'.read' in permissions(user)]


@router.get('/sources')
def sources(response:Response,user=Depends(actor),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return [{**source_state(db,user['tenant_id'],key,query_source(db,user['tenant_id'],key)),
        'can_configure':domain+'.write' in permissions(user)} for key,(_,domain,_) in SOURCES.items() if domain+'.read' in permissions(user)]


@router.put('/sources/{key}')
def save_source(key:str,body:FreshnessInput,user=Depends(actor),db=Depends(db_session)):
    if key not in SOURCES:raise HTTPException(404)
    if SOURCES[key][1]+'.write' not in permissions(user):raise HTTPException(403)
    row=db.scalar(select(DataSourceFreshness).where(DataSourceFreshness.tenant_id==user['tenant_id'],DataSourceFreshness.source_key==key))
    values=body.model_dump(exclude={'version'})
    if row is None:
        if body.version!=0:raise HTTPException(409,'Отметка источника изменилась')
        row=DataSourceFreshness(tenant_id=user['tenant_id'],source_key=key,version=1,**values);db.add(row)
    else:
        changed=db.execute(update(DataSourceFreshness).where(DataSourceFreshness.id==row.id,DataSourceFreshness.tenant_id==user['tenant_id'],DataSourceFreshness.version==body.version).values(**values,version=body.version+1),execution_options={'synchronize_session':False})
        if not changed.rowcount:raise HTTPException(409,'Отметка источника изменилась')
    log(db,user,'analytics.source_freshness_updated',{'key':key,**body.model_dump(mode='json'),'version':body.version+1})
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Отметка источника уже создана')
    return source_state(db,user['tenant_id'],key,query_source(db,user['tenant_id'],key))


@router.get('')
def list_snapshots(response:Response,kind:str|None=None,user=Depends(actor),db=Depends(db_session)):
    if kind:check_kind(kind,user)
    allowed=[key for key,(domain,_) in KINDS.items() if domain+'.read' in permissions(user)]
    query=select(AnalyticsSnapshot).where(AnalyticsSnapshot.tenant_id==user['tenant_id'],AnalyticsSnapshot.kind.in_(allowed))
    if kind:query=query.where(AnalyticsSnapshot.kind==kind)
    rows=db.scalars(query.order_by(AnalyticsSnapshot.created_at.desc()).limit(50)).all()
    response.headers['Cache-Control']='no-store'
    return [present(db,row) for row in rows if row.kind in KINDS and KINDS[row.kind][0]+'.read' in permissions(user)]


@router.get('/{identity}')
def snapshot(identity:str,response:Response,user=Depends(actor),db=Depends(db_session)):
    row=db.scalar(select(AnalyticsSnapshot).where(AnalyticsSnapshot.tenant_id==user['tenant_id'],AnalyticsSnapshot.id==identity))
    if not row:raise HTTPException(404)
    check_kind(row.kind,user);response.headers['Cache-Control']='no-store'
    return present(db,row,detail=True)


@router.get('/{identity}/validation')
def validation(identity:str,user=Depends(actor),db=Depends(db_session)):
    row=db.scalar(select(AnalyticsSnapshot).where(AnalyticsSnapshot.tenant_id==user['tenant_id'],AnalyticsSnapshot.id==identity))
    if not row:raise HTTPException(404)
    check_kind(row.kind,user)
    if row.calculation_version!=CALCULATION_VERSION:raise HTTPException(409,'Версия формул не поддерживается текущим валидатором')
    try:return validate_frozen(row)
    except (KeyError,ValueError,TypeError,InvalidOperation):raise HTTPException(409,'Сохранённые входные данные повреждены')


@router.post('',status_code=201)
def generate(body:Period,response:Response,user=Depends(actor),db=Depends(db_session)):
    check_kind(body.kind,user,write=True)
    raw,inputs,sources,digest=collect(db,user['tenant_id'],body)
    predicate=(AnalyticsSnapshot.tenant_id==user['tenant_id'],AnalyticsSnapshot.kind==body.kind,AnalyticsSnapshot.start==body.start,
        AnalyticsSnapshot.end==body.end,AnalyticsSnapshot.calculation_version==CALCULATION_VERSION,AnalyticsSnapshot.input_hash==digest)
    previous=db.scalar(select(AnalyticsSnapshot).where(*predicate))
    if previous:
        response.status_code=200;return {**present(db,previous),'unchanged':True}
    row=AnalyticsSnapshot(tenant_id=user['tenant_id'],kind=body.kind,start=body.start,end=body.end,calculation_version=CALCULATION_VERSION,
        input_hash=digest,inputs=inputs,sources=sources,result=calculate_result(raw,body.kind),creator=user['id'])
    if collect(db,user['tenant_id'],body)[3]!=digest:
        raise HTTPException(409,'Источники изменились во время расчёта; повторите создание витрины')
    db.add(row)
    try:
        db.flush();log(db,user,'analytics.snapshot_generated',{'id':row.id,'kind':row.kind,'input_hash':digest,'start':str(body.start),'end':str(body.end)});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Эта версия витрины уже создаётся; обновите список')
    response.headers['Cache-Control']='no-store'
    return {**present(db,row),'unchanged':False}
