"""P22 acceptance: isolated SQLite and fake providers; outbound sockets denied."""
import base64
from decimal import Decimal
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_platform_ops import client as ops_client, offline  # noqa: F401
from apps.api.domains.platform_v3 import files_research, team, tasks
from apps.api.domains import packaging_ai
from apps.api.models import Audit, Task, SKU, Approval, now
from apps.api.workspace_models import Employee
from apps.api.services import discovery, codex_runner
from apps.api.attachment_models import Attachment
from test_crm_design import png

@pytest.fixture
def client(ops_client):
    for router in (files_research.router, team.router, tasks.router):
        ops_client.app.include_router(router, prefix='/v3')
    yield ops_client


def seed(client):
    with Session(client.app.state.engine) as db:
        db.add_all([Employee(id='head',tenant_id='test',subject='owner',name='Руководитель',roles=['head','admin']),
            Employee(id='manager',tenant_id='test',subject='manager',name='Менеджер',roles=['marketplace_manager']),
            Employee(id='designer',tenant_id='test',subject='designer',name='Дизайнер',roles=['designer']),
            SKU(id='sku',tenant_id='test',code='P22-1',name='Гранола',category='Завтраки',stock=0,price=200,cost=50),
            Task(id='task',tenant_id='test',title='Проверить макет',role='marketplace_manager',due_at=now()),
            Task(id='hidden',tenant_id='test',title='Личная задача дизайнера',role='designer',due_at=now()),
            Task(id='foreign',tenant_id='other',title='Чужая задача',role='head',due_at=now()),
            Approval(id='approval',tenant_id='test',title='Макет',requester='owner',requester_roles=['head'],template_id='template',route=['head'],object_type='proposal')])
        db.commit()


def as_user(client, role, identity=None, tenant='test'):
    client.app.state.user={'id':identity or {'head':'owner','admin':'owner'}.get(role,role),'roles':[role],'tenant_id':tenant,'demo':False}


def body(version=1, text=b'P22 file'):
    return {'object_version':version,'file_name':'Протокол.txt','mime_type':'text/plain','content_base64':base64.b64encode(text).decode()}


def test_task_files_shared_acl_cas_delete_integrity_and_audit(client):
    seed(client);path='/v3/files/task/task'
    initial=client.get(path);assert initial.status_code==200,initial.text
    assert initial.json()['attachments']==[] and initial.json()['max_bytes']==5*1024*1024
    r=client.post(path,json=body());assert r.status_code==201,r.text
    file=r.json()['attachment'];download='/v3/files/'+file['id']+'/download'
    assert client.post(path,json=body()).status_code==409
    assert client.post(path,json=body(2)).json()['duplicate']
    as_user(client,'marketplace_manager','manager')
    listing=client.get(path);assert listing.status_code==200 and listing.json()['attachments'][0]['id']==file['id']
    assert not listing.json()['attachments'][0]['can_delete']
    assert client.get(download).content==b'P22 file'
    assert client.request('DELETE','/v3/files/'+file['id'],json={'object_version':2}).status_code==403
    assert client.get('/v3/files/task/hidden').status_code==404
    assert client.get('/v3/files/task/foreign').status_code==404
    as_user(client,'designer')
    assert client.get(path).status_code==404 and client.get(download).status_code==404
    as_user(client,'head')
    with Session(client.app.state.engine) as db:
        row=db.get(Attachment,file['id']);row.data=b'bad';db.commit()
    assert client.get(download).status_code==409
    assert client.request('DELETE','/v3/files/'+file['id'],json={'object_version':1}).status_code==409
    assert client.request('DELETE','/v3/files/'+file['id'],json={'object_version':2}).status_code==200
    assert client.get(download).status_code==404
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action=='attachment.deleted'))==1
        assert db.get(Task,'task').version==3
    client.app.state.user=None
    assert client.get(path).status_code==401 and client.get(download).status_code==401


def test_invalid_file_and_audit_failure_rollback(client,monkeypatch):
    seed(client);path='/v3/files/task/task'
    assert client.post(path,json={**body(),'mime_type':'image/png','file_name':'fake.png'}).status_code==422
    assert client.post(path,json={**body(),'file_name':'../file.txt'}).status_code==422
    def fail(*_):raise RuntimeError('audit failed')
    monkeypatch.setattr('apps.api.domains.attachments.log',fail)
    with pytest.raises(RuntimeError):client.post(path,json=body())
    assert client.get(path).json()['object_version']==1 and client.get(path).json()['attachments']==[]


def test_chat_files_only_members_message_delete_hides_evidence(client):
    seed(client)
    chat=client.post('/v3/team/chats',json={'title':'Рабочая группа P22','member_ids':['manager'],'request_key':str(uuid4())})
    assert chat.status_code==201,chat.text
    identity=chat.json()['data']['id'];path='/v3/team/chats/'+identity
    upload=client.post(path+'/files',json={**{k:v for k,v in body().items() if k!='object_version'},'request_key':str(uuid4())})
    assert upload.status_code==201,upload.text
    file=upload.json();url=path+'/files/'+file['id']
    as_user(client,'marketplace_manager','manager')
    assert client.get(url).status_code==404  # staged files are private to uploader
    as_user(client,'head')
    sent=client.post(path+'/messages',json={'text':'Посмотрите файл','file_ids':[file['id']],'request_key':str(uuid4())})
    assert sent.status_code==201,sent.text
    message=sent.json()['data']
    as_user(client,'marketplace_manager','manager')
    assert client.get(url).content==b'P22 file'
    assert client.get(path+'/messages').json()['data']['items'][0]['files'][0]['id']==file['id']
    assert client.patch(path+'/messages/'+message['id'],json={'version':1,'action':'delete'}).status_code==403
    as_user(client,'designer')
    assert client.get(url).status_code==404
    as_user(client,'head')
    assert client.patch(path+'/messages/'+message['id'],json={'version':1,'action':'delete'}).status_code==200
    as_user(client,'marketplace_manager','manager')
    assert client.get(url).status_code==404
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(Audit).where(Audit.action=='chat.file_uploaded'))


def test_approval_comment_files_author_and_parent_visibility(client):
    seed(client);path='/v3/team/discussions/approval/approval'
    msg=client.post(path,json={'text':'Эскиз для согласования','request_id':str(uuid4())})
    assert msg.status_code==201,msg.text
    mid=msg.json()['data']['id'];files='/v3/files/discussion_message/'+mid
    upload=client.post(files,json=body());assert upload.status_code==201,upload.text
    download='/v3/files/'+upload.json()['attachment']['id']+'/download'
    as_user(client,'head','second-head')
    assert client.get(files).status_code==200 and not client.get(files).json()['can_upload']
    assert client.get(download).status_code==200
    assert client.post(files,json=body(2,b'new')).status_code==403
    as_user(client,'marketplace_manager','manager')
    assert client.get(files).status_code in (403,404) and client.get(download).status_code in (403,404)


class MockDiscovery:
    estimated_cost=Decimal(0)
    def __init__(self,*_):pass
    def close(self):pass
    def search(self,brief):return [{'url':'https://example.com/granola','title':'Гранола в стакане','excerpt':'Гранола в стакане — новая порционная упаковка для завтрака.','kind':'ai_web_search'}]
    def extract(self,brief,sources):return [{'name':sources[0]['title'],'source_url':sources[0]['url'],'summary':sources[0]['excerpt'],'facts':[],'unknowns':['Цена требует проверки']}]


def test_discovery_mock_to_assessment_to_idea_and_saved_query(client,monkeypatch):
    seed(client);base='/v3/new-products/discovery'
    monkeypatch.setattr(discovery,'configuration',lambda *_:(True,{}))
    r=client.put(base+'/settings',json={'version':0,'enabled':True,'monthly_runs':10,'monthly_budget':'100','run_reserve':'1'})
    assert r.status_code==200,r.text
    body={'request_key':str(uuid4()),'brief':{'mode':'opportunities','query':'Ниши порционных завтраков'}}
    r=client.post(base+'/searches',json=body);assert r.status_code==201,r.text
    search=r.json();assert search['status']=='queued'
    assert client.post(base+'/searches',json=body).json()['id']==search['id']
    assert client.post(base+'/searches',json={**body,'brief':{**body['brief'],'query':'Другая ниша'}}).status_code==409
    assert discovery.tick(client.app.state.engine,MockDiscovery)['processed']==1
    r=client.get(base+'/searches/'+search['id']);assert r.status_code==200,r.text
    assert r.json()['status']=='completed' and r.json()['sources'][0]['kind']=='ai_web_search'
    c=r.json()['candidates'][0];cp=base+'/candidates/'+c['id']
    inputs={'channel':'wb','unit':'пачка 100 г','price':'200.00','cost':'50.00','fees_pct':'20','source_ref':'КП и оценка команды'}
    preview=client.post(cp+'/assessment-preview',json={'inputs':inputs});assert preview.status_code==200,preview.text
    saved=client.post(cp+'/assessments',json={'version':c['version'],'inputs':inputs,'preview_hash':preview.json()['preview_hash'],'request_key':str(uuid4())})
    assert saved.status_code==201 or saved.status_code==200,saved.text
    idea=client.post(cp+'/idea',json={'version':saved.json()['version'],'assessment_id':saved.json()['id'],'title':c['name'],'concept':'Порционный завтрак по результатам исследования'})
    assert idea.status_code==200,idea.text
    assert client.get(base+'/searches/'+search['id']).json()['candidates'][0]['idea_id']==idea.json()['idea_id']
    saved_query=client.post(base+'/saved',json={**body,'title':'Порционные завтраки','weekly':False});assert saved_query.status_code==201,saved_query.text
    sq=saved_query.json();toggle=client.patch(base+'/saved/'+sq['id'],json={'version':sq['version'],'weekly':True});assert toggle.status_code==200,toggle.text
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(Audit).where(Audit.action=='discovery.saved_configured'))
    as_user(client,'designer')
    assert client.get(base).status_code==403 and client.post(base+'/searches',json=body).status_code==403
    as_user(client,'head',tenant='other')
    assert client.get(base+'/searches/'+search['id']).status_code==404


def test_packaging_codex_mock_variants_approval_and_zip(client,monkeypatch,tmp_path):
    seed(client);as_user(client,'admin')
    monkeypatch.setenv('PACKAGING_CODEX_DIR',str(tmp_path/'codex'))
    monkeypatch.setenv('PACKAGING_CODEX_TENANT_ID','test')
    monkeypatch.setenv('PACKAGING_CODEX_AUTORUN','true')
    monkeypatch.setattr(codex_runner,'enabled',lambda:True)
    calls=[];monkeypatch.setattr(codex_runner,'start',lambda *args:calls.append(args))
    body={'sku_id':'sku','sku_version':1,'request_id':str(uuid4()),'packaging':'box','instructions':'Показать порционную упаковку','variants':1}
    brief=client.post('/v3/packaging/ai/brief',json={k:v for k,v in body.items() if k!='request_id'})
    assert brief.status_code==200,brief.text
    r=client.post('/v3/packaging/ai/codex/requests',json=body);assert r.status_code==201,r.text
    assert r.json()['status']=='waiting_for_codex' and len(calls)==1
    with Session(client.app.state.engine) as db:
        packaging_ai.codex_complete(__import__('uuid').UUID(body['request_id']),packaging_ai.CodexResult(images=[png(1200,1500)]),client.app.state.user,db)
    status=client.get('/v3/packaging/ai/codex/requests/'+body['request_id']);assert status.status_code==200,status.text
    project=status.json()['projects'][0];pid=project['id']
    for version,action in [(1,'submit'),(2,'approve')]:
        r=client.patch('/v3/packaging/design/projects/'+pid,json={'version':version,'action':action,'comment':'Проверено по заданию'})
        assert r.status_code==200,r.text
    package=client.get('/v3/packaging/ai/projects/'+pid+'/package');assert package.status_code==200,package.text
    with ZipFile(BytesIO(package.content)) as archive:
        assert set(archive.namelist())=={'design.png','brief.txt','manifest.json','README.txt'}
        assert b'"print_ready": false' in archive.read('manifest.json')
    as_user(client,'designer')
    assert client.get('/v3/packaging/source/sku').status_code==200
    assert client.post('/v3/packaging/ai/codex/requests',json=body).status_code==403  # core Codex ACL retained
    as_user(client,'head',tenant='other')
    assert client.get('/v3/packaging/ai/projects/'+pid+'/package').status_code==404


@pytest.mark.parametrize('path',[
    '/v3/packaging/labels','/v3/packaging/ai/status','/v3/packaging/ai/history?sku_id=sku',
    '/v3/new-products/discovery','/v3/new-products/radar','/v3/new-products/competition'])
def test_reads_empty_normal_and_auth(client,path):
    if 'sku_id=' not in path: assert client.get(path).status_code==200
    seed(client);r=client.get(path);assert r.status_code==200,r.text
    assert r.headers['cache-control']=='no-store'
    client.app.state.user=None
    assert client.get(path).status_code==401


def test_label_draft_svg_source_versions_and_roles(client):
    seed(client)
    source=client.get('/v3/packaging/source/sku');assert source.status_code==200,source.text
    body={'sku_id':'sku','sku_version':1,'food_version':0,'title':'Этикетка гранолы','width_mm':200,'height_mm':300}
    r=client.post('/v3/packaging/labels',json=body);assert r.status_code==201,r.text
    label=r.json();identity=label['id']
    assert client.get('/v3/packaging/labels').json()[0]['id']==identity
    svg=client.get('/v3/packaging/labels/'+identity+'/svg');assert svg.status_code==200 and b'<svg' in svg.content
    assert client.get('/v3/packaging/labels/'+identity+'/svg?approved=true').status_code==409
    as_user(client,'designer')
    assert client.post('/v3/packaging/labels/'+identity+'/approve',json={'version':1}).status_code==403
    as_user(client,'head')
    assert client.post('/v3/packaging/labels/'+identity+'/approve',json={'version':1}).status_code==422
    r=client.put('/v3/packaging/labels/'+identity,json={**body,'version':1,'title':'Обновлённая этикетка'})
    assert r.status_code==200 and r.json()['version']==2
    with Session(client.app.state.engine) as db:
        db.get(SKU,'sku').version=2;db.commit()
    assert client.get('/v3/packaging/labels/'+identity+'/svg').status_code==409
    assert client.post('/v3/packaging/labels',json=body).status_code==409
    assert client.get('/v3/packaging/source/absent').status_code==404


def test_competitor_watch_manual_observation_and_history_without_fetch(client):
    from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer
    seed(client)
    with Session(client.app.state.engine) as db:
        db.add(MarketplaceAccount(id='account',tenant_id='test',provider='wb',account_key='primary',label='WB',secret_ref='not-a-secret'))
        db.add(MarketplaceOffer(id='offer',tenant_id='test',account_id='account',external_sku='123',name='Гранола',sku_id='sku',unit_factor=1))
        db.commit()
    base='/v3/new-products/competition'
    r=client.post(base+'/watches',json={'offer_id':'offer','provider':'wb','seller':'Конкурент','url':'https://www.wildberries.ru/catalog/123/detail.aspx','region':'Москва','unit':'kg','own_quantity':'1','rival_quantity':'0.5'})
    assert r.status_code==201,r.text
    watch=r.json();path=base+'/watches/'+watch['id']
    observed={'request_key':str(uuid4()),'observed_at':now().isoformat(),'price':'150.00','note':'Ручная сверка'}
    r=client.post(path+'/observations',json=observed);assert r.status_code==201,r.text
    assert client.post(path+'/observations',json=observed).json()['id']==r.json()['id']
    assert client.get(path+'/history').json()['items'][0]['price']=='150.00'
    assert client.get(base).json()['items'][0]['watches'][0]['id']==watch['id']
    assert client.patch(path,json={'version':watch['version'],'enabled':False}).status_code==200
    assert client.patch(path,json={'version':watch['version'],'enabled':True}).status_code==409
    as_user(client,'viewer')
    assert client.get(base).status_code==200
    assert client.patch(path,json={'version':2,'enabled':True}).status_code==403
    as_user(client,'head',tenant='other')
    assert client.get(path+'/history').status_code==404


def test_every_exposed_operation_requires_authentication(client):
    client.app.state.user=None
    for route in files_research.router.routes:
        path='/v3'+route.path
        import re
        path=re.sub(r'\{[^}]+\}','absent',path)
        for method in route.methods:
            response=client.request(method,path,json={} if method in {'POST','PUT','PATCH','DELETE'} else None)
            assert response.status_code==401,(method,path,response.status_code,response.text)
