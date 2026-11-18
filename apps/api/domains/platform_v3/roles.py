"""Organization role editor. Authorization is rechecked inside each writer."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.exc import IntegrityError
from ...security import db_session, require
from ...services import role_policies as service
from .role_schemas import RoleCatalog, RoleDetail, RolePreview, RoleHistory
from .ops_common import private_response

router = APIRouter(prefix='/settings/roles', tags=['platform-roles'], dependencies=[Depends(private_response)])


def commit(db, action):
    try:
        result = action()
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        from fastapi import HTTPException
        raise HTTPException(409, service.CONFLICT) from None


@router.get('', response_model=RoleCatalog)
def listing(user=Depends(require('team.read')), db=Depends(db_session)):
    return service.catalog(db, user)


@router.get('/history', response_model=RoleHistory)
def history(limit: int = Query(100, ge=1, le=500), user=Depends(require('team.read')), db=Depends(db_session)):
    return service.history(db, user, limit)


@router.get('/{code}', response_model=RoleDetail)
def detail(code: str, user=Depends(require('team.read')), db=Depends(db_session)):
    return service.detail(db, user, code)


@router.post('', response_model=RoleDetail, status_code=201)
def create(body: service.NewRole, user=Depends(require('team.write')), db=Depends(db_session)):
    return commit(db, lambda: service.create(db, user, body))


@router.post('/{code}/preview', response_model=RolePreview)
def preview(code: str, body: service.Change, reset: bool = False, user=Depends(require('team.read')), db=Depends(db_session)):
    return service.preview(db, user, code, body, reset)


@router.patch('/{code}', response_model=RoleDetail)
def save(code: str, body: service.Change, user=Depends(require('team.write')), db=Depends(db_session)):
    return commit(db, lambda: service.save(db, user, code, body))


@router.post('/{code}/reset', response_model=RoleDetail)
def reset(code: str, body: service.Reset, user=Depends(require('team.write')), db=Depends(db_session)):
    return commit(db, lambda: service.save(db, user, code, body, True))


@router.post('/{code}/archive', response_model=RoleDetail)
def archive(code: str, body: service.Revision, user=Depends(require('team.write')), db=Depends(db_session)):
    return commit(db, lambda: service.archive(db, user, code, body))


@router.post('/{code}/restore', response_model=RoleDetail)
def restore(code: str, body: service.Revision, user=Depends(require('team.write')), db=Depends(db_session)):
    return commit(db, lambda: service.archive(db, user, code, body, True))
