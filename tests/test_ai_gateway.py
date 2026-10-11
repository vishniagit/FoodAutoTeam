import asyncio
from decimal import Decimal
import pytest
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session,sessionmaker
from apps.api.main import app
from apps.api.security import actor,ROLES
from apps.api.ai_models import AICall,AIMonthLedger,AIBudgetAlert,AIRouteConfig
from apps.api.services.ai_gateway import Gateway,GatewayRequest,ProviderResult,ProviderFailure,settle,user_key
from test_api import client,login

USER={'id':'gateway-test-user','tenant_id':'demo','roles':['head']}
class Output(BaseModel):
    model_config=ConfigDict(extra='forbid')
    text:str

class Fixture:
    name='local_fixture';region='local'
    def __init__(self,results):self.results=list(results);self.calls=[]
    async def invoke(self,request,model):
        self.calls.append(request.estimated_cost)
        result=self.results.pop(0)
        if isinstance(result,Exception):raise result
        if result=='timeout':await asyncio.sleep(.1)
        return result

def configure(client,limit='10',data_class='public',retries=0,timeout='1'):
    login(client)
    app.dependency_overrides[actor]=lambda:USER
    route={'version':0,'task_code':'review_tagging','data_class':data_class,'enabled':True,'timeout_seconds':timeout,'retries':retries}
    assert client.put('/ai-gateway/routes',json=route).status_code==200
    for scope,key in [('tenant','*'),('task','review_tagging'),('user',user_key(USER['id']))]:
        assert client.put('/ai-gateway/budgets',json={'version':0,'scope':scope,'scope_key':key,'monthly_limit':limit}).status_code==200

def request(key='request-0001',**extra):
    return GatewayRequest(task_code='review_tagging',data_class='public',prompt_version='v1',input_text='PRIVATE-SOURCE 10',estimated_cost='1',allowed_numbers={Decimal(10)},idempotency_key=key,**extra)

def gateway(provider):return Gateway(sessionmaker(bind=app.state.engine),{'local_fixture':provider})
def invoke(gw,req):return asyncio.run(gw.invoke(USER,req,Output))
def ok(cost='0.1',text='Source 10'):return ProviderResult(payload={'text':text},cost=cost,tokens=3)
def ledgers():
    with Session(app.state.engine) as db:return [(row.spent_units,row.reserved_units) for row in db.scalars(select(AIMonthLedger))]

@pytest.mark.parametrize('role',ROLES)
def test_roles_and_metadata_only_check(client,role):
    login(client,role)
    assert client.get('/ai-gateway').status_code==200
    body={'version':0,'task_code':'summary','data_class':'public'}
    assert client.put('/ai-gateway/routes',json=body).status_code==(200 if role in {'head','admin'} else 403)
    result=client.post('/ai-gateway/protocol-check',json={'task_code':'summary','data_class':'public'})
    assert result.status_code==200 and result.json()['provider_invoked'] is False
    assert client.post('/ai-gateway/protocol-check',json={'task_code':'summary','data_class':'public','input_text':'PRIVATE'}).status_code==422

def test_config_cas_tenant_external_and_precision(client):
    configure(client)
    body={'version':0,'task_code':'review_tagging','data_class':'public'}
    assert client.put('/ai-gateway/routes',json=body).status_code==409
    assert client.put('/ai-gateway/routes',json={**body,'version':1,'provider':'disabled_external','enabled':True}).status_code==422
    assert client.put('/ai-gateway/routes',json={**body,'data_class':'pd','region':'foreign'}).status_code==422
    b={'scope':'tenant','scope_key':'*','version':1,'monthly_limit':'999999999999.9999'}
    response=client.put('/ai-gateway/budgets',json=b)
    assert response.status_code==200 and response.json()['monthly_limit']=='999999999999.9999'
    assert client.put('/ai-gateway/budgets',json=b).status_code==409
    assert client.put('/ai-gateway/budgets',json={**b,'version':2,'monthly_limit':'.00001'}).status_code==422
    app.dependency_overrides[actor]=lambda:{**USER,'tenant_id':'foreign'}
    assert client.get('/ai-gateway').json()['budgets']==[]
    assert client.get('/ai-gateway').json()['routes']==[]

def test_exact_decimal_budget_and_atomic_rollback(client):
    configure(client,limit='.3')
    provider=Fixture([ok('.1'),ok('.2')]);gw=gateway(provider)
    assert invoke(gw,request().model_copy(update={'estimated_cost':Decimal('.1')})).call['status']=='completed'
    assert invoke(gw,request('request-0002').model_copy(update={'estimated_cost':Decimal('.2')})).call['status']=='completed'
    assert ledgers()==[(3000,0)]*3
    with pytest.raises(HTTPException):invoke(gw,request('request-0003').model_copy(update={'estimated_cost':Decimal('.0001')}))
    assert len(provider.calls)==2 and ledgers()==[(3000,0)]*3
    assert client.put('/ai-gateway/budgets',json={'scope':'tenant','scope_key':'*','version':1,'monthly_limit':'.2999'}).status_code==409

def test_user_limit_rejection_rolls_back_earlier_scopes(client):
    configure(client)
    assert client.put('/ai-gateway/budgets',json={'scope':'user','scope_key':user_key(USER['id']),'version':1,'monthly_limit':0}).status_code==200
    provider=Fixture([ok()])
    with pytest.raises(HTTPException):invoke(gateway(provider),request())
    assert provider.calls==[] and ledgers()==[]
    with Session(app.state.engine) as db:assert db.scalars(select(AICall)).all()==[]

def test_public_cache_idempotency_and_no_text_persistence(client):
    configure(client)
    provider=Fixture([ok(),ok()]);gw=gateway(provider)
    first=invoke(gw,request(deterministic=True))
    second=invoke(gw,request('request-0002',deterministic=True))
    assert second.cached and second.call['actual_cost']=='0.0000' and len(provider.calls)==1
    assert invoke(gw,request(deterministic=True)).call['id']==first.call['id']
    with pytest.raises(HTTPException):invoke(gw,request().model_copy(update={'input_text':'other input'}))
    changed=invoke(gw,request('request-0003',deterministic=True).model_copy(update={'prompt_version':'v2'}))
    assert not changed.cached and len(provider.calls)==2
    assert 'PRIVATE-SOURCE' not in client.get('/ai-gateway').text and 'Source 10' not in client.get('/ai-gateway').text
    with Session(app.state.engine) as db:
        assert all('PRIVATE-SOURCE' not in str(row.__dict__) and 'Source 10' not in str(row.__dict__) for row in db.scalars(select(AICall)))

@pytest.mark.parametrize('classification',['internal','pd'])
def test_sensitive_class_never_cached(client,classification):
    configure(client,data_class=classification)
    provider=Fixture([ok(),ok()]);gw=gateway(provider)
    for key in ['request-0001','request-0002']:
        result=invoke(gw,request(key,deterministic=True).model_copy(update={'data_class':classification}))
        assert not result.cached
    assert len(provider.calls)==2 and not gw.cache

@pytest.mark.parametrize('payload',[{'text':'Invented 99'},{'text':10},{'text':'Source 10','extra':'bad'}])
def test_invalid_output_still_charges_known_cost(client,payload):
    configure(client)
    result=invoke(gateway(Fixture([ProviderResult(payload=payload,cost='.1250')])),request())
    assert result.call['status']=='failed' and result.output is None
    assert result.call['actual_cost']=='0.1250' and ledgers()==[(1250,0)]*3

def test_retries_share_total_reservation_and_charge_failures(client):
    configure(client,retries=2)
    provider=Fixture([ProviderFailure('.2',True),ProviderFailure('.3',True),ok('.4')])
    result=invoke(gateway(provider),request())
    assert provider.calls==[Decimal('.3333'),Decimal('.4000'),Decimal('.5000')]
    assert result.call['status']=='completed' and result.call['attempts']==3
    assert result.call['actual_cost']=='0.9000' and ledgers()==[(9000,0)]*3

@pytest.mark.parametrize('failure',[RuntimeError('PRIVATE-EXCEPTION'), 'timeout'])
def test_unknown_billing_holds_reservation_until_manual_reconciliation(client,failure):
    configure(client,retries=1,timeout='.01')
    provider=Fixture([ProviderFailure('.2',True),failure]);result=invoke(gateway(provider),request())
    assert result.call['status']=='uncertain' and result.call['incurred_cost']=='0.2000'
    assert ledgers()==[(0,10000)]*3
    path=f"/ai-gateway/calls/{result.call['id']}/reconcile"
    assert client.post(path,json={'actual_cost':'.1','source_note':'Manual fixture evidence'}).status_code==422
    app.dependency_overrides[actor]=lambda:{**USER,'roles':['buyer']}
    assert client.post(path,json={'actual_cost':'.3','source_note':'Manual fixture evidence'}).status_code==403
    app.dependency_overrides[actor]=lambda:{**USER,'tenant_id':'foreign'}
    assert client.post(path,json={'actual_cost':'.3','source_note':'Manual fixture evidence'}).status_code==404
    app.dependency_overrides[actor]=lambda:USER
    assert client.post(path,json={'actual_cost':'.3','source_note':'Manual fixture evidence'}).status_code==200
    assert client.post(path,json={'actual_cost':'.3','source_note':'Manual fixture evidence'}).status_code==200
    assert ledgers()==[(3000,0)]*3
    assert 'PRIVATE-EXCEPTION' not in client.get('/ai-gateway').text

def test_overrun_is_recorded_and_blocks_next_reservation(client):
    configure(client,limit='1')
    provider=Fixture([ok('1.2')]);gw=gateway(provider)
    result=invoke(gw,request())
    assert result.call['status']=='failed' and result.call['failure_code']=='cost_overrun'
    assert result.call['actual_cost']=='1.2000' and ledgers()==[(12000,0)]*3
    with pytest.raises(HTTPException):invoke(gw,request('request-0002'))

def test_eighty_percent_alerts_deduplicated_and_settlement_idempotent(client):
    configure(client)
    gw=gateway(Fixture([ok('8'),ok('1')]))
    result=invoke(gw,request().model_copy(update={'estimated_cost':Decimal('8')}))
    invoke(gw,request('request-0002'))
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(AIBudgetAlert)).all())==3
        settle(db,'demo',result.call['id'],Decimal('8'),'completed');db.commit()
    assert ledgers()==[(90000,0)]*3

def test_route_changed_between_retries_stops_before_new_provider_call(client):
    configure(client,retries=1)
    class Changing(Fixture):
        async def invoke(self,request,model):
            with Session(app.state.engine) as db:
                route=db.scalar(select(AIRouteConfig));route.enabled=False;route.version+=1;db.commit()
            return await super().invoke(request,model)
    provider=Changing([ProviderFailure('.2',True)])
    result=invoke(gateway(provider),request())
    assert len(provider.calls)==1 and result.call['failure_code']=='route_changed'
    assert result.call['actual_cost']=='0.2000' and ledgers()==[(2000,0)]*3

def test_no_provider_adapter_and_disabled_routes_never_reserve(client):
    configure(client)
    with pytest.raises(PermissionError):invoke(Gateway(sessionmaker(bind=app.state.engine),{}),request())
    assert ledgers()==[]
    assert client.put('/ai-gateway/routes',json={'version':1,'task_code':'review_tagging','data_class':'public','enabled':False}).status_code==200
    with pytest.raises(PermissionError):invoke(gateway(Fixture([ok()])),request())
    assert ledgers()==[]

def test_provider_value_error_is_unknown_billing_not_zero_cost(client):
    configure(client)
    result=invoke(gateway(Fixture([ValueError('untrusted provider message')])),request())
    assert result.call['status']=='uncertain' and ledgers()==[(0,10000)]*3

def test_invalid_billing_contract_retains_reservation(client):
    configure(client)
    invalid=ok();invalid.cost=Decimal('NaN')
    result=invoke(gateway(Fixture([invalid])),request())
    assert result.call['status']=='uncertain' and ledgers()==[(0,10000)]*3

def test_reserve_rechecks_route_snapshot(client,monkeypatch):
    configure(client)
    import apps.api.services.ai_gateway as service
    original=service.reserve
    def changed(db,user,request,config,*args):
        route=db.scalar(select(AIRouteConfig));route.version+=1;route.enabled=False;db.flush()
        return original(db,user,request,config,*args)
    monkeypatch.setattr(service,'reserve',changed)
    provider=Fixture([ok()])
    with pytest.raises(HTTPException) as error:invoke(gateway(provider),request())
    assert error.value.status_code==409 and provider.calls==[] and ledgers()==[]

def test_reader_sees_only_own_user_usage(client):
    configure(client)
    invoke(gateway(Fixture([ok()])),request())
    app.dependency_overrides[actor]=lambda:{**USER,'roles':['buyer']}
    report=client.get('/ai-gateway').json()
    assert len(report['budgets'])==1 and report['budgets'][0]['scope']=='user'
    assert len(report['calls'])==1
    app.dependency_overrides[actor]=lambda:{**USER,'id':'other-user','roles':['buyer']}
    report=client.get('/ai-gateway').json()
    assert report['budgets']==[] and report['calls']==[]
