from ..security import effective_roles
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, func, or_
from sqlalchemy.exc import IntegrityError
from ..discussion_models import DiscussionMessage as Message, DiscussionRead as ReadState
from ..models import Approval, Task, Notification, SKU, now
from ..security import ROLES, actor, db_session, permissions
from ..services.audit import log
from ..services.task_visibility import query_visible_tasks
from .approvals import is_visible, approval_dict
from ..services.task_presenter import task_dict

router = APIRouter(prefix='/discussions', tags=['discussions'])
# A product thread holds the team's notes about the product; it notifies no one.
Kind = Literal['task', 'approval', 'product']
READ = {'task': 'tasks.read', 'approval': 'approvals.read', 'product': 'catalog.read'}
WRITE = {'task': 'tasks.write', 'approval': 'approvals.create', 'product': 'tasks.write'}

def visible_object(db, user, kind, identity):
    if READ[kind] not in permissions(user):
        raise HTTPException(403, 'Нет доступа к обсуждению')
    if kind == 'product':
        from .catalog import catalog_read_query
        row = db.scalar(catalog_read_query(db, user).where(SKU.id == identity))
    elif kind == 'task':
        row = db.scalar(query_visible_tasks(user).where(Task.id == identity))
    else:
        row = db.scalar(select(Approval).where(Approval.id == identity, Approval.tenant_id == user['tenant_id']))
        if row and not is_visible(row, user, db):
            row = None
    if row is None:
        raise HTTPException(404, 'Объект обсуждения не найден')
    return row

def presented(message):
    return {key: getattr(message, key) for key in ('id', 'actor_label', 'text', 'created_at', 'request_id')}

class NewMessage(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    request_id: UUID

    @field_validator('text')
    @classmethod
    def meaningful(cls, value):
        if not value.strip():
            raise ValueError('Введите сообщение')
        return value.strip()

@router.get('/{kind}/{identity}')
def messages(kind: Kind, identity: str, response: Response,
             before: str | None = Query(None, max_length=128),
             user=Depends(actor), db=Depends(db_session)):
    visible_object(db, user, kind, identity)
    query = select(Message).where(Message.tenant_id == user['tenant_id'], Message.object_type == kind, Message.object_id == identity)
    if before:
        anchor = db.scalar(query.where(Message.id == before))
        if anchor is None:
            raise HTTPException(422, 'Страница обсуждения недоступна')
        query = query.where((Message.created_at < anchor.created_at) | ((Message.created_at == anchor.created_at) & (Message.id < anchor.id)))
    rows = db.scalars(query.order_by(Message.created_at.desc(), Message.id.desc()).limit(51)).all()
    response.headers['Cache-Control'] = 'no-store'
    receipt = db.scalar(select(ReadState).where(ReadState.tenant_id == user['tenant_id'], ReadState.object_type == kind, ReadState.object_id == identity, ReadState.actor == user['id']))
    anchor = db.scalar(select(Message).where(Message.tenant_id == user['tenant_id'], Message.object_type == kind, Message.object_id == identity, Message.id == receipt.last_message_id)) if receipt else None
    unread_query = select(func.count()).select_from(Message).where(Message.tenant_id == user['tenant_id'], Message.object_type == kind, Message.object_id == identity, Message.actor != user['id'])
    if anchor: unread_query = unread_query.where(or_(Message.created_at > anchor.created_at, (Message.created_at == anchor.created_at)&(Message.id > anchor.id)))
    return {'unread_count': db.scalar(unread_query), 'items': [presented(row) for row in reversed(rows[:50])],
            'has_more': len(rows) > 50, 'next_before': rows[49].id if len(rows) > 50 else None}

@router.post('/{kind}/{identity}', status_code=201)
def send(kind: Kind, identity: str, body: NewMessage,
         user=Depends(actor), db=Depends(db_session)):
    object_row = visible_object(db, user, kind, identity)
    if WRITE[kind] not in permissions(user):
        raise HTTPException(403, 'Обсуждение доступно только для чтения')
    request_id = str(body.request_id)
    def existing():
        return db.scalar(select(Message).where(Message.tenant_id == user['tenant_id'], Message.actor == user['id'], Message.request_id == request_id))
    def replay(row):
        if row.object_type != kind or row.object_id != identity or row.text != body.text:
            raise HTTPException(409, 'Идентификатор сообщения уже использован')
        return presented(row)
    old = existing()
    if old:
        return replay(old)
    from ..workspace_models import Employee
    person = db.scalar(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id'], Employee.active.is_(True)))
    row = Message(tenant_id=user['tenant_id'], object_type=kind, object_id=identity,
                  actor=user['id'], actor_label=person.name[:120] if person else ', '.join(ROLES.get(role, role) for role in user['roles'])[:120],
                  text=body.text, request_id=request_id)
    db.add(row)
    try:
        db.flush()
        recipients = set() if kind == 'product' else {object_row.role} if kind == 'task' else set(object_row.route) | set(object_row.requester_roles)
        for role in sorted(recipients - effective_roles(user)):
            kind_code = ('task' if kind == 'task' else 'approval') + '.discussion'
            notification = db.scalar(select(Notification).where(Notification.tenant_id == user['tenant_id'], Notification.kind == kind_code, Notification.object_ref == identity, Notification.role == role).with_for_update())
            if notification:
                notification.event_count += 1
                notification.last_event_at = now()
                notification.read_at = None
                notification.read_by = None
                notification.resolved_at = None
            else:
                db.add(Notification(tenant_id=user['tenant_id'], kind=kind_code, object_ref=identity, role=role, title=('Новое сообщение по задаче: ' if kind == 'task' else 'Новое сообщение по согласованию: ') + object_row.title[:200]))
        log(db, user, 'discussion.message_created', {'id': row.id, 'object_type': kind, 'object_id': identity})
        db.commit()
    except IntegrityError:
        db.rollback()
        old = existing()
        if old:
            return replay(old)
        raise
    return presented(row)

@router.get('/objects/{kind}/{identity}')
def object_detail(kind: Kind, identity: str, response: Response, user=Depends(actor), db=Depends(db_session)):
    row = visible_object(db, user, kind, identity)
    response.headers['Cache-Control'] = 'no-store'
    if kind == 'product': return {'id': row.id, 'code': row.code, 'name': row.name}
    return task_dict(row, db, user) if kind == 'task' else approval_dict(row, user, db)


class ReadInput(BaseModel):
    last_message_id: str = Field(min_length=1, max_length=128)


@router.post('/{kind}/{identity}/read')
def read_messages(kind: Kind, identity: str, body: ReadInput, user=Depends(actor), db=Depends(db_session)):
    visible_object(db, user, kind, identity)
    anchor = db.scalar(select(Message).where(Message.id == body.last_message_id, Message.tenant_id == user['tenant_id'], Message.object_type == kind, Message.object_id == identity))
    if not anchor: raise HTTPException(422, 'Сообщение не принадлежит этому обсуждению.')
    # Serialize acknowledgements using the thread row, including SQLite's write
    # lock. A late request cannot move the personal read marker backwards.
    from sqlalchemy import update
    model = {'task': Task, 'approval': Approval, 'product': SKU}[kind]
    db.execute(update(model).where(model.id == identity, model.tenant_id == user['tenant_id']).values(id=identity))
    receipt = db.scalar(select(ReadState).where(ReadState.tenant_id == user['tenant_id'], ReadState.object_type == kind, ReadState.object_id == identity, ReadState.actor == user['id']))
    if receipt:
        previous = db.scalar(select(Message).where(Message.id == receipt.last_message_id, Message.tenant_id == user['tenant_id']))
        if previous and (previous.created_at, previous.id) >= (anchor.created_at, anchor.id): return {'ok': True}
        receipt.last_message_id = anchor.id
    else:
        db.add(ReadState(tenant_id=user['tenant_id'], object_type=kind, object_id=identity, actor=user['id'], last_message_id=anchor.id))
    log(db, user, 'discussion.read', {'object_type': kind, 'object_id': identity, 'last_message_id': anchor.id})
    db.commit(); return {'ok': True}
