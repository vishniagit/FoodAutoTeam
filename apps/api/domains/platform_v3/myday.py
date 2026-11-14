from typing import Literal
from fastapi import APIRouter, Depends
from ...security import db_session, require
from ...services.platform_myday import myday as compose
from .core_schemas import MyDay

router = APIRouter(tags=['platform-myday'])


@router.get('/myday', response_model=MyDay)
def myday(role: Literal['head', 'marketplace_manager', 'designer', 'admin'] | None = None,
          user=Depends(require('tasks.read')), db=Depends(db_session)):
    return compose(db, user, role)
