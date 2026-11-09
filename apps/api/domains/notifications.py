from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from ..models import Notification, now
from ..security import db_session, require
from ..services.audit import log
from ..services import notification_inbox as inbox

router=APIRouter(prefix='/notifications',tags=['notifications'])

def visible_query(user):
    query=select(Notification).where(Notification.tenant_id==user['tenant_id'])
    if 'admin' not in user['roles']:query=query.where(Notification.role.in_(user['roles']))
    return query


@router.get('/inbox/summary',response_model=inbox.InboxSummary)
def inbox_summary(response:Response,user=Depends(require('notifications.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return inbox.summary(db,user)


@router.get('/inbox',response_model=inbox.InboxPage)
def inbox_page(response:Response,state:inbox.State='unread',category:inbox.Category='all',
               limit:int=Query(25,ge=1,le=100),cursor:str|None=Query(None,max_length=2048),
               user=Depends(require('notifications.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return inbox.listing(db,user,state,category,limit,cursor)


# Register before /{notification_id}/read: /inbox/read otherwise matches it.
@router.post('/inbox/read',response_model=inbox.ReadResult)
def inbox_read(body:inbox.ReadInput,response:Response,user=Depends(require('notifications.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    value=inbox.mark_read(db,user,body);db.commit();return value

@router.get('')
def notifications(user=Depends(require('notifications.read')),db=Depends(db_session)):
    return [{k:getattr(n,k) for k in ('id','kind','object_ref','role','title','event_count','read_at','resolved_at','created_at')} for n in db.scalars(visible_query(user).order_by(Notification.created_at.desc()).limit(100))]

@router.post('/{notification_id}/read')
def acknowledge(notification_id:str,user=Depends(require('notifications.read')),db=Depends(db_session)):
    n=db.scalar(visible_query(user).where(Notification.id==notification_id))
    if not n:raise HTTPException(404)
    if not n.read_at:
        n.read_at=now();n.read_by=user['id']
        log(db,user,'notification.read',{'id':n.id,'role':n.role})
        db.commit()
    return {'ok':True}
