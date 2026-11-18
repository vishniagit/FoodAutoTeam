from ...security import effective_roles
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool
from ...security import actor, db_session, require
from ...local_account_models import LocalAccount
from ...services import local_auth, platform_users
from ..local_auth import credentials, credential_schema, set_cookie
from .schemas import CreateUser, Invitation, Ok, ResetPassword, UpdateUser, User, Users

router = APIRouter()


def owner(user=Depends(require('team.write'))):
    if user.get('demo') or not effective_roles(user) & {'head', 'admin'}:
        raise HTTPException(403, 'Управлять входами может руководитель или администратор')
    return user


@router.get('/admin/users', response_model=Users)
def users(user=Depends(owner), db=Depends(db_session)):
    rows = db.scalars(select(LocalAccount).where(LocalAccount.tenant_id == user['tenant_id']).order_by(LocalAccount.login))
    return {'items': [platform_users.present(db, row) for row in rows]}


@router.post('/admin/users', status_code=201, response_model=Invitation)
def create(body: CreateUser, user=Depends(owner), db=Depends(db_session)):
    try:
        return platform_users.create(db, user, body)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Логин уже занят') from None


@router.put('/admin/users/{identity}', response_model=User)
def edit(identity: str, body: UpdateUser, user=Depends(owner), db=Depends(db_session)):
    return platform_users.edit(db, user, identity, body)


@router.post('/admin/users/{identity}/reset-password', response_model=Invitation)
def reset(identity: str, body: ResetPassword, user=Depends(owner), db=Depends(db_session)):
    return platform_users.reset(db, user, identity, body.version)


@router.post('/auth/accept-invite', response_model=Ok, openapi_extra=credential_schema('token', 'password'))
async def accept(request: Request, response: Response, db=Depends(db_session)):
    body = await credentials(request, ('token', 'password'))
    token = await run_in_threadpool(local_auth.setup, db, body['token'], body['password'], request.cookies.get('slim_session'))
    set_cookie(response, token)
    return {'ok': True}


@router.post('/auth/password', response_model=Ok, openapi_extra=credential_schema('old_password', 'password'))
async def password(request: Request, response: Response, user=Depends(actor), db=Depends(db_session)):
    body = await credentials(request, ('old_password', 'password'))
    token = await run_in_threadpool(platform_users.change_password, db, user, body['old_password'], body['password'], request.cookies.get('slim_session'),
                                    request.client.host if request.client else 'unknown')
    set_cookie(response, token)
    return {'ok': True}
