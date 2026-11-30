"""Future manual annotation routes, unmounted and no shared metadata registration."""
from ..security import effective_roles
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

def save(sku_id:str,key:str,body:service.Input,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    try:
        result=service.save(db,user,sku_id,key,body);db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Поле или ключ запроса изменились; повторите чтение') from None
    except Exception:
        db.rollback();raise
    response.headers['Cache-Control']='no-store'
    return {**result,'may_write':may_write(user,key)}
