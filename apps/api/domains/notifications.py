from ..security import effective_roles, permissions
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select, and_, or_, exists
from ..models import Approval, Notification, now
from ..security import db_session, require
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
               user=Depends(require('notifications.read')),db=Depends(db_session), push:bool=False,
               device_id:str|None=Query(None,max_length=128)):
    response.headers['Cache-Control']='no-store'
    if push:
        from ..external_access_models import PushDevice
        from ..services.external_push import devices, kind_filter, preference
        at = now()
        empty = {'items': [], 'next_cursor': None, 'has_more': False, 'as_of': at}
        device = db.scalar(devices(db, user).where(PushDevice.id == device_id)) if device_id else None
        if device is None:
            return empty
        settings, quiet = preference(db, user, at)
        if quiet or not settings['enabled']:
            return empty
        return inbox.listing(db, user, 'unread', 'all', limit, delivery_filter=(
            kind_filter(settings) & (Notification.last_event_at > device.created_at)))
    return inbox.listing(db,user,state,category,limit,cursor)


# Register before /{notification_id}/read: /inbox/read otherwise matches it.
@router.post('/inbox/read',response_model=inbox.ReadResult)
def inbox_read(body:inbox.ReadInput,response:Response,user=Depends(require('notifications.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    value=inbox.mark_read(db,user,body);db.commit();return value
