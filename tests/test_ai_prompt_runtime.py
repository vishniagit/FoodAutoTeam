import asyncio
import copy
from dataclasses import replace
from decimal import Decimal
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session,sessionmaker
from apps.api.main import app
from apps.api.models import Audit
from apps.api.security import actor
from apps.api.prompt_models import PromptFamily,PromptVersion
from apps.api.ai_models import AICall,AIMonthLedger
from apps.api.services.ai_gateway import Gateway,ProviderResult,user_key,digest
from apps.api.services.ai_prompt_runtime import PromptRuntime,PromptInvocation,resolve_binding,response_schema,render
from apps.api.services.prompts import fixtures
from test_api import client,login

USER={'id':'prompt-runtime-user','tenant_id':'demo','roles':['head']}


class LocalProvider:
    name='local_fixture';region='local'
    def __init__(self,payload=None):self.payload=payload or {'text':'Источник 10'};self.calls=[]
    async def invoke(self,request,model):
        self.calls.append((request.input_text,request.prompt_version,model))
        return ProviderResult(payload=self.payload,cost=Decimal('.1250'),tokens=4)


def setup(client,data_class='internal',activate=True):
    login(client);app.dependency_overrides[actor]=lambda:USER
    assert client.put('/ai-gateway/routes',json={'version':0,'task_code':'summary','data_class':data_class,'enabled':True}).status_code==200
    for scope,key in [('tenant','*'),('task','summary'),('user',user_key(USER['id']))]:
        assert client.put('/ai-gateway/budgets',json={'version':0,'scope':scope,'scope_key':key,'monthly_limit':'10'}).status_code==200
    result=client.post('/prompts',json={'code':'runtime_prompt','title':'Локальная сводка','task_code':'summary','data_class':data_class,
        'template':'Обобщи только источник: {{source}}. Верни JSON без новых чисел.',
        'output_schema':fixtures()['summary']['schema']});assert result.status_code==201,result.text
    created=result.json();version=created['prompt_version'];family=created['family']
    checked=evaluate(client,version)
    if activate:family=activate_version(client,family,version,checked)
    return family,version


def evaluate(client,version,**extra):
    result=client.post('/prompts/versions/'+version['id']+'/evaluate',json={'synthetic':True,**extra});assert result.status_code==201,result.text
    return result.json()


def activate_version(client,family,version,checked):
    result=client.post('/prompts/'+family['id']+'/activate',json={'version':family['version'],'prompt_version_id':version['id'],'eval_run_id':checked['id']})
    assert result.status_code==200,result.text
    return result.json()


def request(family,version,**extra):
    return PromptInvocation(family_id=family['id'],expected_version_id=version['id'],task_code='summary',
        data_class=family['data_class'],variables={'source':'SENSITIVE-RAW-SOURCE 10'},estimated_cost='1',
        allowed_numbers={Decimal(10)},idempotency_key='runtime-request-001',**extra)


def runtime(provider):return PromptRuntime(Gateway(sessionmaker(bind=app.state.engine),{'local_fixture':provider}))
def invoke(rt,req,user=USER):return asyncio.run(rt.invoke(user,req))


def test_bound_invocation_server_hash_schema_provenance_and_no_raw_persistence(client):
    family,version=setup(client);provider=LocalProvider();result=invoke(runtime(provider),request(family,version))
    assert result.gateway.call['status']=='completed' and result.gateway.output.model_dump()==provider.payload
    assert provider.calls[0][0]=='Обобщи только источник: SENSITIVE-RAW-SOURCE 10. Верни JSON без новых чисел.'
    assert provider.calls[0][1]==version['prompt_hash']==result.binding['prompt_hash']
    assert result.gateway.call['schema_hash']==result.binding['schema_hash']==digest(version['output_schema'])
    assert result.binding['version_id']==version['id'] and result.binding['activation_id'] and result.binding['eval_run_id']
    assert result.binding['production_accuracy'] is None
    with Session(app.state.engine) as db:
        call=db.scalars(select(AICall)).one();assert call.prompt_version==version['prompt_hash']
        assert 'SENSITIVE-RAW-SOURCE' not in str(call.__dict__) and 'Источник 10' not in str(call.__dict__)
        assert all('SENSITIVE-RAW-SOURCE' not in str(a.detail) for a in db.scalars(select(Audit)))


@pytest.mark.parametrize('change',[
    {'expected_version_id':'stale-version'}, {'expected_schema_hash':'a'*64},
    {'task_code':'customer_reply'}, {'data_class':'public'},
])
def test_request_binding_mismatch_no_provider_or_reservation(client,change):
    family,version=setup(client);provider=LocalProvider()
    req=request(family,version).model_copy(update=change)
    with pytest.raises(HTTPException) as error:invoke(runtime(provider),req)
    assert error.value.status_code==409 and not provider.calls
    with Session(app.state.engine) as db:assert not db.scalars(select(AICall)).all() and not db.scalars(select(AIMonthLedger)).all()


def test_missing_activation_and_activation_proof_rejected(client):
    family,version=setup(client,activate=False);provider=LocalProvider()
    with pytest.raises(HTTPException):invoke(runtime(provider),request(family,version))
    with Session(app.state.engine) as db:
        # A legacy/manual pointer alone cannot fabricate append-only activation.
        db.get(PromptFamily,family['id']).active_version_id=version['id'];db.commit()
    with pytest.raises(HTTPException):invoke(runtime(provider),request(family,version))
    assert provider.calls==[]


def test_latest_failed_run_blocks_previously_active_prompt(client):
    family,version=setup(client);provider=LocalProvider()
    failed=evaluate(client,version,provided_outputs={'summary_positive_control':{'text':'Invented 999'}})
    assert not failed['metrics']['passed']
    with pytest.raises(HTTPException):invoke(runtime(provider),request(family,version))
    assert not provider.calls


def test_config_change_requires_new_eval_and_explicit_reactivation(client):
    family,version=setup(client);provider=LocalProvider();rt=runtime(provider)
    assert client.put('/ai-gateway/routes',json={'version':1,'task_code':'summary','data_class':'internal','enabled':True,'model':'new-local-model'}).status_code==200
    with pytest.raises(HTTPException):invoke(rt,request(family,version))
    current=evaluate(client,version)
    with pytest.raises(HTTPException):invoke(rt,request(family,version))
    family=activate_version(client,family,version,current)
    result=invoke(rt,request(family,version));assert result.gateway.call['model']=='new-local-model' and len(provider.calls)==1


def test_repeated_successful_eval_requires_activation_of_latest_evidence(client):
    family,version=setup(client);provider=LocalProvider();checked=evaluate(client,version)
    with pytest.raises(HTTPException):invoke(runtime(provider),request(family,version))
    family=activate_version(client,family,version,checked)
    assert invoke(runtime(provider),request(family,version)).gateway.call['status']=='completed'


def test_changed_fixture_invalidates_binding(client,monkeypatch):
    family,version=setup(client);changed=copy.deepcopy(fixtures());changed['summary']['title']='Modified fixed suite'
    monkeypatch.setattr('apps.api.services.ai_prompt_runtime.fixtures',lambda:changed)
    with pytest.raises(HTTPException):invoke(runtime(LocalProvider()),request(family,version))


def test_foreign_tenant_family_and_foreign_version_cannot_resolve(client):
    family,version=setup(client);provider=LocalProvider()
    with pytest.raises(HTTPException) as error:invoke(runtime(provider),request(family,version),{**USER,'tenant_id':'foreign'})
    assert error.value.status_code==404
    with Session(app.state.engine) as db:
        db.get(PromptVersion,version['id']).tenant_id='foreign';db.commit()
    with pytest.raises(HTTPException):invoke(runtime(provider),request(family,version))
    assert not provider.calls


def test_corrupt_frozen_template_rejected(client):
    family,version=setup(client)
    with Session(app.state.engine) as db:
        db.get(PromptVersion,version['id']).template='Unapproved source template';db.commit()
    with pytest.raises(HTTPException):invoke(runtime(LocalProvider()),request(family,version))


@pytest.mark.parametrize('payload',[{'text':10},{'text':'Источник 10','extra':'bad'},{'text':'Invented 999'}])
def test_schema_and_grounding_failure_billed_without_output(client,payload):
    family,version=setup(client);provider=LocalProvider(payload);result=invoke(runtime(provider),request(family,version))
    assert result.gateway.call['status']=='failed' and result.gateway.output is None
    assert result.gateway.call['actual_cost']=='0.1250' and result.gateway.call['failure_code']=='output_validation_failed'


def test_literal_variable_rendering_is_not_recursive_or_executable():
    assert render('Literal {{source}}',{'source':'{{other}} {__import__("os")} $()'})=='Literal {{other}} {__import__("os")} $()'
    for template,variables in [('{{source}}',{}),('plain',{'source':'unused'}),('{{source.__class__}}',{}),('x'*19000+'{{source}}',{'source':'x'*2000})]:
        with pytest.raises(HTTPException):render(template,variables)


def test_dynamic_schema_optional_fields_aliases_and_exact_hash(client):
    family,version=setup(client)
    with Session(app.state.engine) as db:binding=resolve_binding(db,USER,request(family,version))
    frozen={'type':'object','additionalProperties':False,
        'required':['model_dump'],'properties':{'model_dump':{'type':'string'},'_optional':{'type':'integer','minimum':1}}}
    binding=replace(binding,schema=frozen,schema_hash=digest(frozen))
    schema=response_schema(binding)
    assert schema.model_json_schema()==binding.schema
    assert schema.model_validate({'model_dump':'literal'}).model_dump()=={'model_dump':'literal'}
    with pytest.raises(ValueError):schema.model_validate({'model_dump':'literal','_optional':True})
    with pytest.raises(ValueError):schema.model_validate({'model_dump':'literal','unknown':1})
    binding.schema['required']=[]
    with pytest.raises(HTTPException):response_schema(binding)


def test_activation_race_before_provider_is_closed_and_zero_cost(client,monkeypatch):
    family,version=setup(client);provider=LocalProvider();original=resolve_binding;count=0
    def changed(db,user,req):
        nonlocal count;count+=1
        if count==2:
            with Session(app.state.engine) as write:
                write.get(PromptFamily,family['id']).active_version_id=None;write.commit()
        return original(db,user,req)
    monkeypatch.setattr('apps.api.services.ai_prompt_runtime.resolve_binding',changed)
    result=invoke(runtime(provider),request(family,version))
    assert result.gateway.call['status']=='failed' and result.gateway.call['actual_cost']=='0.0000' and not provider.calls
    with Session(app.state.engine) as db:assert all(row.spent_units==row.reserved_units==0 for row in db.scalars(select(AIMonthLedger)))


def test_public_cache_respects_server_prompt_binding_and_idempotency(client):
    family,version=setup(client,data_class='public');provider=LocalProvider();rt=runtime(provider)
    first=invoke(rt,request(family,version,deterministic=True))
    second=invoke(rt,request(family,version,deterministic=True).model_copy(update={'idempotency_key':'runtime-request-002'}))
    assert second.gateway.cached and second.gateway.call['actual_cost']=='0.0000' and len(provider.calls)==1
    assert second.binding['prompt_hash']==first.binding['prompt_hash']
    assert invoke(rt,request(family,version,deterministic=True)).gateway.call['id']==first.gateway.call['id']


def test_external_provider_is_rejected_before_call(client):
    family,version=setup(client);provider=LocalProvider();provider.region='foreign'
    with pytest.raises(PermissionError):invoke(runtime(provider),request(family,version))
    assert not provider.calls


def test_activation_change_during_completed_fixture_withholds_output_preserves_cost(client):
    family,version=setup(client)
    class ChangedProvider(LocalProvider):
        async def invoke(self,request,model):
            result=await super().invoke(request,model)
            with Session(app.state.engine) as db:
                db.get(PromptFamily,family['id']).active_version_id=None;db.commit()
            return result
    provider=ChangedProvider()
    with pytest.raises(HTTPException):invoke(runtime(provider),request(family,version))
    with Session(app.state.engine) as db:
        call=db.scalars(select(AICall)).one();assert call.status=='completed' and call.actual_cost_units==1250
        assert all(row.spent_units==1250 and row.reserved_units==0 for row in db.scalars(select(AIMonthLedger)))
    assert len(provider.calls)==1


def test_cache_race_withholds_cached_result_and_closes_zero_cost_record(client,monkeypatch):
    family,version=setup(client,data_class='public');provider=LocalProvider();rt=runtime(provider)
    invoke(rt,request(family,version,deterministic=True))
    original=resolve_binding;count=0
    def changed(db,user,req):
        nonlocal count;count+=1
        if count==2:
            with Session(app.state.engine) as write:
                write.get(PromptFamily,family['id']).active_version_id=None;write.commit()
        return original(db,user,req)
    monkeypatch.setattr('apps.api.services.ai_prompt_runtime.resolve_binding',changed)
    with pytest.raises(HTTPException):invoke(rt,request(family,version,deterministic=True).model_copy(update={'idempotency_key':'runtime-request-002'}))
    assert len(provider.calls)==1
    with Session(app.state.engine) as db:
        calls=db.scalars(select(AICall)).all();assert len(calls)==2 and sum(row.actual_cost_units for row in calls)==1250
        assert all(row.reserved_units==0 for row in db.scalars(select(AIMonthLedger)))


def test_invocation_model_disallows_caller_prompt_schema_and_nonfinite_values():
    base={'family_id':'family','expected_version_id':'version','task_code':'summary','data_class':'public','estimated_cost':'1','idempotency_key':'request-001'}
    for extra in ({'template':'raw'},{'output_schema':{}},{'prompt_hash':'a'*64},{'variables':{'source':'x'*15001}},{'allowed_numbers':['NaN']},{'deterministic':1}):
        with pytest.raises(ValidationError):PromptInvocation(**(base|extra))
