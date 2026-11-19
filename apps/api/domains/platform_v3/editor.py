from fastapi import APIRouter, Depends, Response, Query
from ...security import actor, db_session, require
from ...workspace_models import DesignAsset
from ...services import platform_editor as service
from ...services import published_media
from ...services.operations import owned
from ...services.audit import log
from . import editor_schemas as s

router = APIRouter(prefix='/editor', tags=['platform-editor'])


def reader(user=Depends(actor)):
    service.reader(user)
    return user


@router.get('/images/status', response_model=s.StudioStatus)
def images_status(response: Response, user=Depends(reader)):
    from ...services import editor_images
    response.headers['Cache-Control'] = 'no-store'
    return editor_images.status(user)


@router.get('/images/history', response_model=s.StudioHistory)
def images_history(response: Response, sku_id: str | None = Query(None, min_length=1, max_length=100),
                   limit: int = Query(4, ge=1, le=24), user=Depends(reader), db=Depends(db_session)):
    from ...services import editor_images
    response.headers['Cache-Control'] = 'no-store'
    # E26: without a product the history is the tenant-wide gallery and queue.
    return editor_images.history(db, user, sku_id, limit=limit)


@router.post('/images', response_model=s.StudioImageJob, status_code=202)
def create_image(body: s.StudioImageRequest, user=Depends(require('content.write')), db=Depends(db_session)):
    from ...services import editor_images
    return editor_images.create(db, user, body)


@router.post('/images/{job_id}/save', response_model=s.AssetView)
def save_image(job_id: str, user=Depends(require('content.write')), db=Depends(db_session)):
    from ...services import editor_images
    return editor_images.save(db, user, job_id)


@router.get('/projects', response_model=s.ProjectPage)
def projects(q: str = Query('', max_length=120), sku_id: str | None = Query(None, max_length=100),
             limit: int = Query(8, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
             user=Depends(reader), db=Depends(db_session)):
    return service.projects(db, user, q=q, sku_id=sku_id, limit=limit, cursor=cursor)


@router.get('/products', response_model=s.EditorProducts)
def products(q: str = Query('', max_length=120), without_projects: bool = False,
             without_images: bool = False, recent: bool = False, category: str = Query('', max_length=200),
             limit: int = Query(12, ge=1, le=100), cursor: str | None = Query(None, max_length=2048),
             user=Depends(reader), db=Depends(db_session)):
    return service.products_page(db, user, q=q, without_projects=without_projects, without_images=without_images,
                                 recent=recent, category=category, limit=limit, cursor=cursor)


@router.get('/workspace/{sku_id}', response_model=s.EditorWorkspace)
def workspace(sku_id: str, user=Depends(reader), db=Depends(db_session)):
    return service.workspace(db, user, sku_id)


@router.post('/assets', response_model=s.AssetView, status_code=201)
def upload(body: s.AssetUpload, user=Depends(require('design.write')), db=Depends(db_session)):
    from ...models import SKU
    owned(db, SKU, body.sku_id, user['tenant_id'])
    row, size, _ = service.make_asset(db, user, body.sku_id, body.name, body.rights, body.image)
    log(db, user, 'editor.asset_created', {'asset_id': row.id, 'sku_id': row.sku_id, 'sha256': row.sha256})
    db.commit()
    return service.asset_view(row, size)


@router.get('/assets/{asset_id}/image', responses={200: {'content': {'image/png': {}, 'image/jpeg': {}}}})
def image(asset_id: str, user=Depends(reader), db=Depends(db_session)):
    row = owned(db, DesignAsset, asset_id, user['tenant_id'])
    mime = 'image/png' if row.data.startswith(b'\x89PNG') else 'image/jpeg'
    return Response(row.data, media_type=mime, headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


@router.get('/media/{sku_id}', response_model=list[s.AssetView])
def media(sku_id: str, user=Depends(reader), db=Depends(db_session)):
    return service.assets(db, user, sku_id, media=True)


@router.post('/assets/{asset_id}/publish', response_model=s.PublicationView)
def publish(asset_id: str, body: s.PublicationConsent, user=Depends(require('design.write')), db=Depends(db_session)):
    row = published_media.publish(db, user, asset_id)
    db.commit()
    return published_media.view(row)


@router.post('/publications/{publication_id}/revoke', response_model=s.PublicationView)
def revoke(publication_id: str, body: s.PublicationConsent, user=Depends(reader), db=Depends(db_session)):
    row = published_media.revoke(db, user, publication_id)
    db.commit()
    return published_media.view(row)


@router.post('/projects', response_model=s.ProjectView, status_code=201)
def create(body: s.SaveProject, user=Depends(require('design.write')), db=Depends(db_session)):
    return service.save(db, user, body)


@router.get('/projects/{project_id}', response_model=s.ProjectView)
def detail(project_id: str, user=Depends(reader), db=Depends(db_session)):
    return service.view(db, service.project(db, user, project_id))


@router.put('/projects/{project_id}', response_model=s.ProjectView)
def save(project_id: str, body: s.SaveProject, user=Depends(require('design.write')), db=Depends(db_session)):
    return service.save(db, user, body, project_id)


@router.get('/projects/{project_id}/versions/{revision_id}', response_model=s.ProjectView)
def version(project_id: str, revision_id: str, user=Depends(reader), db=Depends(db_session)):
    row = service.project(db, user, project_id)
    rev = service.revision(db, row, revision_id)
    snapshot = rev.snapshot
    return service.view(db, row).model_copy(update={'document': s.EditorDocument.model_validate(snapshot['editor']),
        'title': snapshot['project']['title'], 'brief': snapshot['project']['brief'],
        'preview_url': service.asset_url(snapshot['render_asset']['id'])})


@router.post('/projects/{project_id}/restore', response_model=s.ProjectView)
def restore(project_id: str, body: s.Restore, user=Depends(require('design.write')), db=Depends(db_session)):
    return service.restore(db, user, project_id, body)


@router.post('/projects/{project_id}/comments', response_model=list[s.CommentView], status_code=201)
def comment(project_id: str, body: s.EditorCommentInput, user=Depends(reader), db=Depends(db_session)):
    row = service.project(db, user, project_id)
    log(db, user, 'editor.comment', {'project_id': row.id, 'text': body.text})
    db.commit()
    return service.view(db, row).comments


@router.post('/projects/{project_id}/export', response_model=s.AssetView, status_code=201)
def export(project_id: str, body: s.ExportImage, user=Depends(require('design.write')), db=Depends(db_session)):
    return service.export(db, user, project_id, body)


@router.post('/projects/{project_id}/images', response_model=s.ImageJob, status_code=202)
def request_image(project_id: str, body: s.ImageRequest, user=Depends(require('design.write')), db=Depends(db_session)):
    from ...services import card_images, ai_jobs
    row = service.project(db, user, project_id)
    if row.version != body.version:
        from fastapi import HTTPException
        raise HTTPException(409, 'Сохраните актуальную версию проекта')
    rev = service.history.latest(db, row)
    if rev is None:
        from fastapi import HTTPException
        raise HTTPException(409, 'Сначала сохраните новую версию редактора')
    job = ai_jobs.enqueue(db, user, 'card_images', rev.id, body.idempotency_key)
    log(db, user, 'editor.image_requested', {'job_id': job.id, 'project_id': row.id})
    db.commit()
    return card_images.present(db, job)


@router.get('/images/{job_id}', response_model=s.ImageJob | s.StudioImageJob)
def image_status(job_id: str, response: Response, user=Depends(reader), db=Depends(db_session)):
    from ...services import card_images, ai_jobs
    from ...services import editor_images
    from ...ai_job_models import AIJob
    from ...security import permissions
    response.headers['Cache-Control'] = 'no-store'
    if db.get(AIJob, job_id) is None:
        return editor_images.present(db, user, editor_images.request(db, user, job_id))
    if 'design.write' not in permissions(user):
        from fastapi import HTTPException
        raise HTTPException(403, 'Нет доступа к задаче макета')
    job = ai_jobs.visible(db, user, job_id)
    if job.task_code != 'card_images':
        from fastapi import HTTPException
        raise HTTPException(404, 'Задача изображений не найдена')
    return card_images.present(db, job)
