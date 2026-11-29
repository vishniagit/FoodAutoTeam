from ..security import effective_roles, permissions
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select, and_, or_, exists
from ..models import Approval, Notification, now
from ..security import db_session, require
from ..services.audit import log
from ..services import notification_inbox as inbox

router=APIRouter(prefix='/notifications',tags=['notifications'])

def visible_query(user):
    query=select(Notification).where(Notification.tenant_id==user['tenant_id'])
    role = True if 'admin' in effective_roles(user) else Notification.role.in_(effective_roles(user))
    query=query.where(or_(Notification.subject==user['id'],and_(Notification.subject.is_(None),role)))
    if 'system_health.read' not in permissions(user) or not effective_roles(user) & {'admin', 'head'}:
        query=query.where(Notification.kind != inbox.NOTICE_KIND)
    query=query.where(or_(Notification.kind!='task.assigned',Notification.subject==user['id']))
    query=query.where(or_(Notification.kind!='approval.result',exists(select(Approval.id).where(
        Approval.tenant_id==user['tenant_id'],Approval.id==Notification.object_ref,Approval.requester==user['id']))))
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
