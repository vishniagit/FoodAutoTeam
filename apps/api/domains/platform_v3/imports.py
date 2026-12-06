"""X14: normalization/preview and metadata. Applications use existing endpoints."""
import base64
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import IntegrityError
from ...security import actor, db_session, permissions
from ...services import import_wizard as service, import_mapping as ai, import_dictionaries as dictionaries
from ...services import ai_jobs
from ...services.audit import log
from . import import_schemas as s
from .ops_common import PrivateUploadRoute, private_response, whole_assortment

router = APIRouter(tags=['platform-imports'],dependencies=[Depends(private_response)], route_class=PrivateUploadRoute)


def commit(db):
    from fastapi import HTTPException
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409,'Метаданные изменились; обновите страницу') from None


@router.get('/imports/catalog',response_model=s.ImportCatalog)
def catalog(user=Depends(actor)):
    return {'targets':[dict(key=k,label=service.LABELS[k],permission=p,fields=service.fields(k)) for k,p in service.RIGHTS.items() if p in permissions(user)]}


@router.post('/imports/inspect',response_model=s.ImportInspection)
def inspect(body:s.ImportInspect,user=Depends(actor),db=Depends(db_session)):
    if not any(p in permissions(user) for p in service.RIGHTS.values()):
        from fastapi import HTTPException
        raise HTTPException(403,'Нет прав на импорт')
    return service.inspect(db,user,body)


@router.post('/imports/preview',response_model=s.ImportReview,dependencies=[Depends(whole_assortment)])
def preview(body:s.ImportNormalize,user=Depends(actor),db=Depends(db_session)):
    result = service.preview(db,user,body)
    if body.target == 'bank_statement':
        commit(db)
    return result


@router.post('/imports/errors',response_model=dict[str,str],dependencies=[Depends(whole_assortment)])
def errors(body:s.ImportNormalize,user=Depends(actor),db=Depends(db_session)):
    if body.target == 'bank_statement':
        raise HTTPException(422, 'Строки банковской выписки доступны для проверки в предпросмотре')
    review = service.preview(db,user,body)
    items, unknown = review['errors'], review['dictionary_values']
    rows = [['Строка','Колонка','Причина']]+[[str(i.get('row','')),str(i.get('column','')),str(i.get('reason',''))] for i in items]
    rows += [['',i['kind'],i['reason']+': '+i['value']] for i in unknown]
    return dict(filename='import-errors.xlsx',content_base64=base64.b64encode(service.workbook(rows,'Ошибки')).decode())


@router.post('/imports/mapping',response_model=s.MappingJobOut,status_code=202)
def mapping(body:s.MappingJob,user=Depends(actor),db=Depends(db_session)):
    # Enqueue uses the same idempotency checks; context identity is bound to the key.
    from ...ai_job_models import AIJob
    from sqlalchemy import select
    from fastapi import HTTPException
    service.allowed(user,body.target)
    if body.target == 'bank_statement':
        raise HTTPException(422, 'Сопоставьте колонки выписки в мастере')
    existing = db.scalar(select(AIJob).where(AIJob.tenant_id == user['tenant_id'],AIJob.idempotency_key == body.idempotency_key))
    if existing:
        job = ai_jobs.visible(db,user,existing.id)
        if job.task_code != 'import_mapping' or ai.source(db,user,job.subject_id) != ai.facts(body): raise HTTPException(409,'Ключ уже использован с другим файлом или целью')
        return ai.present(job)
    context = ai.save(db,user,body)
    job = ai_jobs.enqueue(db,user,'import_mapping',context.id,body.idempotency_key)
    log(db,user,'import.mapping_requested',{'job_id':job.id,'target':body.target})
    commit(db); return ai.present(job)


@router.get('/imports/mapping/{identity}',response_model=s.MappingJobOut)
def mapping_status(identity:str,user=Depends(actor),db=Depends(db_session)):
    from fastapi import HTTPException
    job = ai_jobs.visible(db,user,identity)
    if job.task_code != 'import_mapping': raise HTTPException(404,'Задача импорта не найдена')
    return ai.present(job)


@router.get('/imports/templates',response_model=s.TemplateList)
def templates(user=Depends(actor),db=Depends(db_session)):
    return {'items':service.templates(db,user)}


@router.post('/imports/templates',response_model=s.TemplateOut,status_code=201)
def create_template(body:s.TemplateCreate,user=Depends(actor),db=Depends(db_session)):
    result=service.save_template(db,user,body); commit(db); return result


@router.patch('/imports/templates/{identity}',response_model=s.TemplateOut)
def edit_template(identity:str,body:s.TemplateEdit,user=Depends(actor),db=Depends(db_session)):
    result=service.edit_template(db,user,identity,body); commit(db); return result


@router.get('/dictionaries/{kind}',response_model=s.DictionaryList)
def dictionary(kind:s.DictionaryKind,q:str='',user=Depends(actor),db=Depends(db_session)):
    return dictionaries.listing(db,user,kind,q)


@router.post('/dictionaries/{kind}',response_model=s.DictionaryItem,status_code=201)
def create_entry(kind:s.DictionaryKind,body:s.DictionaryWrite,user=Depends(actor),db=Depends(db_session)):
    result=dictionaries.create(db,user,kind,body); commit(db); return result


@router.patch('/dictionaries/{kind}/{identity}',response_model=s.DictionaryItem)
def edit_entry(kind:s.DictionaryKind,identity:str,body:s.DictionaryEdit,user=Depends(actor),db=Depends(db_session)):
    result=dictionaries.edit(db,user,kind,identity,body); commit(db); return result


@router.post('/dictionaries/{kind}/{identity}/merge-preview',response_model=s.DictionaryImpact)
def merge_preview(kind:s.DictionaryKind,identity:str,body:s.DictionaryMerge,user=Depends(actor),db=Depends(db_session)):
    return dictionaries.merge_preview(db,user,kind,identity,body.destination)


@router.post('/dictionaries/{kind}/{identity}/merge',response_model=s.DictionaryImpact)
def merge(kind:s.DictionaryKind,identity:str,body:s.DictionaryMerge,user=Depends(actor),db=Depends(db_session)):
    result=dictionaries.merge(db,user,kind,identity,body); commit(db); return result
