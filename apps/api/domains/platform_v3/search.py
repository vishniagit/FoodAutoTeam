from fastapi import APIRouter, Depends, Query
from ...security import actor, db_session
from ...services.platform_search import search
from .schemas import SearchResults

router = APIRouter()


@router.get('/search', response_model=SearchResults)
def lookup(q: str = Query('', max_length=120), user=Depends(actor), db=Depends(db_session)):
    return search(db, user, q.strip())
