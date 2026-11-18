"""Future manual annotation routes, unmounted and no shared metadata registration."""
from ..security import effective_roles
from pydantic import BaseModel, Field
from fastapi import APIRouter,Depends,HTTPException,Query,Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import load_only
from ..security import db_session,require
from ..sku_attribute_models import SKUAttribute as Attribute,SKUAttributeHistory as History
from ..services import sku_attributes as service
from .paged_lists import page

router=APIRouter(prefix='/sku-attributes',tags=['sku-attributes'])

def may_write(user,key):
    return bool(effective_roles(user) & {service.definition(key)['owner_role'],'head','admin'})

def current(record,sku,user,key):
    return {**(service.present(record,sku) if record else service.missing(key)),
        'id':record.id if record else None,'sku_id':sku.id,'may_write':may_write(user,key)}

def exact_history(db,user,entry,sku):
    result=service.history_present(entry,sku);version=db.scalar(select(Attribute.version).where(Attribute.tenant_id==user['tenant_id'],Attribute.sku_id==sku.id,Attribute.key==entry.key))
    result['source_current']=result['source_current'] and version==entry.version
    return result

@router.get('/keys')
def keys(response:Response,user=Depends(require('catalog.read'))):
    response.headers['Cache-Control']='no-store'
    return {'items':[{'key':key,**config,'may_write':may_write(user,key)} for key,config in service.KEYS.items()],
        'sources':[{'code':code,'label':label} for code,label in service.SOURCES.items()],'limitations':service.LIMITATIONS}

@router.get('/history/{identity}')
def history_detail(identity:str,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    entry=service.history_row(db,select(History).where(History.tenant_id==user['tenant_id'],History.id==identity))
    if entry is None:raise HTTPException(404,'Запись истории не найдена')
    service.definition(entry.key);sku=service.owned_sku(db,user,entry.sku_id);response.headers['Cache-Control']='no-store'
    return exact_history(db,user,entry,sku)

@router.get('/{sku_id}/attributes')
def attributes(sku_id:str,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    sku=service.owned_sku(db,user,sku_id)
    rows={key:service.row(db,user,sku_id,key) for key in service.KEYS}
    response.headers['Cache-Control']='no-store'
    return {'sku':{key:getattr(sku,key) for key in ('id','code','name','version','status')},
        'items':[current(rows.get(key),sku,user,key) for key in service.KEYS],
        'limits':{'keys':len(service.KEYS),'history_page':25,'history_max':100},'limitations':service.LIMITATIONS}

@router.get('/{sku_id}/attributes/{key}/history')
def history(sku_id:str,key:str,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
            user=Depends(require('catalog.read')),db=Depends(db_session)):
    service.definition(key);sku=service.owned_sku(db,user,sku_id);version=db.scalar(select(Attribute.version).where(Attribute.tenant_id==user['tenant_id'],Attribute.sku_id==sku_id,Attribute.key==key))
    query=select(History).where(History.tenant_id==user['tenant_id'],History.sku_id==sku_id,History.key==key).options(load_only(History.id,History.sku_id,History.key,History.version,History.sku_version,History.owner_role,History.source_kind,History.effective_on,History.created_at))
    def present(rows):
        return [{**{field:getattr(entry,field) for field in ('id','sku_id','key','version','sku_version','owner_role','source_kind')},
            'effective_on':entry.effective_on.isoformat(),'created_at':service.utc(entry.created_at).isoformat(),
            'source_current':entry.sku_version==sku.version and version==entry.version,
            'immutable':True,'integrity_checked':False} for entry in rows]
    return page(db,user,'sku-attribute-history',query,History,{'sku_id':sku_id,'key':key},limit,cursor,present,response)

@router.get('/{sku_id}/attributes/{key}')
def attribute(sku_id:str,key:str,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    service.definition(key);sku=service.owned_sku(db,user,sku_id);response.headers['Cache-Control']='no-store'
    return current(service.row(db,user,sku_id,key),sku,user,key)

class BatchEntry(service.Input):
    key: str


class BatchInput(BaseModel):
    items: list[BatchEntry] = Field(min_length=1, max_length=11)


@router.put('/{sku_id}/attributes')
def save_batch(sku_id: str, body: BatchInput, response: Response, user=Depends(require('catalog.read')), db=Depends(db_session)):
    if len({item.key for item in body.items}) != len(body.items):
        raise HTTPException(422, 'Поле повторяется в запросе')
    try:
        result = [service.save(db, user, sku_id, item.key, service.Input(**item.model_dump(exclude={'key'}))) for item in body.items]
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Данные изменились; обновите особенности товара') from None
    except Exception:
        db.rollback()
        raise
    response.headers['Cache-Control'] = 'no-store'
    return {'items': result}


@router.put('/{sku_id}/attributes/{key}')
def save(sku_id:str,key:str,body:service.Input,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    try:
        result=service.save(db,user,sku_id,key,body);db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Поле или ключ запроса изменились; повторите чтение') from None
    except Exception:
        db.rollback();raise
    response.headers['Cache-Control']='no-store'
    return {**result,'may_write':may_write(user,key)}
