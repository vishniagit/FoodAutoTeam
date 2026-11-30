"""Workspace product readouts, catalog maintenance and linked work."""
from typing import Literal
from fastapi import Depends
from ..security import db_session, require
from .workspace_v2_router import router


@router.get('/products/attention')
def products_attention(status:Literal['active','draft','paused','archived','']='active',user=Depends(require('catalog.read')),db=Depends(db_session)):
    """How many products of the status have each kind of flag."""
    from ..services import attention_v2
    return attention_v2.counts(db,user,status)
