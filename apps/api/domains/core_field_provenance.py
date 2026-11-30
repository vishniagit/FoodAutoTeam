"""Future core-field bindings, unmounted. Actual catalog fields never rewritten."""
from fastapi import APIRouter,Depends,HTTPException,Response
from sqlalchemy.exc import IntegrityError
from ..security import require,db_session
from ..services import core_field_provenance as service

router=APIRouter(prefix='/core-field-provenance',tags=['core-field-provenance'])

def save(sku_id:str,field_key:str,body:service.Input,response:Response,user=Depends(require('catalog.read')),db=Depends(db_session)):
    try:result=service.save(db,user,sku_id,field_key,body);db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Версия поля или ключ запроса изменились') from None
    except Exception:db.rollback();raise
    response.headers['Cache-Control']='no-store';return result
