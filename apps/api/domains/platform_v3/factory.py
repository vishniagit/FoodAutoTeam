from ...services.platform_read_session import read_session
"""P10a: read-only sources, validation and explicit AI requests. Sending is P7."""
from typing import Literal
from fastapi import APIRouter, Depends, Query
from ...security import actor, db_session
from ...services import platform_factory as service, ai_jobs, factory_ai
from ...services.audit import log
from .factory_schemas import (Provider, FactoryProducts, FactoryProduct, CategoryPage, CategoryDetail,
    CardForm, Validation, AIRequest, FactoryJob, FactoryQueue, Stage)

router = APIRouter(prefix='/factory', tags=['card-factory'])


@router.get('/products', response_model=FactoryProducts)
def products(q: str = Query('', max_length=120), limit: int = Query(50, ge=1, le=100), user=Depends(actor), db=Depends(db_session)):
    return service.product_list(db, user, q, limit)


@router.get('/categories', response_model=CategoryPage)
def categories(provider: Provider, q: str = Query('', max_length=120), user=Depends(actor), db=Depends(db_session)):
    return service.categories(db, user, provider, q)


@router.get('/categories/{category_id}', response_model=CategoryDetail)
def category(category_id: str, provider: Provider, user=Depends(actor), db=Depends(db_session)):
    return service.category_detail(db, user, provider, category_id)


@router.post('/categories/{category_id}/load', response_model=CategoryDetail, status_code=202)
def load_category(category_id: str, provider: Provider, user=Depends(actor), db=Depends(db_session)):
    """Queue the category's characteristics for the catalog worker. Nothing is sent to the cabinet."""
    return service.load_category(db, user, provider, category_id)


@router.get('/queue', response_model=FactoryQueue)
def queue(stage: Stage | None = None, provider: Provider | None = None, source: Literal['attention', 'design'] | None = None,
          assignee: str | None = Query(None, max_length=100), has_issues: bool | None = None,
          q: str = Query('', max_length=120), limit: int = Query(50, ge=1, le=100),
          cursor: str | None = Query(None, max_length=2048), only_attention: bool = False,
          user=Depends(actor), db=Depends(read_session)):
    return service.queue(db, user, stage=stage, provider=provider, assignee=assignee,
                         has_issues=has_issues, q=q, limit=limit, cursor=cursor, source=source, only_attention=only_attention)


@router.get('/products/{sku}', response_model=FactoryProduct)
def product(sku: str, user=Depends(actor), db=Depends(db_session)):
    return service.product(db, user, sku)


@router.post('/products/{sku}/validate', response_model=Validation)
def validate(sku: str, body: CardForm, user=Depends(actor), db=Depends(db_session)):
    return service.validate(db, user, sku, body)


def enqueue(db, user, sku, body, code):
    service.access(user, write=True)
    identity = factory_ai.subject(sku, body.provider, body.category_id if code == 'card_content' else '')
    job = ai_jobs.enqueue(db, user, code, identity, body.request_key)
    log(db, user, 'factory.ai_requested', {'sku_id': sku, 'job_id': job.id, 'task_code': code})
    db.commit()
    return ai_jobs.present(job)


@router.post('/products/{sku}/content', response_model=FactoryJob, status_code=202)
def content(sku: str, body: AIRequest, user=Depends(actor), db=Depends(db_session)):
    if not body.category_id:
        from fastapi import HTTPException
        raise HTTPException(422, 'Сначала выберите категорию')
    return enqueue(db, user, sku, body, 'card_content')


@router.post('/products/{sku}/category', response_model=FactoryJob, status_code=202)
def suggest_category(sku: str, body: AIRequest, user=Depends(actor), db=Depends(db_session)):
    return enqueue(db, user, sku, body, 'card_category')


@router.get('/jobs/{job_id}', response_model=FactoryJob)
def job(job_id: str, user=Depends(actor), db=Depends(db_session)):
    service.access(user)
    row = ai_jobs.visible(db, user, job_id)
    if row.task_code not in ('card_content', 'card_category'):
        from fastapi import HTTPException
        raise HTTPException(404, 'Задача фабрики не найдена')
    return ai_jobs.present(row)
