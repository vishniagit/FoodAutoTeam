import json
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit
from apps.api.prompt_models import PromptFamily,PromptVersion,PromptEvalRun
from apps.api.services.prompts import fixtures,evaluate,validate_schema,bounded_json
from test_api import client,login


def body(task='summary',**extra):
    return {'code':'test_prompt','task_code':task,'data_class':'internal','title':'Синтетический контракт',
        'template':'Обобщи только подтверждённые данные источника. Верни JSON.',
        'output_schema':fixtures()[task]['schema'],'examples':[{'input':'synthetic only','output':{'text':'test'}}],**extra}


def setup(client,task='summary'):
    login(client);response=client.post('/prompts',json=body(task));assert response.status_code==201,response.text
    result=response.json();return result['family'],result['prompt_version']


def run(client,version,**extra):
    response=client.post('/prompts/versions/'+version['id']+'/evaluate',json={'synthetic':True,**extra})
    assert response.status_code==201,response.text
    return response.json()


def activate(client,family,version,evaluation,**extra):
    return client.post('/prompts/'+family['id']+'/activate',json={'version':family['version'],
        'prompt_version_id':version['id'],'eval_run_id':evaluation['id'],**extra})


@pytest.mark.parametrize('task',list(fixtures()))
def test_fixed_contracts_positive_negative_controls_and_altered_output_fail(task):
    suite=fixtures()[task];validate_schema(suite['schema']);metrics,cases,_=evaluate(task,suite['schema'])
    assert metrics['passed'] and metrics['cases_passed']==3 and metrics['production_accuracy'] is None
    assert not metrics['provider_called'] and any(not c['observed_valid'] for c in cases)
    positive=next(c for c in suite['cases'] if c['expect_valid'])
    changed,_,_=evaluate(task,suite['schema'],{positive['id']:{}})
    assert not changed['passed'] and changed['cases_passed']==2


def test_append_only_cas_and_hashes(client):
    family,version=setup(client);path='/prompts/'+family['id']+'/versions'
    assert client.post('/prompts',json=body()).status_code==409
    new=client.post(path,json={k:v for k,v in body().items() if k in ('template','output_schema','examples')}|{'version':1,'template':'Новый шаблон только с подтверждёнными данными.'})
    assert new.status_code==201,new.text
    assert new.json()['family']['version']==2 and new.json()['prompt_version']['revision']==2
    assert new.json()['prompt_version']['prompt_hash']!=version['prompt_hash']
    assert client.post(path,json={'version':1,'template':version['template'],'output_schema':version['output_schema']}).status_code==409
    rows=client.get(path).json();assert len(rows)==2 and rows[0]['template']==version['template']
    assert client.patch(path+'/'+version['id'],json={'template':'overwrite'}).status_code==404


def test_evaluation_activation_stale_cas_and_no_quality_claim(client):
    family,version=setup(client);evaluation=run(client,version)
    assert evaluation['metrics']['mode']=='offline_provided_synthetic_outputs'
    activated=activate(client,family,version,evaluation);assert activated.status_code==200,activated.text
    assert activated.json()['active_contract_current'] and not activated.json()['production_model_validated']
    assert activate(client,family,version,evaluation).status_code==409
    with Session(app.state.engine) as db:
        audits=db.scalars(select(Audit).where(Audit.action.like('prompt.%'))).all()
        assert all('template' not in a.detail and 'provided_outputs' not in a.detail for a in audits)


def test_latest_failed_run_invalidates_old_pass_and_active_reference(client):
    family,version=setup(client);good=run(client,version)
    active=activate(client,family,version,good).json()
    failed=run(client,version,provided_outputs={'summary_positive_control':{'text':'Invented total 999.'}})
    assert not failed['metrics']['passed']
    assert not client.get('/prompts').json()[0]['active_contract_current']
    assert activate(client,active,version,good).status_code==409
    assert activate(client,active,version,failed).status_code==409
    new=run(client,version);assert activate(client,active,version,new).status_code==200
    with Session(app.state.engine) as db:
        recorded=db.get(PromptEvalRun,failed['id'])
        assert '999' not in str(recorded.cases) and 'Invented' not in str(recorded.metrics)


def test_model_config_change_requires_new_eval(client):
    family,version=setup(client);evaluation=run(client,version)
    active=activate(client,family,version,evaluation).json()
    config=client.put('/ai-gateway/routes',json={'version':0,'task_code':'summary','data_class':'internal','model':'different-model','enabled':False})
    assert config.status_code==200,config.text
    assert not client.get('/prompts').json()[0]['active_contract_current']
    assert activate(client,active,version,evaluation).status_code==409
    current=run(client,version);assert current['config_fingerprint']!=evaluation['config_fingerprint']
    assert activate(client,active,version,current).status_code==200


def test_fixture_change_invalidates_old_evidence(client,monkeypatch):
    family,version=setup(client);evaluation=run(client,version)
    changed=fixtures();changed['summary']['title']='Changed fixture contract'
    monkeypatch.setattr('apps.api.domains.prompts.fixtures',lambda:changed)
    assert activate(client,family,version,evaluation).status_code==409


def test_roles_aggregate_visibility_and_sensitive_content(client):
    family,version=setup(client);run(client,version)
    login(client,'designer')
    assert client.get('/prompts').status_code==200
    assert 'template' not in str(client.get('/prompts').json())
    assert all(t['schema'] is None for t in client.get('/prompts/tasks').json())
    assert client.get('/prompts/'+family['id']+'/evals').status_code==200
    assert client.get('/prompts/'+family['id']+'/versions').status_code==403
    assert client.post('/prompts',json=body(code='other_prompt')).status_code==403
    assert client.post('/prompts/versions/'+version['id']+'/evaluate',json={'synthetic':True}).status_code==403


def test_cross_tenant_ids_never_resolve_or_activate(client):
    family,version=setup(client);evaluation=run(client,version)
    with Session(app.state.engine) as db:
        db.get(PromptFamily,family['id']).tenant_id='foreign'
        db.get(PromptVersion,version['id']).tenant_id='foreign'
        db.get(PromptEvalRun,evaluation['id']).tenant_id='foreign';db.commit()
    assert client.get('/prompts').json()==[]
    assert client.get('/prompts/'+family['id']+'/versions').status_code==404
    assert client.get('/prompts/'+family['id']+'/evals').status_code==404
    assert client.post('/prompts/versions/'+version['id']+'/evaluate',json={'synthetic':True}).status_code==404
    assert activate(client,family,version,evaluation).status_code==404


@pytest.mark.parametrize('schema',[{'type':[]},{'type':'object','additionalProperties':False,'required':[{}]},
    {'type':'object','additionalProperties':False,'required':['absent']},
    {'type':'object','additionalProperties':False,'properties':{'x':{'type':'string','enum':[{}]}}},
    {'type':'object','additionalProperties':False,'properties':{'x':{'type':'number','minimum':True}}},
    {'type':'object','additionalProperties':False,'properties':{'x':{'type':'string','pattern':'.*'}}}])
def test_bad_schema_rejected_without_records(client,schema):
    login(client);assert client.post('/prompts',json=body(output_schema=schema)).status_code==422
    with Session(app.state.engine) as db:assert not db.scalars(select(PromptFamily)).all()


def test_unknown_cases_synthetic_required_extra_fields_and_strict_version(client):
    family,version=setup(client);path='/prompts/versions/'+version['id']+'/evaluate'
    for payload in ({},{'synthetic':False},{'synthetic':True,'provider':'remote'},{'synthetic':True,'provided_outputs':{'unknown':{}}}):
        assert client.post(path,json=payload).status_code==422
    assert client.post('/prompts/'+family['id']+'/versions',json={'version':True,'template':version['template'],'output_schema':version['output_schema']}).status_code==422
    with Session(app.state.engine) as db:assert not db.scalars(select(PromptEvalRun)).all()


def test_corrupt_version_hash_never_evaluates_or_activates(client):
    family,version=setup(client);evaluation=run(client,version)
    with Session(app.state.engine) as db:
        row=db.get(PromptVersion,version['id']);row.template='Corrupted stored template';db.commit()
    assert client.post('/prompts/versions/'+version['id']+'/evaluate',json={'synthetic':True}).status_code==409
    assert activate(client,family,version,evaluation).status_code==409


def test_failed_audit_rolls_back_appended_version_and_cas(client,monkeypatch):
    family,version=setup(client)
    def fail(*args,**kwargs):raise RuntimeError('audit failed')
    monkeypatch.setattr('apps.api.domains.prompts.log',fail)
    with pytest.raises(RuntimeError,match='audit failed'):
        client.post('/prompts/'+family['id']+'/versions',json={'version':1,'template':'Rollback this immutable version','output_schema':version['output_schema']})
    with Session(app.state.engine) as db:
        persisted=db.get(PromptFamily,family['id']);assert persisted.version==1 and persisted.latest_revision==1
        assert len(db.scalars(select(PromptVersion)).all())==1


def test_nonfinite_and_deep_json_rejected():
    with pytest.raises(ValueError):bounded_json({'x':float('nan')},1000)
    with pytest.raises(ValueError):validate_schema({'type':'number','maximum':float('inf')})
    value={}
    for _ in range(14):value={'x':value}
    with pytest.raises(ValueError):bounded_json(value,10000)


def test_nonfinite_http_schema_is_validation_error(client):
    login(client)
    schema={'type':'object','additionalProperties':False,'properties':{'x':{'type':'number','minimum':float('nan')}}}
    response=client.post('/prompts',content=json.dumps(body(output_schema=schema)),headers={'Content-Type':'application/json'})
    assert response.status_code==422
