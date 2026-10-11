from datetime import date
import json
from fastapi import APIRouter,Depends,HTTPException,Query,Response
from pydantic import BaseModel,ConfigDict,Field,model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..knowledge_models import KnowledgeDocument,KnowledgeVersion
from ..security import db_session,require,ROLES
from ..services.operations import owned,claim
from ..services.audit import log
from ..services.knowledge import content_hash,can_read,flags,tokens,search

router=APIRouter(prefix='/knowledge',tags=['knowledge'])


class BoundedInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    @model_validator(mode='before')
    @classmethod
    def bounded(cls,value):
        try:
            if len(json.dumps(value,ensure_ascii=False,allow_nan=False))>200000:raise ValueError('Слишком большой запрос документа')
        except (ValueError,TypeError) as error:raise HTTPException(422,str(error))
        return value


class Section(BoundedInput):
    model_config=ConfigDict(extra='forbid')
    key:str=Field(pattern=r'^[a-z][a-z0-9_-]{0,79}$')
    title:str=Field(min_length=2,max_length=200)
    text:str=Field(min_length=3,max_length=15000)
    @model_validator(mode='after')
    def meaningful(self):
        self.title=self.title.strip();self.text=self.text.strip()
        if len(self.title)<2 or len(self.text)<3:raise ValueError('Заполните заголовок и текст раздела')
        return self


class VersionInput(BoundedInput):
    model_config=ConfigDict(extra='forbid')
    title:str=Field(min_length=3,max_length=200)
    owner:str=Field(min_length=2,max_length=200)
    source_ref:str=Field(min_length=3,max_length=500)
    effective_from:date
    review_on:date
    access_roles:list[str]=Field(min_length=1,max_length=10)
    sections:list[Section]=Field(min_length=1,max_length=20)
    @model_validator(mode='after')
    def valid(self):
        for field in ('title','owner','source_ref'):
            value=getattr(self,field).strip()
            if len(value)<(2 if field=='owner' else 3):raise ValueError('Заполните метаданные документа')
            setattr(self,field,value)
        if self.review_on<self.effective_from:raise ValueError('Дата проверки должна быть не раньше даты действия')
        if len(set(self.access_roles))!=len(self.access_roles) or set(self.access_roles)-set(ROLES):raise ValueError('Укажите известные уникальные роли доступа')
        if len({section.key for section in self.sections})!=len(self.sections):raise ValueError('Ключи разделов должны быть уникальными')
        if sum(len(section.text) for section in self.sections)>100000:raise ValueError('Документ превышает 100 000 символов')
        self.access_roles=sorted(self.access_roles)
        return self


class CreateInput(VersionInput):
    code:str=Field(pattern=r'^[a-z][a-z0-9_-]{2,79}$')


class AppendInput(VersionInput):
    version:int=Field(ge=1,strict=True)


class ArchiveInput(BoundedInput):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=1,strict=True)
    archived:bool=Field(strict=True)


def values(body):return body.model_dump(mode='json',exclude={'code','version'})


def make_version(document,body,user):
    data=values(body)
    return KnowledgeVersion(tenant_id=document.tenant_id,document_id=document.id,revision=document.latest_revision,
        creator=user['id'],content_hash=content_hash(data),**{**data,'effective_from':body.effective_from,'review_on':body.review_on})


def current(db,document):
    row=db.scalar(select(KnowledgeVersion).where(KnowledgeVersion.tenant_id==document.tenant_id,
        KnowledgeVersion.document_id==document.id,KnowledgeVersion.id==document.current_version_id))
    if not row:raise HTTPException(409,'Текущая версия документа отсутствует')
    return row


def visible_document(db,identity,user):
    document=db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.id==identity,KnowledgeDocument.tenant_id==user['tenant_id']))
    if not document or not can_read(user,document.access_roles):raise HTTPException(404,'Документ не найден')
    return document


def version_data(row):
    return {key:getattr(row,key) for key in ('id','document_id','revision','title','owner','source_ref','effective_from','review_on','access_roles','sections','content_hash','creator','created_at')}


def document_data(document,version):
    return {'id':document.id,'code':document.code,'version':document.version,'latest_revision':document.latest_revision,
        'current_version_id':document.current_version_id,'access_roles':document.access_roles,
        **{key:getattr(version,key) for key in ('title','owner','source_ref','effective_from','review_on')},**flags(document,version)}


def readable_rows(db,user,manage=False):
    rows=[]
    for document in db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.tenant_id==user['tenant_id']).order_by(KnowledgeDocument.code)):
        if manage or can_read(user,document.access_roles):
            version=current(db,document)
            if manage or can_read(user,version.access_roles):rows.append((document,version))
    return rows


@router.get('/roles')
def role_options(user=Depends(require('team.write'))):return ROLES


@router.get('/manage')
def manage(response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return [document_data(document,version) for document,version in readable_rows(db,user,True)]


@router.get('/manage/{document_id}')
def manage_detail(document_id:str,response:Response,user=Depends(require('team.write')),db=Depends(db_session)):
    document=owned(db,KnowledgeDocument,document_id,user['tenant_id']);version=current(db,document)
    response.headers['Cache-Control']='no-store'
    return {'document':document_data(document,version),'content':version_data(version),'access_basis':'team.write_author_configuration'}


@router.get('/search')
def retrieve(response:Response,q:str=Query(min_length=2,max_length=200),limit:int=Query(default=10,ge=1,le=30),
    include_stale:bool=True,user=Depends(require('tasks.read')),db=Depends(db_session)):
    terms=tokens(q)
    if not terms or len(terms)>20:raise HTTPException(422,'Введите от 1 до 20 слов запроса')
    response.headers['Cache-Control']='no-store'
    results=search(readable_rows(db,user),q,limit,include_stale)
    return {'mode':'local_lexical_sections','model_called':False,'external_sources_connected':False,
        'results':results,'returned':len(results),'no_data':not bool(results)}


@router.get('')
def documents(response:Response,include_archived:bool=False,user=Depends(require('tasks.read')),db=Depends(db_session)):
    response.headers['Cache-Control']='no-store'
    return [document_data(document,version) for document,version in readable_rows(db,user) if include_archived or not document.archived]


@router.post('',status_code=201)
def create(body:CreateInput,user=Depends(require('team.write')),db=Depends(db_session)):
    document=KnowledgeDocument(tenant_id=user['tenant_id'],code=body.code,access_roles=body.access_roles);db.add(document)
    try:
        db.flush();version=make_version(document,body,user);db.add(version);db.flush();document.current_version_id=version.id
        log(db,user,'knowledge.created',{'document_id':document.id,'version_id':version.id,'content_hash':version.content_hash,'access_roles':body.access_roles});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Код документа уже зарегистрирован')
    return {'document':document_data(document,version),'content':version_data(version)}


@router.post('/{document_id}/versions',status_code=201)
def append(document_id:str,body:AppendInput,user=Depends(require('team.write')),db=Depends(db_session)):
    document=owned(db,KnowledgeDocument,document_id,user['tenant_id'])
    if document.archived:raise HTTPException(422,'Восстановите документ перед добавлением версии')
    claim(db,document,body.version);document.latest_revision+=1;document.access_roles=body.access_roles
    row=make_version(document,body,user);db.add(row);db.flush();document.current_version_id=row.id
    log(db,user,'knowledge.version_appended',{'document_id':document.id,'version_id':row.id,'content_hash':row.content_hash,'access_roles':body.access_roles});db.commit()
    return {'document':document_data(document,row),'content':version_data(row)}


@router.patch('/{document_id}/archive')
def archive(document_id:str,body:ArchiveInput,user=Depends(require('team.write')),db=Depends(db_session)):
    document=owned(db,KnowledgeDocument,document_id,user['tenant_id']);claim(db,document,body.version);document.archived=body.archived
    log(db,user,'knowledge.archive_changed',{'document_id':document.id,'archived':body.archived});db.commit()
    return document_data(document,current(db,document))


@router.get('/{document_id}/versions')
def versions(document_id:str,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    document=visible_document(db,document_id,user);response.headers['Cache-Control']='no-store'
    rows=db.scalars(select(KnowledgeVersion).where(KnowledgeVersion.tenant_id==user['tenant_id'],KnowledgeVersion.document_id==document.id).order_by(KnowledgeVersion.revision))
    return [{**{key:getattr(row,key) for key in ('id','revision','title','effective_from','review_on','content_hash','created_at')},**flags(document,row)} for row in rows if can_read(user,row.access_roles)]


@router.get('/{document_id}/versions/{version_id}')
def detail(document_id:str,version_id:str,response:Response,user=Depends(require('tasks.read')),db=Depends(db_session)):
    document=visible_document(db,document_id,user)
    row=db.scalar(select(KnowledgeVersion).where(KnowledgeVersion.tenant_id==user['tenant_id'],KnowledgeVersion.document_id==document.id,KnowledgeVersion.id==version_id))
    if not row or not can_read(user,row.access_roles):raise HTTPException(404,'Версия документа не найдена')
    response.headers['Cache-Control']='no-store'
    return {'document':document_data(document,current(db,document)),'content':version_data(row),'state':flags(document,row),
        'source_mode':'manual_plaintext','model_called':False}
