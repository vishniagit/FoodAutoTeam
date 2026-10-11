from datetime import timedelta
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,func
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.models import Base,Task,SKU,Audit,now
from apps.api.knowledge_models import KnowledgeDocument,KnowledgeVersion
from apps.api.domains import assistant_tools,knowledge
from apps.api import security


@pytest.fixture
def tools():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for identity,tenant,role,status in [('mine','one','buyer','open'),('hidden','one','finance','open'),('foreign','two','buyer','open'),('done','one','buyer','done')]:
            db.add(Task(id=identity,tenant_id=tenant,role=role,title=identity,status=status,due_at=now()-timedelta(days=1)))
        for identity,tenant in [('visible','one'),('foreign','two')]:
            db.add(SKU(id=identity,tenant_id=tenant,code=identity,name='Товар секрет',category='Еда',stock=7,price=999,cost=333))
        for identity,tenant,roles,archived in [('public','one',['buyer'],False),('private','one',['finance'],False),('foreign','two',['buyer'],False),('archived','one',['buyer'],True)]:
            db.add(KnowledgeDocument(id=identity,tenant_id=tenant,code=identity,access_roles=roles,current_version_id=identity+'-v',archived=archived))
            db.add(KnowledgeVersion(id=identity+'-v',tenant_id=tenant,document_id=identity,revision=1,title='Товар руководство '+identity,owner='Owner',source_ref='manual:guide',effective_from=now().date()-timedelta(days=1),review_on=now().date()+timedelta(days=1),access_roles=roles,sections=[{'key':'intro','title':'Товар','text':'Товар проверяют перед приёмкой.'}],content_hash='a'*64,creator='head'))
        db.commit()
    app=FastAPI();app.state.engine=engine;app.include_router(assistant_tools.router);app.include_router(knowledge.router)
    user={'id':'buyer','tenant_id':'one','roles':['buyer'],'demo':False}
    app.dependency_overrides[security.actor]=lambda:user
    with TestClient(app) as client:yield client,engine,user
    engine.dispose()


def test_chain_tenant_role_scope_financial_redaction_and_private_audit(tools):
    client,engine,_=tools
    response=client.post('/assistant-tools/run',json={'tools':['tasks','catalog','knowledge'],'query':'Товар секрет'})
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    result=response.json();steps=result['steps']
    assert result['model_called'] is False and result['business_writes'] is False
    assert steps[0]['result']['open']==1 and steps[0]['result']['overdue']==1 and steps[0]['count']==2
    assert [row['id'] for row in steps[1]['result']['items']]==['visible']
    assert not {'price','cost','stock'} & steps[1]['result']['items'][0].keys()
    assert [row['document_id'] for row in steps[2]['result']['items']]==['public']
    with Session(engine) as db:
        audit=db.scalar(select(Audit).where(Audit.action=='assistant.tools_ran'))
        assert 'секрет' not in str(audit.detail) and 'приёмкой' not in str(audit.detail)
        assert len(audit.detail['query_hash'])==64
        assert db.get(SKU,'visible').version==1 and db.get(Task,'mine').version==1


def test_citation_detail_rechecks_current_acl(tools):
    client,engine,_=tools
    hit=client.post('/assistant-tools/run',json={'tools':['knowledge'],'query':'Товар'}).json()['steps'][0]['result']['items'][0]
    path=hit['citation']['detail_path']
    assert client.get(path).status_code==200
    with Session(engine) as db:
        db.get(KnowledgeDocument,'public').access_roles=['finance'];db.commit()
    assert client.get(path).status_code==404
    assert client.post('/assistant-tools/run',json={'tools':['knowledge'],'query':'Товар'}).json()['steps'][0]['result']['no_data'] is True


def test_denied_tool_rejects_whole_chain_without_audit(tools,monkeypatch):
    client,engine,user=tools
    monkeypatch.setitem(security.PERMISSIONS,'tasks_only',{'tasks.read'})
    user['roles']=['tasks_only']
    assert client.post('/assistant-tools/run',json={'tools':['tasks','catalog'],'query':'Товар'}).status_code==403
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Audit))==0


@pytest.mark.parametrize('body',[{'tools':['tasks','tasks']},{'tools':['sql'],'query':'select all'},{'tools':['catalog'],'query':'!!'}, {'tools':['tasks'],'limit':True},{'tools':['tasks'],'limit':1.0},{'tools':['tasks'],'limit':21},{'tools':['tasks'],'execute':'approve'}])
def test_tools_request_bounds(tools,body):
    assert tools[0].post('/assistant-tools/run',json=body).status_code==422


def test_history_owned_subject_tenant_and_allowlisted_metadata(tools):
    client,engine,user=tools
    client.post('/assistant-tools/run',json={'tools':['tasks']})
    with Session(engine) as db:
        row=db.scalar(select(Audit));row.detail={**row.detail,'query':'secret','answer':'private','steps':[{'tool':'tasks','count':2,'source':'token-secret','payload':'PII'},{'tool':'arbitrary_secret','count':1}]};db.commit()
    response=client.get('/assistant-tools/history')
    assert response.headers['cache-control']=='no-store' and len(response.json())==1
    assert 'secret' not in response.text and 'private' not in response.text and 'PII' not in response.text
    user['id']='other';assert client.get('/assistant-tools/history').json()==[]
    user['id']='buyer';user['tenant_id']='two';assert client.get('/assistant-tools/history').json()==[]


def test_audit_failure_rolls_back_chain_record(tools,monkeypatch):
    client,engine,_=tools
    original=assistant_tools.log
    def failed(db,*args,**kwargs):original(db,*args,**kwargs);db.flush();raise RuntimeError('Audit unavailable')
    monkeypatch.setattr(assistant_tools,'log',failed)
    with pytest.raises(RuntimeError):client.post('/assistant-tools/run',json={'tools':['tasks']})
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Audit))==0
        assert db.get(SKU,'visible').version==1


def test_catalog_limit_empty_and_knowledge_version_acl(tools):
    client,engine,_=tools
    with Session(engine) as db:
        db.get(KnowledgeVersion,'public-v').access_roles=['finance']
        db.add(SKU(tenant_id='one',code='extra',name='Товар второй',category='Еда',stock=1,price=100,cost=50));db.commit()
    data=client.post('/assistant-tools/run',json={'tools':['catalog','knowledge'],'query':'Товар','limit':1}).json()
    assert len(data['steps'][0]['result']['items'])==1 and data['steps'][0]['result']['truncated'] is True
    assert data['steps'][1]['result']['no_data'] is True
    assert client.post('/assistant-tools/run',json={'tools':['catalog'],'query':'несуществующий'}).json()['steps'][0]['result']['no_data'] is True
