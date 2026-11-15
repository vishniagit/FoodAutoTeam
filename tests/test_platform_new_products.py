"""P13a offline facade contracts. SQLite only; every outbound socket is denied."""
import asyncio
from datetime import date, timedelta
from uuid import uuid4
from sqlalchemy import select, func
from sqlalchemy.orm import Session, sessionmaker
import pytest
from test_platform_ops import client as ops_client, offline  # noqa: F401
from apps.api.domains.platform_v3 import new_products
from apps.api.models import Audit, SKU
from apps.api.workspace_models import Idea, Employee, Supplier
from apps.api.discovery_models import DevelopmentDossier
from apps.api.services import platform_new_products as view, ai_jobs
from apps.api.ai_job_models import AIJob
from apps.api.ai_models import AIRouteConfig
from scripts.migration_templates.sku_launch import install

BASE='/v3/new-products'

@pytest.fixture
def client(ops_client):
    ops_client.app.include_router(new_products.router,prefix='/v3')
    yield ops_client


def seed(client):
    with Session(client.app.state.engine) as db:
        db.add_all([Employee(tenant_id='test',subject='owner',name='Автор',roles=['head']),
            Employee(tenant_id='test',subject='colleague',name='Коллега',roles=['head']),
            SKU(id='sku',tenant_id='test',code='P13-1',name='Гранола тестовая',category='Еда',stock=0,price=100,cost=30),
            Supplier(id='supplier',tenant_id='test',name='Производитель',country='Россия',language='Русский',moq=1,pack_size=1,lead_days=10),
            Idea(id='foreign',tenant_id='other',title='Чужая идея',concept='Секрет',price=100,cost=20,fees_pct=30,min_margin_pct=20,components={})])
        db.commit()


def create(client):
    response=client.post(BASE+'/ideas',json={'title':'Гранола с ягодами','concept':'Новая линейка гранолы','price':'200.00','cost':'50.00','request_id':str(uuid4())})
    assert response.status_code==201,response.text
    return response.json()['data']


def dossier(client):
    response=client.post(BASE+'/dossiers',json={'title':'Гранола в разработке','owner':'Руководитель','request_key':str(uuid4()),'specification':'Состав, требования к упаковке и приёмке','sku_id':'sku','supplier_id':'supplier'})
    assert response.status_code==201,response.text
    return response.json()['data']

@pytest.mark.parametrize('path',['','/research','/options','/workbench?resource=samples','/workbench?resource=rfqs','/workbench?resource=quotes','/workbench?resource=suppliers','/workbench?resource=readiness'])
def test_read_empty_normal_rights_and_unauthenticated(client,path):
    response=client.get(BASE+path)
    assert response.status_code==200,response.text
    assert response.headers['cache-control']=='no-store'
    if not path: assert response.json()['total']==0 and response.json()['reason'].startswith('нет данных')
    seed(client); create(client); dossier(client)
    response=client.get(BASE+path);assert response.status_code==200,response.text
    assert 'Чужая идея' not in response.text
    for role in ['head','product_manager','analyst','marketplace_manager','designer','viewer','buyer','admin']:
        client.app.state.user['roles']=[role]
        assert client.get(BASE+path).status_code==(200 if role in ['head','product_manager','admin'] or (role=='analyst' and 'resource=' not in path or role=='analyst' and 'resource=readiness' in path) else 403)
    client.app.state.user=None
    assert client.get(BASE+path).status_code==401


def test_idea_transition_history_conflict_and_tenant(client):
    seed(client);idea=create(client);identity=idea['id']
    assert client.get(BASE+'/idea/foreign').status_code==404
    assert client.get(BASE+'/idea/absent').status_code==404
    body={'version':1,'action':'submit','reason':'На комитет'}
    r=client.patch(BASE+'/ideas/'+identity,json=body);assert r.status_code==200,r.text
    assert r.json()['data']['status']=='committee'
    assert client.patch(BASE+'/ideas/'+identity,json=body).status_code in (409,422)
    detail=client.get(BASE+'/idea/'+identity);assert detail.status_code==200,detail.text
    assert detail.json()['history'][0]['action']=='submit'
    with Session(client.app.state.engine) as db:
        assert view.pending(db,client.app.state.user)['count']==1
        assert db.scalar(select(Audit).where(Audit.action=='idea.decision')).detail['id']==identity
    client.app.state.user['roles']=['product_manager']
    assert client.patch(BASE+'/ideas/'+identity,json={'version':2,'action':'approve','reason':'Есть основания'}).status_code==403
    client.app.state.user['roles']=['head']
    assert client.patch(BASE+'/ideas/'+identity,json={'version':2,'action':'reject','reason':''}).status_code==422
    assert client.patch(BASE+'/ideas/'+identity,json={'version':2,'action':'approve','reason':'Есть основания'}).status_code==200


def test_dossier_rules_audit_and_checklist(client):
    seed(client);row=dossier(client);identity=row['id']
    detail=client.get(BASE+'/dossier/'+identity);assert detail.status_code==200,detail.text
    checks={r['key']:r for r in detail.json()['checks']}
    assert checks['content']['href']=='/factory?sku=sku'
    assert checks['lots']['ok'] is None
    assert checks['packaging']['ok'] is False
    r=client.post(BASE+'/dossiers/'+identity+'/actions',json={'version':1,'action':'advance','note':'Производитель выбран'})
    assert r.status_code==200,r.text
    assert r.json()['data']['stage']=='manufacturer'
    assert client.get(BASE+'/dossier/'+identity).json()['history'][-1]['action']=='advanced'
    assert client.post(BASE+'/dossiers/'+identity+'/actions',json={'version':1,'action':'advance','note':'Устаревшая версия'}).status_code==409
    r=client.post(BASE+'/dossiers/'+identity+'/actions',json={'version':2,'action':'advance','note':'Товар выбран'})
    assert r.status_code==200,r.text
    r=client.post(BASE+'/dossiers/'+identity+'/actions',json={'version':3,'action':'advance','note':'Нет принятого образца'})
    assert r.status_code==422 and 'образец' in r.text
    with Session(client.app.state.engine) as db:
        assert db.get(DevelopmentDossier,identity).version==3
        assert len(list(db.scalars(select(Audit).where(Audit.action=='development.advance'))))==2


def test_filters_pagination_and_missing_score(client):
    seed(client); create(client);dossier(client)
    page=client.get(BASE+'?limit=1').json();assert page['has_more'] and page['total']==2
    assert client.get(BASE+'?offset=1&limit=1').json()['items'][0]['id']!=page['items'][0]['id']
    assert client.get(BASE+'?q=%25').json()['total']==0
    assert client.get(BASE+'?stage=bogus').status_code==422
    assert client.get(BASE+'?limit=101').status_code==422
    radar=client.get(BASE+'/research').json()['radar'][0]
    assert radar['score'] is None and not radar['complete']
    client.app.state.user['roles']=['analyst']
    assert client.get(BASE+'/options').json()['data']['suppliers']==[]


def test_samples_and_quotes_rfq_lifecycle(client):
    seed(client);d=dossier(client);identity=d['id'];future=str(date.today()+timedelta(days=7))
    r=client.post(BASE+'/samples',json={'supplier_id':'supplier','sku_id':'sku','request_key':str(uuid4()),'quantity':1,'due_on':future,'criteria':['Вкус','Упаковка']})
    assert r.status_code==201,r.text
    sample=r.json()['data']; sid=sample['id']
    assert client.patch(BASE+'/samples/absent/progress',json={'version':1,'action':'shipped','tracking':'Трек'}).status_code==404
    for version,action in [(1,'shipped'),(2,'received')]:
        r=client.patch(BASE+'/samples/'+sid+'/progress',json={'version':version,'action':action,'tracking':'Трек 123'});assert r.status_code==200,r.text
    r=client.post(BASE+'/samples/'+sid+'/evaluation',json={'version':3,'reason':'Подходит по ТЗ','scores':[{'criterion':c,'score':4,'comment':'Соответствует ТЗ'} for c in ['Вкус','Упаковка']]});assert r.status_code==200,r.text
    r=client.post(BASE+'/samples/'+sid+'/decision',json={'version':4,'action':'accepted','reason':'Принимаем для запуска'});assert r.status_code==200,r.text
    r=client.post(BASE+'/quotes',json={'supplier_id':'supplier','sku_id':'sku','quantity':100,'unit_price':'50.01','rate_date':str(date.today()),'source':'Письмо производителя'});assert r.status_code==201,r.text
    rfq=client.post(BASE+'/rfqs',json={'supplier_id':'supplier','sku_id':'sku','supplier_version':1,'sku_version':1,'quantity':100,'deadline_at':future+'T18:00:00Z','conditions':'Упаковка по ТЗ','conditions_source':'ТЗ руководителя','idempotency_key':str(uuid4())})
    assert rfq.status_code==201,rfq.text
    rid=rfq.json()['data']['request']['id']
    from apps.api.models import now
    r=client.post(BASE+'/rfqs/'+rid+'/events',json={'version':1,'kind':'outgoing','occurred_at':now().isoformat(),'source':'Исходящее письмо','note':'Отправлено сотрудником','idempotency_key':str(uuid4())});assert r.status_code==200,r.text
    data=client.get(BASE+'/dossier/'+identity).json()
    assert data['samples'][0]['status']=='accepted' and len(data['quotes'])==1 and data['rfqs'][0]['status']=='waiting'


def test_internal_sku_launch_and_readiness(client):
    seed(client);idea=create(client);identity=idea['id']
    for version,action in [(1,'submit'),(2,'approve')]:assert client.patch(BASE+'/ideas/'+identity,json={'version':version,'action':action,'reason':'Решение команды'}).status_code==200
    body={'idea_id':identity,'idea_version':3,'product':{'code':'NP-NEW','name':'Новая гранола','category':'Еда','price':'200.01','cost':'50.12','stock':0},'source_note':'Бриф команды','price_source_ref':'Расчёт цены','cost_source_ref':'КП производителя','idempotency_key':str(uuid4())}
    r=client.post(BASE+'/launches',json=body);assert r.status_code==201,r.text
    launch=r.json()['data']['id']
    for version,action in [(1,'approve'),(2,'create_draft')]:
        r=client.post(BASE+'/launches/'+launch+'/actions',json={'version':version,'action':action,'reason':'Решение команды','idempotency_key':str(uuid4())});assert r.status_code==200,r.text
    data=client.get(BASE+'/idea/'+identity).json()
    assert data['item']['sku_id'] and data['checks']
    with Session(client.app.state.engine) as db:
        sku=db.get(SKU,data['item']['sku_id']);assert sku.status=='draft' and str(sku.price)=='200.01'

@pytest.mark.parametrize('method,path,body',[
 ('post','/ideas',{'title':'Идея','concept':'Описание','price':10,'cost':1}),
 ('patch','/ideas/no',{'version':1,'action':'submit'}),
 ('post','/dossiers',{'title':'Досье','owner':'Автор','request_key':'key-123456'}),
 ('put','/dossiers/no',{'version':1,'title':'Досье','owner':'Автор'}),
 ('post','/dossiers/no/actions',{'version':1,'action':'advance','note':'Основание'}),
 ('post','/dossiers/no/production-basis',{'version':1,'kind':'packaging','mode':'manual','context_hash':'a'*64,'request_key':str(uuid4()),'source_note':'Сверено'}),
 ('post','/dossiers/no/milestones',{'version':1,'kind':'batch','source_note':'Партия готова'}),
 ('post','/samples',{'supplier_id':'s','sku_id':'s','quantity':1,'request_key':'key-123456','due_on':'2027-01-01','criteria':['Вкус']}),
 ('patch','/samples/no/progress',{'version':1,'action':'received'}),
 ('post','/samples/no/evaluation',{'version':1,'reason':'Оценено','scores':[{'criterion':'Вкус','score':4,'comment':'Хороший вкус'}]}),
 ('post','/samples/no/decision',{'version':1,'action':'accepted','reason':'Оценено'}),
 ('post','/quotes',{'supplier_id':'s','sku_id':'s','quantity':1,'unit_price':1,'rate_date':'2026-11-15','source':'Письмо'}),
 ('post','/rfqs',{'supplier_id':'s','sku_id':'s','supplier_version':1,'sku_version':1,'quantity':1,'deadline_at':'2027-01-01T18:00:00Z','conditions':'Условия','conditions_source':'Письмо','idempotency_key':'key'}),
 ('post','/rfqs/no/events',{'version':1,'kind':'outgoing','occurred_at':'2026-11-15T00:00:00Z','source':'Письмо','note':'Письмо','idempotency_key':'key'}),
 ('post','/launches',{'idea_id':'i','idea_version':1,'product':{'code':'XX','name':'Продукт','category':'Еда','price':'10','cost':'1'},'source_note':'Бриф','price_source_ref':'Письмо','cost_source_ref':'Письмо','idempotency_key':str(uuid4())}),
 ('post','/launches/no/actions',{'version':1,'action':'approve','reason':'Одобрено','idempotency_key':str(uuid4())}),
 ('post','/ideas/no/research',{'request_key':str(uuid4())}),
 ('get','/research/jobs/no',None), ('get','/idea/no',None), ('get','/dossier/no',None),
])
def test_every_endpoint_rights_and_missing_object(client,method,path,body):
    client.app.state.user['roles']=['designer']
    r=client.request(method,BASE+path,json=body);assert r.status_code==403,r.text
    client.app.state.user=None
    assert client.request(method,BASE+path,json=body).status_code==401


def test_personal_research_disabled_stale_and_private(client,monkeypatch):
    seed(client);idea=create(client);identity=idea['id'];body={'request_key':str(uuid4())}
    assert client.post(BASE+'/ideas/'+identity+'/research',json=body).status_code==409
    with Session(client.app.state.engine) as db:
        db.add(AIRouteConfig(tenant_id='test',task_code='idea_research',data_class='internal',provider='codex',model='mock',region='foreign',enabled=True));db.commit()
    r=client.post(BASE+'/ideas/'+identity+'/research',json=body);assert r.status_code==202,r.text
    job=r.json()['id'];assert client.get(BASE+'/research/jobs/'+job).status_code==200
    assert client.post(BASE+'/ideas/'+identity+'/research',json=body).json()['id']==job
    client.app.state.user['id']='colleague'
    assert client.get(BASE+'/research/jobs/'+job).status_code==404
    client.app.state.user['id']='owner'
    assert client.patch(BASE+'/ideas/'+identity,json={'version':1,'action':'submit','reason':'Комитет'}).status_code==200
    assert client.get(BASE+'/research/jobs/'+job).status_code==409


def test_codex_mock_research_worker_and_revocation(client,monkeypatch):
    import json
    from apps.api.connectors import codex_cli
    from apps.api.services.ai_codex import CodexProvider
    seed(client); idea=create(client)
    with Session(client.app.state.engine) as db:
        db.add(AIRouteConfig(tenant_id='test',task_code='idea_research',data_class='internal',provider='codex',model='default',region='foreign',enabled=True));db.commit()
    monkeypatch.setattr(codex_cli,'binary',lambda:'/bin/true')
    prompts=[]
    async def complete(prompt,**kwargs):
        prompts.append(prompt)
        return json.dumps({'summary':'Рыночные сведения требуют подтверждения','risks':['Спрос не подтверждён'],'next_steps':['Проверить источники'],'missing':['Данные о конкурентах']},ensure_ascii=False),{'input_tokens':10,'output_tokens':10}
    monkeypatch.setattr(codex_cli,'complete',complete)
    r=client.post(BASE+'/ideas/'+idea['id']+'/research',json={'request_key':str(uuid4())});assert r.status_code==202,r.text
    sessions=sessionmaker(bind=client.app.state.engine)
    with sessions() as db: job=ai_jobs.claim(db)
    asyncio.run(ai_jobs.run(sessions,{'codex':CodexProvider()},job))
    data=client.get(BASE+'/research/jobs/'+job);assert data.status_code==200,data.text
    assert data.json()['status']=='done',data.text
    assert data.json()['result']['summary']=='Рыночные сведения требуют подтверждения'
    assert 'Гранола с ягодами' in prompts[0]
    with sessions() as db:
        assert db.scalar(select(Audit).where(Audit.action=='idea.research_status',Audit.detail['status'].as_string()=='done'))
        person=db.scalar(select(Employee).where(Employee.subject=='owner'));person.active=False;db.commit()
    assert client.get(BASE+'/research/jobs/'+job).status_code==403


def test_dossier_edit_and_production_basis_validation(client):
    seed(client); d=dossier(client); identity=d['id']
    body={'version':1,'title':d['title'],'owner':d['owner'],'specification':d['specification'],'sku_id':'sku','supplier_id':'supplier','due_on':'2027-01-02'}
    r=client.put(BASE+'/dossiers/'+identity,json=body);assert r.status_code==200,r.text
    assert r.json()['data']['due_on']=='2027-01-02'
    assert client.put(BASE+'/dossiers/'+identity,json=body).status_code==409
    with Session(client.app.state.engine) as db:
        row=db.get(DevelopmentDossier,identity);row.stage='economics';db.commit()
    d=client.get(BASE+'/dossier/'+identity).json()['data']
    basis={'version':2,'kind':'packaging','mode':'manual','context_hash':d['context_hash'],'request_key':str(uuid4()),'source_note':'Сверено с макетом','document_ref':'Макет от дизайнера','document_version':'Редакция А','decided_by':'Руководитель','observed_on':str(date.today()),'confirmed':True}
    r=client.post(BASE+'/dossiers/'+identity+'/production-basis',json=basis);assert r.status_code==200,r.text
    assert r.json()['data']['production_basis']['packaging']['state']=='current'
    assert client.post(BASE+'/dossiers/'+identity+'/production-basis',json=basis).json()['data']['unchanged']
    r=client.post(BASE+'/dossiers/'+identity+'/milestones',json={'version':3,'kind':'batch','source_note':'Партия готова'});assert r.status_code==409
    with Session(client.app.state.engine) as db:
        row=db.get(DevelopmentDossier,identity);row.stage='production'
        row.decisions={**row.decisions,'source_hash':d['context_hash']};db.commit()
    r=client.post(BASE+'/dossiers/'+identity+'/milestones',json={'version':3,'kind':'schedule','source_note':'План производителя','scheduled_on':'2027-01-03'});assert r.status_code==200,r.text
    assert 'schedule' in r.json()['data']['decisions']['milestones']


def test_saved_research_sources_and_competitor_observations(client):
    from apps.api.discovery_models import DiscoverySearch, DiscoveryCandidate
    from apps.api.competition_models import CompetitionWatch, CompetitionObservation
    from apps.api.models import now
    seed(client)
    with Session(client.app.state.engine) as db:
        db.add(DiscoverySearch(id='research',tenant_id='test',creator='owner',actor_roles=['head'],request_key='saved-search-key',request_hash='b'*64,brief={'query':'Ягодные завтраки'},status='completed',sources=[{'url':'https://example.test/facts','title':'Ручной источник','excerpt':'Сведения из ручного источника'}]))
        db.add(DiscoveryCandidate(id='candidate',tenant_id='test',search_id='research',identity_key='candidate-key',name='Ягодная ниша',source_url='https://example.test/facts',summary='Ручная гипотеза, не статистика рынка',unknowns=['Спрос']))
        db.add(CompetitionWatch(id='watch',tenant_id='test',offer_id='offer',source_key='d'*64,provider='wb',seller='Наблюдаемый продавец',url='https://www.wildberries.ru/catalog/123/detail.aspx',region='Москва',unit='шт',own_quantity=1,rival_quantity=1))
        db.add(CompetitionObservation(tenant_id='test',watch_id='watch',request_key='manual-source-key',observed_at=now(),price=100,own_price=110,available=True,condition='regular',actor='owner',note='Ручное наблюдение'))
        db.commit()
    r=client.get(BASE+'/research');assert r.status_code==200,r.text
    data=r.json();assert data['candidates'][0]['source_url']=='https://example.test/facts'
    assert data['competitors'][0]['latest']['source']=='manual' and data['competitors'][0]['fresh']
    assert data['searches'][0]['sources'][0]['title']=='Ручной источник'
    client.app.state.user['roles']=['analyst']
    data=client.get(BASE+'/research').json();assert data['competitors']==[] and len(data['candidates'])==1
