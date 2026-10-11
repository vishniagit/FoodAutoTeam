"""Unmounted personal task-queue preparation. No administrator other-user routes."""
from typing import Annotated
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Response
from sqlalchemy import select,case
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import load_only
from ..security import actor,db_session,permissions
from ..personal_delivery_models import PersonalDelivery as Delivery,PersonalDeliveryEvent as Event
from ..services import personal_delivery as service
from .paged_lists import page

router=APIRouter(prefix='/personal-delivery',tags=['personal-delivery'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]
def delivery_projection():return load_only(*(getattr(Delivery,column.key) for column in Delivery.__table__.columns if column.key!='source_hash'),raiseload=True)

@router.get('/policy')
def policy(response:Response,user=Depends(actor),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store';return service.current_policy(db,user)

@router.put('/policy')
def configure(body:service.Configure,response:Response,user=Depends(actor),db=Depends(db_session)):
    try:result=service.configure(db,user,body);db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Подписка или UUID уже записаны') from None
    except Exception:db.rollback();raise
    response.headers['Cache-Control']='no-store';return result

@router.get('/queue')
def queue(response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(actor),db=Depends(db_session)):
    person,narrowed=service.self_actor(db,user)
    query=select(Delivery).where(Delivery.tenant_id==user['tenant_id'],Delivery.employee_id==person['id']).options(delivery_projection())
    return page(db,narrowed,'personal-delivery-queue',query,Delivery,{'employee_id':person['id'],'employee_version':person['version']},limit,cursor,lambda rows:[service.visible_delivery(db,user,row) for row in rows],response)

@router.get('/queue/{identity}')
def exact(identity:Identity,response:Response,user=Depends(actor),db=Depends(db_session)):
    person,_=service.self_actor(db,user)
    row=db.scalar(select(Delivery).where(Delivery.tenant_id==user['tenant_id'],Delivery.employee_id==person['id'],Delivery.id==identity).options(delivery_projection()))
    if row is None:raise HTTPException(404,'Личное сообщение не найдено')
    response.headers['Cache-Control']='no-store';return service.visible_delivery(db,user,row)

@router.post('/queue/{identity}/read')
def acknowledge(identity:Identity,body:service.ReadInput,response:Response,user=Depends(actor),db=Depends(db_session)):
    try:result=service.acknowledge(db,user,identity,body);db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Версия или UUID уже записаны') from None
    except Exception:db.rollback();raise
    response.headers['Cache-Control']='no-store';return result

@router.get('/history')
def history(response:Response,limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),user=Depends(actor),db=Depends(db_session)):
    person,narrowed=service.self_actor(db,user)
    fields=('id','policy_id','delivery_id','action','created_at')
    query=select(Event).where(Event.tenant_id==user['tenant_id'],Event.employee_id==person['id']).options(load_only(*(getattr(Event,key) for key in fields),raiseload=True))
    def present(rows):
        projection=Event.snapshot_hash if 'finance.read' in permissions(narrowed) else case((Event.financial==False,Event.snapshot_hash),else_=None)
        hashes=dict(db.execute(select(Event.id,projection).where(Event.tenant_id==user['tenant_id'],Event.employee_id==person['id'],Event.id.in_([row.id for row in rows]))).all()) if rows else {}
        return [{**{key:service.utc(getattr(row,key)).isoformat() if key=='created_at' else getattr(row,key) for key in fields},'snapshot_hash':hashes.get(row.id)} for row in rows]
    return page(db,narrowed,'personal-delivery-history',query,Event,{'employee_id':person['id'],'employee_version':person['version']},limit,cursor,present,response)

@router.get('/history/{identity}')
def history_exact(identity:Identity,response:Response,user=Depends(actor),db=Depends(db_session)):
    person,narrowed=service.self_actor(db,user)
    header=db.execute(select(Event.id,Event.financial).where(Event.tenant_id==user['tenant_id'],Event.employee_id==person['id'],Event.id==identity)).first()
    if header is None:raise HTTPException(404,'Личное основание не найдено')
    if header.financial and 'finance.read' not in permissions(narrowed):
        response.headers['Cache-Control']='no-store';return {'id':header.id,'integrity':'restricted','snapshot':None,'snapshot_hash':None,'external_delivery':False}
    event=service.bounded_event(db,select(Event).where(Event.tenant_id==user['tenant_id'],Event.employee_id==person['id'],Event.id==identity))
    if event is None:raise HTTPException(404,'Личное основание не найдено или превышает предел')
    response.headers['Cache-Control']='no-store';return {**event,'integrity':'verified','external_delivery':False}
