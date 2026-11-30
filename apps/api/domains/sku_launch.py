"""Standalone preparation router: deliberately not mounted in main.py."""
from typing import Annotated
from fastapi import APIRouter,HTTPException,Path
from sqlalchemy.exc import IntegrityError

router=APIRouter(prefix='/sku-launch',tags=['sku-launch'])
Identity=Annotated[str,Path(min_length=1,max_length=100)]


def commit(db):
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Конфликт кода, EAN или ключа действия') from None
