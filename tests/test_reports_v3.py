"""P9 unit/HTTP contracts. Network and real Codex are forbidden."""
import asyncio
from base64 import b64decode
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4
import pytest
from openpyxl import load_workbook
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session, sessionmaker
from apps.api.main import app
from apps.api.models import Base, SKU, Audit, now
from apps.api.workspace_models import Employee
from apps.api.report_models import FactSKUDay, SavedReport, ReportSchedule, ReportDelivery, BITS, FACT_METRICS
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceJob as Job, MarketplaceFact as MPFact
from apps.api.ai_table_models import AITable, AITableColumn, AITableRow
from apps.api.opex_models import CashPayrollGrant
from apps.api.report_schemas import Query, ReportCreate
from apps.api.security import actor
from apps.api.services import facts_v3, reports_v3 as reports, report_schedules as schedules, ai_jobs
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.connectors import codex_cli

DAY=date(2026,10,15)
PERIOD={'since':'2026-10-01','until':'2026-10-31'}


def user(tenant='p9',role='head',identity='person'):
    return {'id':identity,'tenant_id':tenant,'roles':[role],'demo':False}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    import httpx
    def forbidden(*a,**kw): raise AssertionError('External network/Codex forbidden in P9 tests')
    async def async_forbidden(*a,**kw): forbidden()
    monkeypatch.setattr(httpx.AsyncClient,'send',async_forbidden)
    monkeypatch.setattr(codex_cli,'complete',async_forbidden)
    monkeypatch.setattr(schedules,'send',forbidden)
    monkeypatch.delenv('PLATFORM_FACTS_ENABLED',raising=False)
    monkeypatch.delenv('PLATFORM_REPORT_SCHEDULES_ENABLED',raising=False)


@pytest.fixture
def engine(tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'p9.db'),connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine):
    old=getattr(app.state,'engine',None)
    app.state.engine=engine
    app.state.request_limiter=RequestLimiter(config_from_env({}))
    app.state.request_metrics=RequestMetrics()
    app.dependency_overrides[actor]=lambda:user()
    yield TestClient(app)
    app.dependency_overrides.clear(); app.state.engine=old


def body(**kwargs):
    return {'metrics':['revenue','units'],'dimensions':['provider'],'period':PERIOD,**kwargs}


def fixture_facts(db):
    db.add(SKU(id='sku',tenant_id='p9',code='P9',name='Товар',category='Еда',brand='Slim',stock=1,price=100,cost=10,status='active'))
    for month,multiplier in ((9,1),(10,2)):
        for d in range(1,31 if month==9 else 32):
            day=date(2026,month,d)
            db.add(FactSKUDay(tenant_id='p9',day=day,provider='ozon',account_id='account',sku_id=None,offer='',grain='provider',
                complete_mask=sum(BITS.values()),completeness={},source={},**{k:Decimal(0) for k in FACT_METRICS}))
        values={k:Decimal(0) for k in FACT_METRICS}
        values.update(revenue=Decimal('100.01')*multiplier,units=2*multiplier,ads=10*multiplier,
            revenue_operational=Decimal('100.01')*multiplier,cogs=20*multiplier,profit_known=70*multiplier)
        db.add(FactSKUDay(tenant_id='p9',day=date(2026,month,15),provider='ozon',account_id='account',sku_id='sku',offer='offer',grain='offer',
            complete_mask=sum(BITS.values()),completeness={},source={},**values))
    db.commit()


def test_catalog_permissions_and_metadata(client):
    result=client.get('/v3/reports/catalog')
    assert result.status_code==200,result.text
    data=result.json(); keys={m['key'] for m in data['metrics']}
    assert {'revenue','orders','returns','buyout_rate','drr','margin','average_price','cogs'}<=keys
    assert all(m['description'] and m['source'] and m['formula'] for m in data['metrics'])
    app.dependency_overrides[actor]=lambda:user(role='marketplace_manager')
    keys={m['key'] for m in client.get('/v3/reports/catalog').json()['metrics']}
    assert 'cogs' not in keys and 'units' in keys
    assert client.post('/v3/reports/query',json=body()).status_code==403


@pytest.mark.parametrize('dimension',list(reports.DIMENSIONS))
def test_query_every_dimension(client,engine,dimension):
    with Session(engine) as db: fixture_facts(db)
    r=client.post('/v3/reports/query',json=body(dimensions=[dimension]))
    assert r.status_code==200,r.text
    assert Decimal(r.json()['totals']['metrics']['revenue']['value'])==Decimal('200.02')
    assert r.json()['rows']
    if dimension=='warehouse': assert r.json()['rows'][0]['dimensions']['warehouse'] is None


def test_catalog_name_in_report_workbooks_and_telegram(client, engine):
    with Session(engine) as db:
        fixture_facts(db)
        db.get(SKU, 'sku').name = 'Название из матрицы'
        db.commit()
    payload = body(dimensions=['provider', 'sku'])
    result = client.post('/v3/reports/query', json=payload).json()
    assert any(row['dimensions']['sku'] == 'sku' for row in result['rows'])
    assert result['sku_names'] == {'sku': 'Название из матрицы'}
    for view in ('', '?view=table', '?view=pivot'):
        response = client.post('/v3/reports/export' + view, json=payload)
        assert response.is_success, response.text
        workbook = load_workbook(BytesIO(b64decode(response.json()['content_base64'])), read_only=True)
        assert any('Название из матрицы' in str(value) for row in workbook.worksheets[0].values for value in row)
        workbook.close()
    assert 'Название из матрицы' in schedules.message(SimpleNamespace(id='report', name='Продажи'), result)


def test_previous_period_year_and_derived_weighted_aggregates(engine):
    with Session(engine) as db:
        fixture_facts(db)
        result=reports.execute(db,user(),Query(**body(metrics=['revenue','drr','margin','average_price'],compare='previous_period',limit=1)))
        assert result['previous_period']=={'since':'2026-09-01','until':'2026-09-30'}
        assert Decimal(result['totals']['previous']['revenue']['value']) == Decimal('100.01')
        assert Decimal(result['totals']['delta']['revenue']) == Decimal('100.01')
        assert result['totals']['metrics']['drr']['value']=='10.00'
        assert result['totals']['metrics']['average_price']['value']=='50.01'
        p=reports.previous_period(Query(**body(period={'since':'2024-02-29','until':'2024-03-01'})).period,'previous_year')
        assert str(p.since)=='2023-02-28'
        r=reports.execute(db,user(),Query(**body(period={'since':'2026-10-15','until':'2026-10-15'},compare='previous_year')))
        assert r['totals']['previous']['revenue']['value'] is None


def test_previous_period_daily_alignment_and_delta(engine):
    with Session(engine) as db:
        fixture_facts(db)
        result=reports.execute(db,user(),Query(**body(period={'since':'2026-10-15','until':'2026-10-15'},dimensions=['day'],compare='previous_period')))
        assert result['rows'][0]['previous']['revenue']['value']=='0.000000'
        assert Decimal(result['totals']['delta']['revenue'])==Decimal('200.02')


def test_unknown_empty_zero_and_totals_before_limit(client,engine):
    empty=client.post('/v3/reports/query',json=body()).json()
    assert not empty['rows'] and empty['totals']['metrics']['revenue']['value'] is None
    with Session(engine) as db:
        fixture_facts(db)
        row=db.scalar(select(FactSKUDay).where(FactSKUDay.offer=='offer',FactSKUDay.day==DAY))
        row.complete_mask &= ~BITS['cogs']; row.cogs=None; db.commit()
    result=client.post('/v3/reports/query',json=body(metrics=['revenue','cogs','orders','buyout_rate'],dimensions=['day'],limit=1)).json()
    assert result['totals']['metrics']['cogs']['value'] is None
    assert result['totals']['metrics']['buyout_rate']['value'] is None
    assert result['row_count']==31 and result['truncated']
    assert Decimal(result['totals']['metrics']['revenue']['value'])==Decimal('200.02')


def test_filters_sort_null_and_aggregate_only_no_allocation(client,engine):
    with Session(engine) as db:
        fixture_facts(db)
        shared=db.scalar(select(FactSKUDay).where(FactSKUDay.offer=='',FactSKUDay.day==DAY))
        shared.ads=25; db.commit()
    r=client.post('/v3/reports/query',json=body(metrics=['ads','revenue'],dimensions=['sku'],filters={'sku':['sku']},sort=[{'key':'revenue','direction':'desc'}]))
    assert r.status_code==200,r.text
    data=r.json()
    assert data['totals']['metrics']['ads']['value'] is None
    assert Decimal(data['totals']['metrics']['ads']['known_value'])==20
    assert data['rows'][0]['dimensions']['sku']=='sku'


def test_tenant_isolation_and_document_acl_versions_audit(client,engine):
    created=client.post('/v3/reports',json={'name':'Октябрь','query':body(),'acl':{'read':['finance']}})
    assert created.status_code==201,created.text
    identity=created.json()['id']; path='/v3/reports/'+identity
    changed=client.put(path,json={'name':'Обновлён','query':body(),'version':1})
    assert changed.status_code==200 and changed.json()['version']==2
    assert client.put(path,json={'name':'Старый','query':body(),'version':1}).status_code==409
    app.dependency_overrides[actor]=lambda:user(tenant='other')
    assert client.get(path).status_code==404
    assert client.get('/v3/reports').json()['items']==[]
    assert client.post('/v3/reports/query',json=body()).json()['totals']['metrics']['revenue']['value'] is None
    app.dependency_overrides[actor]=lambda:user(role='finance',identity='second')
    assert client.get(path).status_code==403  # sharing removed by replacement update
    app.dependency_overrides[actor]=lambda:user()
    assert client.request('DELETE',path,json={'version':2}).status_code==200
    assert client.get(path).status_code==404
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action.like('reports.%')))==3


def test_dashboards_crud_checks_report_access_and_versions(client):
    report=client.post('/v3/reports',json={'name':'R','query':body()}).json()
    payload={'name':'D','widgets':[{'report_id':report['id'],'x':0,'width':12}]}
    created=client.post('/v3/dashboards',json=payload)
    assert created.status_code==201,created.text
    identity=created.json()['id']; path='/v3/dashboards/'+identity
    assert client.get(path).status_code==200
    assert len(client.get('/v3/dashboards').json()['items'])==1
    assert client.put(path,json={**payload,'version':1}).json()['version']==2
    assert client.put(path,json={**payload,'version':1}).status_code==409
    assert client.request('DELETE',path,json={'version':2}).status_code==200
    assert client.get(path).status_code==404
    payload['widgets'][0]['report_id']='foreign'
    assert client.post('/v3/dashboards',json=payload).status_code==404


OPERATIONS=[('GET','/reports/catalog',None),('POST','/reports/query',body()),('GET','/reports',None),
 ('POST','/reports',{'name':'R','query':body()}),('GET','/reports/x',None),
 ('PUT','/reports/x',{'name':'R','query':body(),'version':1}),('DELETE','/reports/x',{'version':1}),
 ('GET','/reports/schedule-options',None),('GET','/reports/x/summary/job',None),
 ('POST','/reports/x/summary',{'request_key':str(uuid4())}),('GET','/reports/x/schedule',None),
 ('PUT','/reports/x/schedule',{'version':1}),('GET','/dashboards',None),('POST','/dashboards',{'name':'D'}),
 ('GET','/dashboards/x',None),('PUT','/dashboards/x',{'name':'D','version':1}),('DELETE','/dashboards/x',{'version':1})]


@pytest.mark.parametrize('method,path,payload',OPERATIONS)
def test_every_endpoint_authentication(client,method,path,payload):
    def unauth(): raise HTTPException(401,'Требуется вход')
    app.dependency_overrides[actor]=unauth
    assert client.request(method,'/v3'+path,json=payload).status_code==401


@pytest.mark.parametrize('method,path,payload',[op for op in OPERATIONS if op[0] not in ('GET',) and op[1]!='/reports/query' and not op[1].endswith('/summary')])
def test_viewer_cannot_mutate(client,method,path,payload):
    app.dependency_overrides[actor]=lambda:user(role='viewer')
    assert client.request(method,'/v3'+path,json=payload).status_code==403


def seed_ai(db):
    obj=AITable(tenant_id='p9',name='Таблица',description='',owner='person',acl={'read':['marketplace_manager','finance']},source_kind='user')
    db.add(obj); db.flush()
    for key,kind,title in [('day','date','Дата'),('group','text','Группа'),('amount','money','Сумма'),('n','number','Число'),('salary','money','Зарплата')]:
        db.add(AITableColumn(tenant_id='p9',table_id=obj.id,key=key,type=kind,title=title,config={}))
    for i,cells in enumerate([{'day':str(DAY),'group':'А','amount':10001,'n':'1.25','salary':10000},
                              {'day':str(DAY),'group':'А','amount':20000,'n':None,'salary':15000}]):
        db.add(AITableRow(tenant_id='p9',table_id=obj.id,cells=cells,position=i,created_by='person',updated_by='person'))
    db.commit(); return obj.id


def test_ai_table_money_null_access_and_payroll_grants(client,engine):
    with Session(engine) as db: identity=seed_ai(db)
    query=body(source='ai_table:'+identity,metrics=['amount','n'],dimensions=['group'],date_column='day')
    r=client.post('/v3/reports/query',json=query)
    assert r.status_code==200,r.text
    assert Decimal(r.json()['totals']['metrics']['amount']['value'])==Decimal('300.01')
    assert r.json()['totals']['metrics']['n']['value'] is None
    query['metrics']=['salary']
    assert client.post('/v3/reports/query',json=query).status_code==403
    with Session(engine) as db:
        db.add(CashPayrollGrant(tenant_id='p9',subject_hash=sha256(b'person').hexdigest(),source_ref='test')); db.commit()
    assert Decimal(client.post('/v3/reports/query',json=query).json()['totals']['metrics']['salary']['value'])==250
    app.dependency_overrides[actor]=lambda:user(role='marketplace_manager')
    query['metrics']=['amount']
    assert client.post('/v3/reports/query',json=query).status_code==403
    app.dependency_overrides[actor]=lambda:user(tenant='foreign')
    assert client.post('/v3/reports/query',json=query).status_code==404


def test_ai_comparison_filters_and_payroll_dependency_no_leak(client,engine):
    with Session(engine) as db:
        identity=seed_ai(db)
        db.add(AITableColumn(tenant_id='p9',table_id=identity,key='derived',title='Производное',type='formula',config={'expression':'{salary}*2'})); db.commit()
    query=body(source='ai_table:'+identity,metrics=['amount'],dimensions=['day'],date_column='day',compare='previous_period',filters={'group':['А']})
    r=client.post('/v3/reports/query',json=query)
    assert r.status_code==200,r.text
    assert r.json()['totals']['previous']['amount']['value'] is None
    query['dimensions']=['derived']
    assert client.post('/v3/reports/query',json=query).status_code==422


def seed_marketplace(db):
    db.add(Account(id='a',tenant_id='p9',provider='ozon',account_key='test',label='Ozon',secret_ref='unused'))
    db.add(SKU(id='sku',tenant_id='p9',code='P9',name='Товар',category='Еда',stock=1,price=100,cost=10))
    db.add(Offer(id='offer',tenant_id='p9',account_id='a',external_sku='123',sku_id='sku',unit_factor=1,confirmed_by='person'))
    for kind in ('finance','sales'):
        db.add(Job(id='j-'+kind,tenant_id='p9',account_id='a',stream_id=kind,kind=kind,since=date(2026,10,1),until=date(2026,10,31),status='done',next_attempt_at=now()))
    raw={'total_amount':{'amount':'180.02'},'posting':{'products':[{'sku':'123','quantity':2,'commission':{
        'sale_amount':{'amount':'200.02'},'sale_commission':{'amount':'-20'}}}]}}
    shared={'total_amount':{'amount':'-5.01'},'non_item_fee':{'type_id':41,'accrued':{'amount':'-5.01'}}}
    for i,(kind,external,amount,quantity,payload) in enumerate([('finance','',None,None,raw),('finance','',None,None,shared),('sales','123',Decimal('220.02'),2,{})]):
        db.add(MPFact(tenant_id='p9',account_id='a',kind=kind,source_id=str(i),external_sku=external,day=DAY,category='sale',amount=amount,quantity=quantity,
            raw=payload,payload_hash='0'*64,job_id='j-'+kind))
    db.commit()


def test_real_money_projection_idempotency_shared_costs_and_atomic_rollback(engine,monkeypatch):
    with Session(engine) as db:
        seed_marketplace(db)
        facts_v3.rebuild(db,'p9',date(2026,10,1),date(2026,10,31)); db.commit()
        def sums(): return db.execute(select(func.sum(FactSKUDay.revenue),func.sum(FactSKUDay.units),func.sum(FactSKUDay.commission),func.sum(FactSKUDay.cogs))).one()
        assert sums()==(Decimal('200.02'),2,20,20)
        count=db.scalar(select(func.count()).select_from(FactSKUDay))
        facts_v3.rebuild(db,'p9',date(2026,10,1),date(2026,10,31)); db.commit()
        assert db.scalar(select(func.count()).select_from(FactSKUDay))==count
        assert db.scalar(select(FactSKUDay.ads).where(FactSKUDay.day==DAY,FactSKUDay.offer==''))==Decimal('5.01')
        monkeypatch.setattr(facts_v3,'log',lambda *a,**k: (_ for _ in ()).throw(RuntimeError('audit failed')))
        with pytest.raises(RuntimeError): facts_v3.rebuild(db,'p9',date(2026,10,1),date(2026,10,31))
        db.rollback(); assert sums()==(Decimal('200.02'),2,20,20)


def test_worker_flags_and_sync_nightly_windows(engine,monkeypatch):
    assert facts_v3.tick(engine)['status']=='disabled'
    assert schedules.tick(engine)['status']=='disabled'
    with Session(engine) as db: seed_marketplace(db)
    monkeypatch.setenv('PLATFORM_FACTS_ENABLED','true')
    seen=[]
    monkeypatch.setattr(facts_v3,'rebuild',lambda db,tenant,since,until:seen.append((tenant,since,until)))
    assert facts_v3.tick(engine,at=datetime(2026,11,14,10,tzinfo=timezone.utc))['rebuilt']==1
    assert (seen[-1][2]-seen[-1][1]).days==44
    assert facts_v3.tick(engine,at=datetime(2026,11,14,10,tzinfo=timezone.utc))['rebuilt']==0
    assert facts_v3.tick(engine,at=datetime(2026,11,14,0,tzinfo=timezone.utc))['rebuilt']==1
    assert (seen[-1][2]-seen[-1][1]).days==119
    assert facts_v3.tick(engine,at=datetime(2026,11,14,1,tzinfo=timezone.utc))['rebuilt']==0


def test_schedule_msk_targets_mock_transport_and_dedup(client,engine,monkeypatch):
    key='a'*64
    monkeypatch.setattr(schedules.config,'destinations',lambda tenant:{key:'-100123'})
    monkeypatch.setattr(schedules.config,'connection',lambda tenant:{'ready':True})
    monkeypatch.setattr(schedules.config,'owner_actor',lambda db,row:user())
    monkeypatch.setattr(schedules.config,'secret_values',lambda:{'TELEGRAM_BOT_TOKEN':'mock'})
    report=client.post('/v3/reports',json={'name':'R','query':body()}).json(); path='/v3/reports/'+report['id']+'/schedule'
    payload={'version':1,'enabled':True,'frequency':'weekly','weekday':5,'run_time':'09:00','targets':[key]}
    r=client.put(path,json=payload); assert r.status_code==200,r.text
    assert client.get(path).json()['version']==2
    assert client.put(path,json=payload).status_code==409
    with Session(engine) as db:
        row=db.scalar(select(ReportSchedule)); row.starts_at=datetime(2026,11,1,tzinfo=timezone.utc); db.commit()
    monkeypatch.setenv('PLATFORM_REPORT_SCHEDULES_ENABLED','true')
    sent=[]; monkeypatch.setattr(schedules,'send',lambda *args:sent.append(args))
    assert schedules.tick(engine,at=datetime(2026,11,14,5,59,tzinfo=timezone.utc))['sent']==0
    assert schedules.tick(engine,at=datetime(2026,11,14,6,tzinfo=timezone.utc))['sent']==1
    assert len(sent)==1 and 'нет данных' in sent[0][2]
    assert schedules.tick(engine,at=datetime(2026,11,14,7,tzinfo=timezone.utc))['sent']==0
    with Session(engine) as db: assert db.scalar(select(ReportDelivery.status))=='sent'


def test_delivery_timeout_retains_claim_and_revocation_blocks(engine,monkeypatch):
    key='a'*64
    with Session(engine) as db:
        obj=SavedReport(tenant_id='p9',name='R',owner='person',query=Query(**body()).model_dump(mode='json'),acl={}); db.add(obj); db.flush()
        db.add(ReportSchedule(tenant_id='p9',report_id=obj.id,settings={'frequency':'daily','weekday':0,'run_time':'09:00','period':'fixed','targets':[key]},
            authority={},enabled=True,starts_at=datetime(2026,11,1,tzinfo=timezone.utc))); db.commit()
    monkeypatch.setenv('PLATFORM_REPORT_SCHEDULES_ENABLED','true')
    monkeypatch.setattr(schedules.config,'owner_actor',lambda db,row:user())
    monkeypatch.setattr(schedules.config,'destinations',lambda tenant:{key:'-100123'})
    monkeypatch.setattr(schedules.config,'connection',lambda tenant:{'ready':True})
    monkeypatch.setattr(schedules.config,'secret_values',lambda:{})
    def timeout(*a): raise TimeoutError()
    monkeypatch.setattr(schedules,'send',timeout)
    at=datetime(2026,11,14,7,tzinfo=timezone.utc)
    assert schedules.tick(engine,at=at)['unknown']==1
    assert schedules.tick(engine,at=at)['skipped']==1
    def revoked(*a): raise HTTPException(403,'revoked')
    monkeypatch.setattr(schedules.config,'owner_actor',revoked)
    assert schedules.tick(engine,at=at+timedelta(days=1))['blocked']==1


def test_report_summary_taskspec_queue_gateway_mock_and_current_acl(client,engine,monkeypatch):
    from apps.api.ai_models import AIRouteConfig
    from apps.api.services.ai_gateway import ProviderResult
    with Session(engine) as db:
        fixture_facts(db)
        db.add(Employee(tenant_id='p9',name='Тест',subject='person',roles=['head']))
        db.add(AIRouteConfig(tenant_id='p9',task_code='report_summary',data_class='internal',provider='mock',model='mock',enabled=True)); db.commit()
    report=client.post('/v3/reports',json={'name':'R','query':body()}).json()
    r=client.post('/v3/reports/'+report['id']+'/summary',json={'request_key':str(uuid4())})
    assert r.status_code==202,r.text
    identity=r.json()['id']
    status_path=f'/v3/reports/{report["id"]}/summary/{identity}'
    assert client.get(status_path).json()['status']=='queued'
    assert client.get(f'/v3/reports/{report["id"]}/summary/missing').status_code==404
    class MockProvider:
        name='mock'; region='local'
        async def invoke(self,request,model):
            assert request.data_class=='internal' and '200.02' in request.input_text
            return ProviderResult(payload={'headline':'Выручка за период','points':['Данные отчёта получены.'],'limitations':[]},cost=Decimal(0),tokens=1)
    factory=sessionmaker(engine)
    with factory() as db: assert ai_jobs.claim(db)==identity
    asyncio.run(ai_jobs.run(factory,{'mock':MockProvider()},identity))
    result=client.get(status_path)
    assert result.status_code==200,result.text
    assert result.json()['result']['headline']=='Выручка за период'
    other=client.post('/v3/reports',json={'name':'Other','query':body()}).json()
    assert client.get(f'/v3/reports/{other["id"]}/summary/{identity}').status_code==404
    with factory() as db:
        job=ai_jobs.visible(db,user(),identity)
        assert job.status=='done',job.error
        obj=db.get(SavedReport,report['id']); obj.acl={}; obj.owner='different'; db.commit()
        with pytest.raises(HTTPException): ai_jobs.visible(db,user(),identity)
    assert client.get(status_path).status_code==403


def test_schedule_options_acl_empty_and_masked_targets(client,monkeypatch):
    monkeypatch.setattr(schedules.config,'connection',lambda tenant:{'ready':False,'destinations':[],'token':'never expose'})
    assert client.get('/v3/reports/schedule-options').json()=={'ready':False,'destinations':[]}
    monkeypatch.setattr(schedules.config,'connection',lambda tenant:{'ready':True,'destinations':[{'key':'a'*64,'label':'Группа …0123'}],'token':'never expose'})
    result=client.get('/v3/reports/schedule-options')
    assert result.status_code==200
    assert result.json()=={'ready':True,'destinations':[{'key':'a'*64,'label':'Группа …0123'}]}
    app.dependency_overrides[actor]=lambda:user(role='marketplace_manager')
    assert client.get('/v3/reports/schedule-options').status_code==403
    app.dependency_overrides.pop(actor)
    assert client.get('/v3/reports/schedule-options').status_code==401


def test_audit_failure_rolls_back_document(engine,monkeypatch):
    def fail(*a): raise RuntimeError('audit failed')
    monkeypatch.setattr(reports,'log',fail)
    with Session(engine) as db:
        with pytest.raises(RuntimeError): reports.save(db,user(),SavedReport,ReportCreate(name='R',query=Query(**body())))
        db.rollback()
        assert db.scalar(select(func.count()).select_from(SavedReport))==0


def test_multi_sku_orders_count_once_at_provider_grain_and_closed_days(engine):
    with Session(engine) as db:
        seed_marketplace(db)
        db.add(Job(id='j-orders',tenant_id='p9',account_id='a',stream_id='orders',kind='orders',since=date(2026,10,1),until=date(2026,10,31),
            status='done',next_attempt_at=now(),updated_at=datetime(2026,11,1,tzinfo=timezone.utc)))
        for i,(external,quantity,status) in enumerate([('123',2,'ordered'),('456',3,'ordered'),('789',8,'cancelled')]):
            db.add(MPFact(tenant_id='p9',account_id='a',kind='orders',source_id='order-'+str(i),external_sku=external,day=DAY,category=status,
                amount=None,quantity=quantity,raw={'posting_number':'one-order','_schema':'fbo'},payload_hash='0'*64,job_id='j-orders'))
        db.commit()
        facts_v3.rebuild(db,'p9',date(2026,10,1),date(2026,10,31)); db.commit()
        assert db.scalar(select(func.sum(FactSKUDay.orders)))==1
        assert db.scalar(select(func.sum(FactSKUDay.orders_units)))==5
        assert db.scalar(select(FactSKUDay.orders).where(FactSKUDay.day==DAY,FactSKUDay.offer==''))==1
        result=reports.execute(db,user(),Query(**body(metrics=['orders','orders_units'])))
        assert Decimal(result['totals']['metrics']['orders']['value'])==1
        assert Decimal(result['totals']['metrics']['orders_units']['value'])==5
        db.get(Job,'j-orders').updated_at=datetime(2026,10,15,8,tzinfo=timezone.utc); db.commit()
        facts_v3.rebuild(db,'p9',DAY,DAY); db.commit()
        result=reports.execute(db,user(),Query(**body(metrics=['orders_units'],period={'since':str(DAY),'until':str(DAY)})))
        assert result['totals']['metrics']['orders_units']['value'] is None


def test_daily_completeness_does_not_require_future_month_days(engine):
    with Session(engine) as db:
        seed_marketplace(db)
        for job in db.scalars(select(Job)): job.until=DAY
        db.commit()
        facts_v3.rebuild(db,'p9',date(2026,10,1),DAY); db.commit()
        result=reports.execute(db,user(),Query(**body(period={'since':str(DAY),'until':str(DAY)})))
        assert Decimal(result['totals']['metrics']['revenue']['value'])==Decimal('200.02')
        assert Decimal(result['totals']['metrics']['units']['value'])==2


def test_summary_version_snapshot_and_local_role_revocation(engine):
    from apps.api.local_account_models import LocalAccount
    from apps.api.services import report_summary
    with Session(engine) as db:
        db.add(LocalAccount(id='account',tenant_id='p9',login='p9-local',password_hash='synthetic-non-login-hash',roles=['head']))
        obj=SavedReport(tenant_id='p9',name='R',owner='local:account',query=Query(**body()).model_dump(mode='json'),acl={})
        db.add(obj); db.commit()
        person=user(identity='local:account')
        assert report_summary.source(db,person,obj.id+':1')['report_version']==1
        obj.version=2; db.commit()
        with pytest.raises(HTTPException) as stale: report_summary.source(db,person,obj.id+':1')
        assert stale.value.status_code==409
        db.get(LocalAccount,'account').roles=['marketplace_manager']; db.commit()
        with pytest.raises(HTTPException) as revoked: report_summary.source(db,person,obj.id+':2')
        assert revoked.value.status_code==403


def test_provider_only_costs_leave_unfiltered_grand_total_exact(engine):
    with Session(engine) as db:
        fixture_facts(db)
        shared=db.scalar(select(FactSKUDay).where(FactSKUDay.offer=='',FactSKUDay.day==DAY)); shared.ads=25; db.commit()
        result=reports.execute(db,user(),Query(**body(metrics=['ads'],dimensions=['sku'])))
        assert Decimal(result['totals']['metrics']['ads']['value'])==45
        assert result['rows'][0]['metrics']['ads']['value'] is None
        sku = next(row['dimensions']['sku'] for row in result['rows'] if row['dimensions']['sku'])
        filtered = reports.execute(db, user(), Query(**body(metrics=['ads'], filters={'sku': [sku]})))
        assert filtered['totals']['metrics']['ads']['value'] is None
        assert not filtered['totals']['metrics']['ads']['complete']


def test_report_types_cover_every_endpoint_and_response():
    from pathlib import Path
    import json
    from scripts.export_openapi import platform_schema
    schema=platform_schema(app.openapi()); types=Path('apps/platform/src/api/schema.d.ts').read_text()
    routes={k:v for k,v in schema['paths'].items() if k.startswith(('/v3/reports','/v3/dashboards'))}
    assert len(routes)==32  # Includes the six A16 marketplace analytics routes.
    for path,route in routes.items():
        assert json.dumps(path)+': {' in types
        for method,operation in route.items():
            if method not in ('get','post','put','delete'): continue
            response=operation['responses'].get('200') or operation['responses'].get('201') or operation['responses'].get('202')
            if path == '/v3/reports/marketplace-analytics/{provider}/xlsx':
                media = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                assert response['content'][media]['schema']['format'] == 'binary'
            else:
                assert '$ref' in response['content']['application/json']['schema']


@pytest.mark.parametrize('revocation',['report_changed','payroll_revoked','table_acl_revoked'])
def test_after_claim_exact_source_is_reauthorized(engine,monkeypatch,revocation):
    from sqlalchemy import delete
    key='a'*64
    with Session(engine) as db:
        identity=seed_ai(db)
        db.add(CashPayrollGrant(tenant_id='p9',subject_hash=sha256(b'person').hexdigest(),source_ref='test'))
        query=Query(**body(source='ai_table:'+identity,metrics=['salary'],dimensions=['group']))
        obj=SavedReport(tenant_id='p9',name='R',owner='person',query=query.model_dump(mode='json'),acl={}); db.add(obj); db.flush()
        db.add(ReportSchedule(tenant_id='p9',report_id=obj.id,settings={'frequency':'daily','weekday':0,'run_time':'09:00','period':'fixed','targets':[key]},
            authority={},enabled=True,starts_at=datetime(2026,11,1,tzinfo=timezone.utc))); db.commit()
        report_id=obj.id
    monkeypatch.setenv('PLATFORM_REPORT_SCHEDULES_ENABLED','true')
    monkeypatch.setattr(schedules.config,'destinations',lambda tenant:{key:'-100123'})
    monkeypatch.setattr(schedules.config,'connection',lambda tenant:{'ready':True})
    monkeypatch.setattr(schedules.config,'secret_values',lambda:{})
    calls=[]
    def owner(db,row):
        calls.append(1)
        if len(calls)==3:
            if revocation=='payroll_revoked': db.execute(delete(CashPayrollGrant))
            elif revocation=='table_acl_revoked':
                table=db.get(AITable,identity); table.owner='other'; table.acl={}
            else:
                report=db.get(SavedReport,report_id); report.version+=1; report.query=Query(**body(metrics=['units'])).model_dump(mode='json')
            db.flush()
        return user()
    monkeypatch.setattr(schedules.config,'owner_actor',owner)
    assert schedules.tick(engine,at=datetime(2026,11,14,7,tzinfo=timezone.utc))['blocked']==1
    with Session(engine) as db: assert db.scalar(select(ReportDelivery.status))=='blocked'


def test_ai_number_result_boolean_filter_and_invalid_system_filter(client,engine):
    with Session(engine) as db:
        identity=seed_ai(db)
        db.add(AITableColumn(tenant_id='p9',table_id=identity,key='included',title='Включено',type='checkbox',config={}))
        db.add(AITableColumn(tenant_id='p9',table_id=identity,key='ai_number',title='ИИ-число',type='ai',config={'result_type':'number','prompt':'Число'}))
        for i,row in enumerate(db.scalars(select(AITableRow).where(AITableRow.table_id==identity).order_by(AITableRow.position))):
            row.cells={**row.cells,'included':i==0,'ai_number':str(i+3)}
        db.commit()
    r=client.post('/v3/reports/query',json=body(source='ai_table:'+identity,metrics=['ai_number','amount'],dimensions=['included'],filters={'included':[True]}))
    assert r.status_code==200,r.text
    assert r.json()['totals']['metrics']['ai_number']['value']=='3'
    assert Decimal(r.json()['totals']['metrics']['amount']['value'])==Decimal('100.01')
    assert client.post('/v3/reports/query',json=body(filters={'provider':[{'sql':'DROP TABLE'}]})).status_code==422


def test_f6b_calendar_months_and_month_bucket_alignment(engine):
    import calendar
    with Session(engine) as db:
        fixture_facts(db)
        for month,value in ((7,'40'),(8,'50')):
            for day in range(1,calendar.monthrange(2026,month)[1]+1):
                db.add(FactSKUDay(tenant_id='p9',day=date(2026,month,day),provider='ozon',account_id='account',sku_id=None,offer='',grain='provider',
                    complete_mask=sum(BITS.values()),completeness={},source={},**{k:Decimal(value) if k=='revenue' and day==15 else Decimal(0) for k in FACT_METRICS}))
        db.commit()
        result=reports.execute(db,user(),Query(**body(metrics=['revenue'],dimensions=['month'],period={'since':'2026-09-01','until':'2026-10-31'},compare='previous_period')))
        assert result['previous_period']=={'since':'2026-07-01','until':'2026-08-31'}
        assert [Decimal(r['previous']['revenue']['value']) for r in result['rows']]==[Decimal('40'),Decimal('50')]
        assert Decimal(result['totals']['previous']['revenue']['value'])==90
        assert result['rows'][0]['delta_percent']['revenue']=='150.03'
        assert reports.comparison_date(date(2026,10,31),Query(**body()).period,Query(**body(period={'since':'2026-09-01','until':'2026-09-30'})).period) is None


def test_f6b_pivot_marginals_use_semantic_aggregates(client,engine):
    with Session(engine) as db: fixture_facts(db)
    data=client.post('/v3/reports/query',json=body(metrics=['revenue','drr'],dimensions=['month','provider'],compare='previous_period')).json()
    assert data['marginals']['rows'][0]['dimensions']=={'month':'2026-10-01'}
    assert Decimal(data['marginals']['columns'][0]['metrics']['revenue']['value'])==Decimal('200.02')
    assert data['marginals']['columns'][0]['metrics']['drr']['value']=='10.00'
    assert data['totals']['delta_percent']['revenue']=='100.00'


def test_f6b_filter_catalog_empty_names_and_permissions(client,engine):
    params={'source':'system','dimension':'sku','since':PERIOD['since'],'until':PERIOD['until']}
    assert client.get('/v3/reports/filter-values',params=params).json()['items']==[]
    with Session(engine) as db: fixture_facts(db)
    choices=client.get('/v3/reports/filter-values',params=params)
    assert choices.status_code==200,choices.text
    assert {'value':'sku','label':'Товар · P9'} in choices.json()['items']
    assert client.get('/v3/reports/filter-values',params={**params,'dimension':'warehouse'}).status_code==422
    app.dependency_overrides[actor]=lambda:user(role='designer')
    assert client.get('/v3/reports/filter-values',params=params).status_code==200
    app.dependency_overrides[actor]=lambda:user(tenant='other')
    assert client.get('/v3/reports/filter-values',params=params).json()['items']==[]


def test_f6b_estimate_is_read_only_and_shows_disabled_reason(client,engine):
    obj=client.post('/v3/reports',json={'name':'Октябрь','query':body(),'kind':'bar'}).json()
    with Session(engine) as db: before=db.scalar(select(func.count()).select_from(Audit))
    result=client.get(f"/v3/reports/{obj['id']}/summary-estimate")
    assert result.status_code==200,result.text
    assert result.json()=={'rows':1,'batches':1,'estimated_cost':'0.01','budget_remaining':'1000.0000','ready':False,'reason':'ИИ-функция выключена'}
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Audit))==before
    app.dependency_overrides[actor]=lambda:user(role='designer')
    assert client.get(f"/v3/reports/{obj['id']}/summary-estimate").status_code==403


def test_f6b_summary_history_survives_versions_and_is_personal(client,engine):
    from apps.api.ai_job_models import AIJob
    obj=client.post('/v3/reports',json={'name':'Октябрь','query':body(),'kind':'bar'}).json()
    identity=obj['id']
    with Session(engine) as db:
        for name,person in (('own','person'),('other','someone-else')):
            job=AIJob(tenant_id='p9',task_code='report_summary',subject_type='report',subject_id=identity+':1',requested_by=person,roles=['head'],idempotency_key=name,status='done',
                result={'headline':'Выручка по данным отчёта','points':['Данные сохранены'],'limitations':['Есть пропуски']})
            db.add(job);db.flush()
            db.add(Audit(tenant_id='p9',actor=person,action='reports.summary_requested',detail={'job_id':job.id,'report_id':identity,'query':body(),'version':1}))
        db.get(SavedReport,identity).version=2;db.commit()
    result=client.get(f'/v3/reports/{identity}/summaries')
    assert result.status_code==200,result.text
    assert len(result.json()['items'])==1
    assert result.json()['items'][0]['report_version']==1
    assert result.json()['items'][0]['period']==PERIOD
    assert result.json()['items'][0]['job']['result']['limitations']==['Есть пропуски']
    assert client.get('/v3/reports/missing/summaries').status_code==404
    app.dependency_overrides[actor]=lambda:user(tenant='other')
    assert client.get(f'/v3/reports/{identity}/summaries').status_code==404


def test_f6b_delivery_preview_log_and_test_are_acl_guarded(client,engine,monkeypatch):
    obj=client.post('/v3/reports',json={'name':'Октябрь','query':body(),'kind':'bar'}).json()
    identity=obj['id']
    assert client.get(f'/v3/reports/{identity}/deliveries').json()=={'items':[]}
    assert client.get(f'/v3/reports/{identity}/delivery-preview').status_code==409
    assert client.post(f'/v3/reports/{identity}/test-delivery',json={'request_key':str(uuid4()),'version':1}).status_code==409
    app.dependency_overrides[actor]=lambda:user(role='marketplace_manager')
    for path in ('deliveries','delivery-preview'):
        assert client.get(f'/v3/reports/{identity}/{path}').status_code==403


def test_f6b_guidance_empty_and_finance_rights(client,monkeypatch):
    from apps.api.services import reports_v3_features as features
    monkeypatch.setattr('apps.api.services.pnl.report',lambda *a,**kw:{'totals':[]})
    result=client.post('/v3/reports/chart-guidance',json={'period':PERIOD})
    assert result.status_code==200,result.text
    assert result.json()['plans']==[{'month':'2026-10','plan':None,'forecast':None,'reason':'Прогноз доступен для текущего месяца по полным закрытым дням'}]
    assert len(result.json()['annotations'])==31
    app.dependency_overrides[actor]=lambda:user(role='marketplace_manager')
    assert client.post('/v3/reports/chart-guidance',json={'period':PERIOD}).status_code==403


def test_f6b_manual_delivery_is_idempotent_and_keeps_unknown_claim(client,engine,monkeypatch):
    key='b'*64
    monkeypatch.setattr(schedules.config,'owner_actor',lambda *_:user())
    monkeypatch.setattr(schedules.config,'destinations',lambda tenant:{key:'fixture-chat'})
    monkeypatch.setattr(schedules.config,'connection',lambda tenant:{'ready':True,'destinations':[{'key':key,'label':'Команда'}]})
    monkeypatch.setattr(schedules.config,'secret_values',lambda:{})
    report=client.post('/v3/reports',json={'name':'Октябрь','query':body()}).json()
    identity=report['id']
    result=client.put(f'/v3/reports/{identity}/schedule',json={'version':1,'enabled':False,'targets':[key],'period':'fixed'})
    assert result.status_code==200,result.text
    preview=client.get(f'/v3/reports/{identity}/delivery-preview')
    assert preview.status_code==200,preview.text
    assert preview.json()['targets']==[{'key':key,'label':'Команда'}]
    assert preview.json()['period']==PERIOD
    seen=[]
    def unknown(*args):
        seen.append(True)
        raise TimeoutError('fixture')
    monkeypatch.setattr(schedules,'send',unknown)
    payload={'request_key':str(uuid4()),'version':2}
    for _ in range(2):
        response=client.post(f'/v3/reports/{identity}/test-delivery',json=payload)
        assert response.status_code==200,response.text
        assert response.json()['items'][0]['status']=='unknown'
    assert seen==[True]
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ReportDelivery))==1
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action=='reports.delivery_test_requested'))==1
    assert client.post(f'/v3/reports/{identity}/test-delivery',json={**payload,'version':1}).status_code==409


def test_f6b_plan_guidance_reads_budget_without_running_financial_sources(client,engine,monkeypatch):
    from apps.api.pnl_models import PnlMonth, PnlBudgetLine
    with Session(engine) as db:
        book=PnlMonth(tenant_id='p9',month=date(2026,10,1));db.add(book);db.flush()
        for code,value in [('sales','1000.01'),('returns','100.01'),('cogs','400'),('company_opex','200'),('taxes','100')]:
            db.add(PnlBudgetLine(tenant_id='p9',month_id=book.id,code=code,amount=Decimal(value),created_by='person'))
        db.commit()
    def forbidden(*a,**kw): raise AssertionError('Chart must not recalculate P&L facts')
    monkeypatch.setattr('apps.api.services.pnl.report',forbidden)
    data=client.post('/v3/reports/chart-guidance',json={'period':PERIOD}).json()
    assert data['plans'][0]['plan']=='900.00'
    selected=client.post('/v3/reports/chart-guidance',json={'period':PERIOD,'provider':'wb'}).json()
    assert selected['plans'][0]['plan'] is None
    data=client.post('/v3/reports/chart-guidance',json={'period':PERIOD,'metric':'before_tax'}).json()
    assert data['plans'][0]['plan']=='300.00'


def test_f6b_sales_previous_daily_points_are_loaded_and_calendar_aligned(client,engine):
    with Session(engine) as db: fixture_facts(db)
    result=client.get('/v3/sales/overview?period=2026-10&provider=ozon')
    assert result.status_code==200,result.text
    data=result.json()
    assert data['previous_period']=={'since':'2026-09-01','until':'2026-09-30'}
    point=next(p for p in data['daily'] if p['day']=='2026-10-15')
    assert Decimal(point['previous_metrics']['revenue']['value'])==Decimal('100.01')
    assert next(p for p in data['daily'] if p['day']=='2026-10-31')['previous_metrics']['revenue']['value'] is None


def test_f6b_legacy_summary_recovers_the_exact_current_report_version(client,engine):
    from apps.api.ai_job_models import AIJob
    obj=client.post('/v3/reports',json={'name':'Текущий','query':body()}).json()
    with Session(engine) as db:
        db.add(AIJob(tenant_id='p9',task_code='report_summary',subject_type='report',subject_id=obj['id']+':1',requested_by='person',roles=['head'],idempotency_key='legacy',status='done',result={'headline':'Сохранённый вывод','points':['Факты'],'limitations':[]}))
        db.commit()
    result=client.get(f"/v3/reports/{obj['id']}/summaries")
    assert result.status_code==200,result.text
    assert result.json()['items'][0]['period']==PERIOD
    assert result.json()['items'][0]['report_version']==1


def test_f6b_estimate_does_not_double_count_a_running_reserved_call(engine,monkeypatch):
    from types import SimpleNamespace
    from apps.api.services import reports_v3_features as features
    from apps.api.ai_models import AIBudget, AIMonthLedger
    from apps.api.ai_job_models import AIJob
    monkeypatch.setattr(ai_jobs,'route',lambda *_:SimpleNamespace(enabled=True))
    with Session(engine) as db:
        db.add(AIBudget(tenant_id='p9',scope='tenant',scope_key='*',monthly_limit=Decimal('.03'),monthly_limit_units=300))
        db.add(AIMonthLedger(tenant_id='p9',scope='tenant',scope_key='*',month=now().strftime('%Y-%m'),reserved_units=100,spent_units=0))
        db.add(AIJob(tenant_id='p9',task_code='report_summary',subject_type='report',subject_id='fixture:1',requested_by='person',roles=['head'],idempotency_key='reserved',status='running',call_id='already-reserved'))
        db.flush()
        estimate=features.estimate(db,user(),'report_summary',rows=2,batches=2)
        assert Decimal(estimate['budget_remaining'])==Decimal('.02')
        assert estimate['estimated_cost']=='0.02' and estimate['ready']


def test_f6b_manual_delivery_rechecks_sender_after_claim(client,monkeypatch):
    key='c'*64
    monkeypatch.setattr(schedules.config,'destinations',lambda tenant:{key:'fixture-chat'})
    monkeypatch.setattr(schedules.config,'connection',lambda tenant:{'ready':True,'destinations':[{'key':key,'label':'Команда'}]})
    report=client.post('/v3/reports',json={'name':'Отчёт','query':body()}).json()
    identity=report['id']
    assert client.put(f'/v3/reports/{identity}/schedule',json={'version':1,'targets':[key],'period':'fixed'}).status_code==200
    def revoked(*_): raise HTTPException(403,'Автор отключён')
    monkeypatch.setattr(schedules.config,'owner_actor',revoked)
    sent=[];monkeypatch.setattr(schedules,'send',lambda *a:sent.append(True))
    result=client.post(f'/v3/reports/{identity}/test-delivery',json={'request_key':str(uuid4()),'version':2})
    assert result.status_code==200,result.text
    assert result.json()['items'][0]['status']=='blocked'
    assert result.json()['items'][0]['error']=='AUTHORITY_CHANGED'
    assert sent==[]
