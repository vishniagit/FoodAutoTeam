"""Future core-field bindings, unmounted. Actual catalog fields never rewritten."""
from fastapi import APIRouter,Depends,HTTPException,Query,Response
from sqlalchemy import select
from sqlalchemy.orm import load_only
from sqlalchemy.exc import IntegrityError
from ..security import require,db_session
from ..core_field_provenance_models import CoreFieldProvenance as Binding,CoreFieldHistory as History
from ..services import core_field_provenance as service
from .paged_lists import page

router=APIRouter(prefix='/core-field-provenance',tags=['core-field-provenance'])

@router.get('/keys')
def keys(response:Response,user=Depends(require('catalog.read'))):
    response.headers['Cache-Control']='no-store'
    return {'items':[{'field_key':key,'label':config[0],'value_type':'channels' if key=='channels' else 'text'} for key,config in service.KEYS.items()],
        'sources':[{'code':key,'label':label} for key,label in service.SOURCES.items()],
        'owner_roles':[{'code':key,'label':label} for key,label in service.OWNERS.items()],
        'may_assign_owner':service.may_assign(user),'limitations':['Значение всегда читается из текущего SKU: запись происхождения не меняет SKU.',
            'Владельцы и источники заявлены вручную; корпоративный RACI и внешний приоритет источников не подтверждены.']}

@router.get('/history/{identity}')
def detail(identity:str,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    entry=service.history(db,select(History).where(History.tenant_id==user['tenant_id'],History.id==identity))
    if entry is None:raise HTTPException(404,'История происхождения не найдена')
    response.headers['Cache-Control']='no-store';return service.exact_entry(db,user,entry)

@router.get('/{sku_id}/fields')
def fields(sku_id:str,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return {'sku_id':sku_id,'items':[service.current(db,user,sku_id,key) for key in service.KEYS],
        'limits':{'fields':6,'history_page':25,'history_max':100,'snapshot_bytes':16384}}

@router.get('/{sku_id}/fields/{field_key}/history')
def history(sku_id:str,field_key:str,response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
            user=Depends(require('catalog.read')),db=Depends(db_session)):
    source=service.actual(db,user,sku_id,field_key)
    version=db.scalar(select(Binding.version).where(Binding.tenant_id==user['tenant_id'],Binding.sku_id==sku_id,Binding.field_key==field_key))
    query=select(History).where(History.tenant_id==user['tenant_id'],History.sku_id==sku_id,History.field_key==field_key).options(load_only(
        History.id,History.sku_id,History.field_key,History.version,History.sku_version,History.field_value_hash,History.owner_role,History.source_system,History.effective_on,History.created_at))
    def present(rows):
        return [{**{key:getattr(row,key) for key in ('id','sku_id','field_key','version','sku_version','field_value_hash','owner_role','source_system')},
            'effective_on':row.effective_on.isoformat() if row.effective_on else None,'created_at':service.utc(row.created_at).isoformat(),
            **service.statuses({'sku_version':row.sku_version,'field_value_hash':row.field_value_hash,'version':row.version},source,version),
            'immutable':True,'integrity_checked':False} for row in rows]
    return page(db,user,'core-field-history',query,History,{'sku_id':sku_id,'field_key':field_key},limit,cursor,present,response)

@router.get('/{sku_id}/fields/{field_key}')
def field(sku_id:str,field_key:str,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.current(db,user,sku_id,field_key)

@router.put('/{sku_id}/fields/{field_key}')
def save(sku_id:str,field_key:str,body:service.Input,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    try:result=service.save(db,user,sku_id,field_key,body);db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Версия поля или ключ запроса изменились') from None
    except Exception:db.rollback();raise
    response.headers['Cache-Control']='no-store';return result
