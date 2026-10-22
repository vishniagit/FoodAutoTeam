import json
import os
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from ..security import db_session
from ..services import local_auth

router = APIRouter(prefix='/auth/local', tags=['personal-login'])


async def credentials(request, allowed):
    # This explicit parser prevents validation errors from echoing passwords or
    # setup secrets in FastAPI's normal "input" error fields.
    if request.headers.get('origin') not in os.getenv('WEB_ORIGIN', 'http://127.0.0.1:3000').split(','):
        raise HTTPException(403, 'Недопустимый источник запроса')
    if request.headers.get('content-type', '').split(';')[0].strip() != 'application/json':
        raise HTTPException(400, 'Требуется JSON')
    raw = await request.body()
    if len(raw) > 4096:
        raise HTTPException(413, 'Размер запроса превышает допустимый предел')
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, 'Некорректные данные входа') from None
    if not isinstance(body, dict) or set(body) != set(allowed) or any(not isinstance(body[key], str) for key in allowed):
        raise HTTPException(400, 'Некорректные данные входа')
    return body


def set_cookie(response, token):
    response.headers['Cache-Control'] = 'no-store'
    response.set_cookie('slim_session', token, httponly=True, samesite='strict',
                        secure=os.getenv('COOKIE_SECURE', 'false') == 'true',
                        max_age=local_auth.SESSION_TTL)


@router.post('/setup')
async def setup(request: Request, response: Response, db=Depends(db_session)):
    body = await credentials(request, ('token', 'password'))
    token = await run_in_threadpool(local_auth.setup, db, body['token'], body['password'], request.cookies.get('slim_session'))
    set_cookie(response, token)
    return {'ok': True}


@router.post('/login')
async def login(request: Request, response: Response, db=Depends(db_session)):
    body = await credentials(request, ('login', 'password'))
    token = await run_in_threadpool(local_auth.login, db, body['login'], body['password'], request.cookies.get('slim_session'))
    set_cookie(response, token)
    return {'ok': True}
