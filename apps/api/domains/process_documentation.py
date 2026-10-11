"""Tenant-scoped read-only process draft JSON and UTF-8 Markdown."""
from fastapi import APIRouter, Depends, HTTPException, Path, Response
from sqlalchemy import select
from ..process_map_models import ProcessMap, ProcessMapVersion
from ..security import db_session, require
from ..services.process_documentation import build_document, markdown

router = APIRouter(prefix='/process-documentation', tags=['process-documentation'])


def document(db, user, identity, number):
    row = db.scalar(select(ProcessMapVersion).join(ProcessMap, ProcessMap.id == ProcessMapVersion.map_id)
        .where(ProcessMap.tenant_id == user['tenant_id'], ProcessMap.id == identity,
            ProcessMapVersion.tenant_id == user['tenant_id'], ProcessMapVersion.map_id == identity,
            ProcessMapVersion.number == number))
    if row is None:
        raise HTTPException(404, 'Версия процесса недоступна в вашей организации')
    try:
        return build_document(row)
    except ValueError:
        raise HTTPException(422, 'Сохранённая версия процесса не подходит для ограниченного документа') from None


@router.get('/{identity}/versions/{number}')
def read(response: Response, identity: str = Path(min_length=1, max_length=100), number: int = Path(ge=1),
        user=Depends(require('tasks.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    return document(db, user, identity, number)


@router.get('/{identity}/versions/{number}/markdown')
def download(identity: str = Path(min_length=1, max_length=100), number: int = Path(ge=1),
        user=Depends(require('tasks.read')), db=Depends(db_session)):
    report = document(db, user, identity, number)
    try:
        content = markdown(report)
    except ValueError:
        raise HTTPException(422, 'Документ превышает допустимый размер') from None
    return Response(content, media_type='text/markdown; charset=utf-8', headers={'Cache-Control': 'no-store',
        'Content-Disposition': 'attachment; filename="process-draft.md"', 'X-Content-Type-Options': 'nosniff'})
