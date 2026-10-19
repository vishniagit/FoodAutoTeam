"""User workflows for the repaired product workspace."""
import base64
from datetime import date, timedelta
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
import pytest
from apps.api.models import Base, SKU, Task
from apps.api.content_quality_models import ContentRequirement
from apps.api.approval_policy_models import ApprovalPolicy, ApprovalExecution, ApprovalPolicyBinding
from apps.api.workspace_models import Employee, QualityDocument
from apps.api.security import actor
from apps.api.domains import product_documents, attachments, sku_attributes, content_workspace, task_details, growth, food_specs
from apps.api.services import tasks_v2
from apps.api.services.product_template import workbook_bytes, COLUMNS
from test_sku_matrix import matrix_api

@pytest.fixture
def workspace():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SKU(id='sku',tenant_id='one',code='REPAIR',name='Проверочный товар',category='Еда',price=150,cost=60,stock=0))
        db.add(SKU(id='foreign',tenant_id='two',code='OTHER',name='Чужой товар',category='Еда',price=150,cost=60,stock=0))
        db.commit()
    app=FastAPI();app.state.engine=engine
    for module in (product_documents,attachments,sku_attributes,content_workspace,task_details,growth,food_specs):app.include_router(module.router)
    user={'id':'head','tenant_id':'one','roles':['head'],'demo':False}
    app.dependency_overrides[actor]=lambda:user
    with TestClient(app) as client:yield client,engine,user
    engine.dispose()

def doc_body():
    return {'sku_id':'sku','kind':'declaration','number':'DECL-01','valid_from':date.today().isoformat(),'valid_until':(date.today()+timedelta(days=365)).isoformat(),'file_ref':'https://example.com/doc.pdf','request_id':str(uuid4())}

def pdf():
    # A minimal structured PDF accepted by the existing signature validator.
    return b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\nxref\n0 1\n0000000000 65535 f\ntrailer\n<< /Root 1 0 R >>\nstartxref\n50\n%%EOF'

def test_document_upload_update_history_and_tenant_access(workspace):
    client,engine,user=workspace
    data=pdf();offset=data.index(b'xref');data=data.replace(b'startxref\n50',b'startxref\n'+str(offset).encode())
    body={**doc_body(),'file_ref':'','file':{'file_name':'declaration.pdf','mime_type':'application/pdf','content_base64':base64.b64encode(data).decode()}}
    r=client.post('/product-documents',json=body);assert r.status_code==201,r.text
    identity=r.json()['id']
    assert client.post('/product-documents',json=body).json()['id']==identity
    with Session(engine) as db:
        row=db.get(QualityDocument,identity);ref=row.file_ref;rev=product_documents.revision(row)
    assert client.get(ref.removeprefix('/api')+'?inline=true').content==data
    update={**doc_body(),'number':'DECL-02','file_ref':ref,'revision':rev}
    r=client.put('/product-documents/'+identity,json=update);assert r.status_code==200,r.text
    history=client.get('/product-documents/'+identity+'/history').json()['items'];assert len(history)==2 and history[0]['before']['number']=='DECL-01'
    assert client.put('/product-documents/'+identity,json={**update,'number':'STALE','request_id':str(uuid4())}).status_code==409
    user['tenant_id']='two'
    assert client.get(ref.removeprefix('/api')).status_code==404
    assert client.get('/product-documents/'+identity+'/history').status_code==404

def test_document_format_and_rights(workspace):
    client,_,user=workspace
    body={**doc_body(),'file':{'file_name':'bad.png','mime_type':'image/png','content_base64':base64.b64encode(b'not png').decode()}}
    assert client.post('/product-documents',json=body).status_code==422
    user['roles']=['designer'];assert client.post('/product-documents',json=doc_body()).status_code==403

def test_attributes_batch_rolls_back_and_replays(workspace):
    client,_,_=workspace
    def entry(key,value,role):return {'key':key,'version':0,'sku_version':1,'value':value,'owner_role':role,'source_kind':'manual','source_ref':'Проверка упаковки','effective_on':date.today().isoformat(),'idempotency_key':str(uuid4())}
    a=entry('sale_pack_units',4,'marketplace_manager');b=entry('pallet_capacity_units',0,'logistician')
    r=client.put('/sku-attributes/sku/attributes',json={'items':[a,b]});assert r.status_code==422,r.text
    assert client.get('/sku-attributes/sku/attributes/sale_pack_units').json()['configured'] is False
    b['value']=100
    for _ in range(2):
        r=client.put('/sku-attributes/sku/attributes',json={'items':[a,b]});assert r.status_code==200,r.text
    assert client.get('/sku-attributes/sku/attributes/sale_pack_units').json()['version']==1

def test_content_workflow_reject_and_edit_resets_status(workspace):
    client,_,user=workspace
    body={'sku_id':'sku','channel':'Ozon','title':'Карточка продукта','description':'Содержательное описание товара','facts':{}}
    r=client.post('/content-cards',json=body);identity=r.json()['id']
    r=client.post('/content-cards/'+identity+'/workflow',json={'version':1,'action':'submit'});assert r.status_code==200,r.text
    v=r.json()['version']
    user['roles']=['designer']
    assert client.post('/content-cards/'+identity+'/workflow',json={'version':v,'action':'reject','reason':'Добавить фото'}).status_code==403
    user['roles']=['head']
    r=client.post('/content-cards/'+identity+'/workflow',json={'version':v,'action':'reject','reason':'Добавить фото'});assert r.status_code==200,r.text
    r=client.put('/content-cards/'+identity,json={**body,'version':r.json()['version'],'description':'Обновлённое описание товара'});assert r.status_code==200,r.text
    assert r.json()['status']=='draft'

def test_task_scope_paging_search_and_versioned_edit(workspace):
    client,engine,user=workspace
    with Session(engine) as db:
        db.add(Employee(id='me',tenant_id='one',name='Анна',roles=['buyer'],active=True,subject='head'))
        for i in range(4):db.add(Task(id=f't{i}',tenant_id='one',title=f'Проверка задачи {i}',role='buyer',source='manual',assignee_id='me' if i<2 else None,due_at=tasks_v2.now()+timedelta(days=1)))
        db.commit()
        result=tasks_v2.queue(db,user,scope='mine',limit=1)
        assert result['total']==2 and result['more'] and len(result['items'])==1 and sum(result['buckets'].values())==2
        assert tasks_v2.queue(db,user,q='Анна')['total']==2
    r=client.put('/v2/tasks/t0/details',json={'version':1,'title':'Уточнённая задача','priority':'high'});assert r.status_code==200,r.text
    assert client.put('/v2/tasks/t0/details',json={'version':1,'title':'Устаревшая задача','priority':'normal'}).status_code==409

def test_extended_template_create_update_partial_failure_and_replay(matrix_api):
    client,engine,user=matrix_api
    encoded=base64.b64encode(workbook_bytes()).decode()
    payload={'xlsx_base64':encoded,'sheet_name':'Товары','mapping':{key:label for key,label,example in COLUMNS if example},'links':[]}
    preview=client.post('/sku-matrix/preview',json=payload);assert preview.status_code==200,preview.text
    d=preview.json();assert not d['rows'][0]['defects'],d
    body={**payload,'source_sha256':d['source_sha256'],'catalog_hash':d['catalog_hash'],'idempotency_key':str(uuid4()),'selections':[{'row':2,'mode':'create','reason':'Тестовый шаблон товара'}]}
    result=client.post('/sku-matrix/apply',json=body);assert result.status_code==200,result.text
    assert result.json()['created']==1 and result.json()['failed']==0,result.text
    assert client.post('/sku-matrix/apply',json=body).json()['unchanged']
    from apps.api.food_models import FoodSpecification
    with Session(engine) as db:
        sku=db.scalar(select(SKU).where(SKU.code=='EXAMPLE-001'));identity=sku.id
        food=db.scalar(select(FoodSpecification).where(FoodSpecification.sku_id==identity));assert food.protein_g==0 and not food.facts_confirmed
    d=client.post('/sku-matrix/preview',json=payload).json();candidate=d['rows'][0]['candidates'][0]
    body={**payload,'source_sha256':d['source_sha256'],'catalog_hash':d['catalog_hash'],'idempotency_key':str(uuid4()),'selections':[{'row':2,'mode':'update','sku_id':identity,'sku_version':candidate['sku_version'],'reason':'Повторная сверка данных'}]}
    result=client.post('/sku-matrix/apply',json=body);assert result.status_code==200,result.text
    assert result.json()['updated']==1 and result.json()['failed']==0,result.text


def test_partial_import_keeps_good_rows_and_reports_bad_rows(matrix_api):
    from io import BytesIO
    from zipfile import ZipFile, ZIP_DEFLATED
    import re
    client,engine,user=matrix_api
    original=workbook_bytes()
    with ZipFile(BytesIO(original)) as archive: parts={n:archive.read(n) for n in archive.namelist()}
    name='xl/worksheets/sheet1.xml';sheet=parts[name].decode();source=re.search(r'<row r="2">.*?</row>',sheet).group()
    extra=re.sub(r'r="([A-Z]+)2"',r'r="\g<1>3"',source.replace('<row r="2">','<row r="3">')).replace('EXAMPLE-001','EXAMPLE-002').replace('<t>60</t>','<t>ошибка</t>')
    parts[name]=sheet.replace('</sheetData>',extra+'</sheetData>').encode()
    output=BytesIO()
    with ZipFile(output,'w',ZIP_DEFLATED) as archive:
        for n,value in parts.items():archive.writestr(n,value)
    payload={'xlsx_base64':base64.b64encode(output.getvalue()).decode(),'sheet_name':'Товары','mapping':{k:l for k,l,v in COLUMNS if v},'links':[]}
    r=client.post('/sku-matrix/preview',json=payload);assert r.status_code==200,r.text
    report=r.json();body={**payload,'source_sha256':report['source_sha256'],'catalog_hash':report['catalog_hash'],'idempotency_key':str(uuid4()),'selections':[{'row':n,'mode':'create','reason':'Проверка частичного импорта'} for n in (2,3)]}
    r=client.post('/sku-matrix/apply',json=body);assert r.status_code==200,r.text
    assert r.json()['created']==1 and r.json()['failed']==1,r.text
    assert r.json()['rows'][1]['row']==3 and r.json()['rows'][1]['status']=='error'
    with Session(engine) as db:assert db.scalar(select(SKU).where(SKU.code=='EXAMPLE-001')) and db.scalar(select(SKU).where(SKU.code=='EXAMPLE-002')) is None


def test_food_confirmation_requires_complete_source(workspace):
    client,_,_=workspace
    r=client.put('/food-specs/sku',json={'version':0,'ingredients':'Яблоки','facts_confirmed':True})
    assert r.status_code==422
    r=client.put('/food-specs/sku',json={'version':0,'ingredients':'Яблоки','facts_confirmed':False})
    assert r.status_code==200


def test_duplicate_document_number_returns_actionable_conflict(workspace):
    client,_,_=workspace
    body=doc_body();assert client.post('/product-documents',json=body).status_code==201
    assert client.post('/product-documents',json={**body,'request_id':str(uuid4())}).status_code==409
    assert client.post('/product-documents',json={**body,'request_id':str(uuid4()),'file_ref':'/api/attachments/foreign/download'}).status_code==422


def test_content_images_are_owned_and_reset_approval(workspace):
    from apps.api.workspace_models import ContentCard, DesignAsset
    client,engine,user=workspace
    with Session(engine) as db:
        db.add(ContentCard(id='card',tenant_id='one',sku_id='sku',channel='WB',title='Контент товара',description='Полное описание',facts={},status='approved',approved_by='head'))
        for identity,tenant,sku in [('image','one','sku'),('foreign-image','two','foreign'),('wrong-sku','one','foreign')]:
            db.add(DesignAsset(id=identity,tenant_id=tenant,sku_id=sku,name='Фото товара',rights='Тестовое изображение',kind='source',data=b'png',width=100,height=100,sha256=identity,creator='head'))
        db.commit()
    assert client.post('/content-cards/card/images',json={'version':1,'asset_id':'foreign-image'}).status_code==404
    assert client.post('/content-cards/card/images',json={'version':1,'asset_id':'wrong-sku'}).status_code==422
    r=client.post('/content-cards/card/images',json={'version':1,'asset_id':'image'});assert r.status_code==201,r.text
    assert r.json()['status']=='draft' and r.json()['version']==2
    again=client.post('/content-cards/card/images',json={'version':2,'asset_id':'image'});assert again.json()['id']==r.json()['id']
    with Session(engine) as db:assert db.get(ContentCard,'card').approved_by is None


def test_idea_creation_is_idempotent(workspace):
    client,_,_=workspace
    body={'title':'Новая идея продукта','concept':'Продукт для проверки создания','price':'200','cost':'60','request_id':str(uuid4())}
    first=client.post('/ideas',json=body);assert first.status_code==201,first.text
    second=client.post('/ideas',json=body);assert second.json()['id']==first.json()['id']
    assert client.post('/ideas',json={**body,'price':'300'}).status_code==409


def test_content_can_be_approved_after_submission_on_business_day(workspace, monkeypatch):
    from apps.api.services import recurring_v2
    client,_,_=workspace
    business_day=date(2026,10,17)
    monkeypatch.setattr(recurring_v2,'today',lambda:business_day)
    body={**doc_body(),'valid_from':business_day.isoformat(),'valid_until':(business_day+timedelta(days=365)).isoformat()}
    assert client.post('/product-documents',json=body).status_code==201
    r=client.post('/content-cards',json={'sku_id':'sku','channel':'Ozon','title':'Карточка продукта','description':'Подробное описание товара','facts':{}})
    identity=r.json()['id']
    r=client.post('/content-cards/'+identity+'/workflow',json={'version':1,'action':'submit'});assert r.status_code==200,r.text
    r=client.post('/content-cards/'+identity+'/approve',json={'version':r.json()['version']});assert r.status_code==200,r.text
    assert r.json()['status']=='approved'


def test_document_body_budget_is_separate_from_normal_requests():
    import asyncio
    from types import SimpleNamespace
    from apps.api.services.request_body_limit import RequestBodyLimitMiddleware
    called=[];sent=[]
    async def downstream(scope,receive,send):called.append((await receive())['body'])
    async def send(message):sent.append(message)
    async def receive():return {'type':'http.request','body':b'x'*2048,'more_body':False}
    state=SimpleNamespace(request_body_limit=1024,document_upload_body_limit=4096)
    base={'type':'http','headers':[(b'content-length',b'2048')],'method':'POST','app':SimpleNamespace(state=state)}
    asyncio.run(RequestBodyLimitMiddleware(downstream)({**base,'path':'/product-documents'},receive,send))
    assert called==[b'x'*2048] and not sent
    called.clear()
    asyncio.run(RequestBodyLimitMiddleware(downstream)({**base,'path':'/tasks'},receive,send))
    assert not called and sent[0]['status']==413
