"""Unmounted read-only lifecycle inventory; no mutation endpoint."""
from fastapi import APIRouter, Depends, Response
from ..security import actor, db_session
from ..services.pii_lifecycle_preview import PreviewInput, inventory

router = APIRouter(prefix='/pii-lifecycle', tags=['pii-lifecycle'])


@router.post('/preview')
def preview(body: PreviewInput, response: Response, user=Depends(actor), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return inventory(db, user, body)
