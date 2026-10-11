"""Manual read-only UTF-8 export; no mutations or accepted-company flag."""
from fastapi import APIRouter, Depends, Path, Response

from ..security import db_session, require
from ..services.process_uat_export import markdown

router = APIRouter(prefix='/process-uat', tags=['process-uat'])


@router.get('/plans/{identity}/markdown')
def download(identity: str = Path(min_length=1, max_length=120),
             user=Depends(require('tasks.read')), db=Depends(db_session)):
    content, filename = markdown(db, user, identity)
    return Response(content, media_type='text/markdown; charset=utf-8', headers={
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        'Content-Disposition': 'attachment; filename="' + filename + '"'})
