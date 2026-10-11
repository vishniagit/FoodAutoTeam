"""Read-only role homepage metrics."""
from fastapi import APIRouter, Depends, Response
from ..security import db_session, require
from ..services.role_dashboard import report

router = APIRouter(prefix='/role-dashboard', tags=['role-dashboard'])


@router.get('')
def dashboard(response: Response, user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return report(db, user)
