"""Commercial observations, internal decisions and immutable result evidence."""

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import IntegrityError


router = APIRouter(prefix='/v2/sales/decisions', tags=['sales-decisions'])


def commit(db, result):
    try:
        value=result()
        db.commit()
        return value
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'Решение уже сохраняется; обновите историю и повторите с тем же ключом') from None
