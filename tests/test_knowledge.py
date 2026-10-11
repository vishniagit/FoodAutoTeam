import json
from datetime import timedelta
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import now,Audit
from apps.api.knowledge_models import KnowledgeDocument,KnowledgeVersion
from apps.api.services.knowledge import tokens,excerpt
from test_api import client,login


def body(**extra):
    today=now().date()
    return {'code':'receipt_rules','title':'Регламент приёмки','owner':'Команда качества','source_ref':'Ручной регламент, редакция команды',
        'effective_from':str(today-timedelta(days=5)),'review_on':str(today+timedelta(days=30)),
        'access_roles':['head','buyer','designer'],
        'sections':[{'key':'receipt','title':'Приёмка партии','text':'При приёмке проверить документы и целостность партии. При дефекте изолировать товар.'},
            {'key':'control','title':'Контроль документов','text':'Сверить срок годности и номер партии.'}],**extra}


def create(client,**extra):
    response=client.post('/knowledge',json=body(**extra));assert response.status_code==201,response.text
    return response.json()['document'],response.json()['content']


def append(client,document,**extra):
    payload=body(**extra);payload.pop('code')
    return client.post('/knowledge/'+document['id']+'/versions',json=payload|{'version':document['version']})


def test_exact_plaintext_citation_rank_and_version_details(client):
    login(client);document,version=create(client)
    result=client.get('/knowledge/search',params={'q':'приёмка партии'});assert result.status_code==200,result.text
    data=result.json();assert data['mode']=='local_lexical_sections' and not data['model_called'] and not data['external_sources_connected']
    first=data['results'][0];assert first['section_key']=='receipt' and first['version_id']==version['id']
    assert first['excerpt']['text'] in version['sections'][0]['text']
    detail=client.get(first['citation']['detail_path']);assert detail.status_code==200 and detail.json()['content']['content_hash']==first['content_hash']
    assert client.get('/knowledge/search',params={'q':'приемка партии'}).json()['results']==data['results']
    assert client.get('/knowledge/search',params={'q':'несуществующийтермин'}).json()['no_data']
    assert result.headers['cache-control']=='no-store'


def test_role_filtered_search_list_history_and_author_config(client):
    login(client);document,version=create(client,access_roles=['finance'])
    # Authors configure ACL through an explicit administrative endpoint, not retrieval.
    assert client.get('/knowledge/manage').json()[0]['id']==document['id']
    assert client.get('/knowledge/manage/'+document['id']).status_code==200
    assert client.get('/knowledge').json()==[]
    assert client.get('/knowledge/search',params={'q':'приёмка'}).json()['returned']==0
    login(client,'designer')
    assert client.get('/knowledge/manage').status_code==403
    assert client.get('/knowledge/'+document['id']+'/versions').status_code==404
    assert client.get('/knowledge/'+document['id']+'/versions/'+version['id']).status_code==404
    assert client.post('/knowledge',json=body(code='designer_rules')).status_code==403
    assert client.patch('/knowledge/'+document['id']+'/archive',json={'version':1,'archived':True}).status_code==403
    login(client,'finance')
    assert client.get('/knowledge').json()[0]['id']==document['id']
    assert client.get('/knowledge/search',params={'q':'приёмка'}).json()['returned']>0


def test_versions_immutable_cas_old_citation_remains_distinct(client):
    login(client);document,original=create(client)
    response=append(client,document,sections=[{'key':'new','title':'Новый порядок','text':'Текущая инструкция контроля карантина.'}]);assert response.status_code==201,response.text
    current=response.json();assert current['document']['version']==2 and current['content']['revision']==2
    assert current['content']['content_hash']!=original['content_hash']
    assert append(client,document).status_code==409
    old=client.get('/knowledge/'+document['id']+'/versions/'+original['id']).json()
    assert old['content']['sections']==original['sections'] and old['state']['current'] is False
    assert client.get('/knowledge/search',params={'q':'изолировать'}).json()['no_data']
    assert client.get('/knowledge/search',params={'q':'карантина'}).json()['results'][0]['version_id']==current['content']['id']
    assert len(client.get('/knowledge/'+document['id']+'/versions').json())==2


def test_acl_broadening_does_not_expose_old_restricted_versions_and_restriction_revokes(client):
    login(client);document,old=create(client,access_roles=['head'])
    new=append(client,document,access_roles=['head','designer']).json()
    login(client,'designer')
    rows=client.get('/knowledge/'+document['id']+'/versions').json();assert len(rows)==1 and rows[0]['id']==new['content']['id']
    assert client.get('/knowledge/'+document['id']+'/versions/'+old['id']).status_code==404
    login(client);restricted=append(client,new['document'],access_roles=['head']).json()
    assert restricted['document']['version']==3
    login(client,'designer')
    assert client.get('/knowledge').json()==[]
    assert client.get('/knowledge/'+document['id']+'/versions/'+new['content']['id']).status_code==404


def test_stale_future_and_archive_not_current_search_evidence(client):
    login(client);today=now().date()
    stale,_=create(client,review_on=str(today-timedelta(days=1)))
    assert client.get('/knowledge/search',params={'q':'приёмка'}).json()['results'][0]['stale']
    assert client.get('/knowledge/search',params={'q':'приёмка','include_stale':'false'}).json()['no_data']
    future,_=create(client,code='future_rules',effective_from=str(today+timedelta(days=1)),review_on=str(today+timedelta(days=3)))
    hits=client.get('/knowledge/search',params={'q':'приёмка'}).json()['results'];assert all(h['document_id']!=future['id'] for h in hits)
    path='/knowledge/'+stale['id']+'/archive'
    archived=client.patch(path,json={'version':1,'archived':True});assert archived.status_code==200
    assert client.patch(path,json={'version':1,'archived':False}).status_code==409
    assert client.get('/knowledge/search',params={'q':'приёмка'}).json()['no_data']
    assert all(d['id']!=stale['id'] for d in client.get('/knowledge').json())
    assert any(d['id']==stale['id'] for d in client.get('/knowledge',params={'include_archived':'true'}).json())
    assert append(client,archived.json()).status_code==422
    assert client.patch(path,json={'version':2,'archived':False}).status_code==200


def test_cross_tenant_and_wrong_document_version_no_metadata(client):
    login(client);document,version=create(client);other,other_version=create(client,code='other_rules')
    assert client.get('/knowledge/'+document['id']+'/versions/'+other_version['id']).status_code==404
    with Session(app.state.engine) as db:
        db.get(KnowledgeDocument,document['id']).tenant_id='foreign';db.get(KnowledgeVersion,version['id']).tenant_id='foreign';db.commit()
    assert all(d['id']!=document['id'] for d in client.get('/knowledge/manage').json())
    assert all(h['document_id']!=document['id'] for h in client.get('/knowledge/search',params={'q':'приёмка'}).json()['results'])
    assert client.get('/knowledge/manage/'+document['id']).status_code==404
    assert client.get('/knowledge/'+document['id']+'/versions/'+version['id']).status_code==404
    assert append(client,document).status_code==404


@pytest.mark.parametrize('extra',[
    {'access_roles':[]},{'access_roles':['unknown']},{'access_roles':['head','head']},
    {'sections':[]},{'sections':[{'key':'x','title':'OK','text':'abc'},{'key':'x','title':'OK','text':'abc'}]},
    {'sections':[{'key':'../file','title':'OK','text':'abc'}]},
    {'sections':[{'key':'ok','title':'  ','text':'  '}]},
    {'review_on':'2000-01-01'},{'source_ref':'  '},{'external_url':'http://127.0.0.1/secrets'},
    {'sections':[{'key':'ok','title':'OK','text':'a'*15001}]},
    {'sections':[{'key':'part_'+str(i),'title':'OK','text':'a'*15000} for i in range(7)]},
])
def test_bounded_bad_documents_rejected_without_mutation(client,extra):
    login(client);assert client.post('/knowledge',json=body(**extra)).status_code==422
    with Session(app.state.engine) as db:assert not db.scalars(select(KnowledgeDocument)).all()


def test_plaintext_markup_not_interpreted_and_duplicate_code(client):
    login(client);document,version=create(client,source_ref='https://example.invalid/source',sections=[{'key':'plain','title':'Ручной текст','text':'<script>alert(1)</script> — источник не выполняется.'}])
    assert client.post('/knowledge',json=body()).status_code==409
    read=client.get('/knowledge/'+document['id']+'/versions/'+version['id']).json()
    assert read['content']['sections'][0]['text'].startswith('<script>') and read['source_mode']=='manual_plaintext'
    # Transport is never invoked; source_ref is only a plain label, not an ingest URL.
    assert read['content']['source_ref']=='https://example.invalid/source'


def test_rollback_appending_version_and_acl_on_audit_failure(client,monkeypatch):
    login(client);document,version=create(client)
    def fail(*args,**kwargs):raise RuntimeError('audit failure')
    monkeypatch.setattr('apps.api.domains.knowledge.log',fail)
    with pytest.raises(RuntimeError,match='audit failure'):append(client,document,access_roles=['finance'])
    with Session(app.state.engine) as db:
        row=db.get(KnowledgeDocument,document['id']);assert row.version==1 and row.latest_revision==1 and row.current_version_id==version['id']
        assert 'designer' in row.access_roles and len(db.scalars(select(KnowledgeVersion)).all())==1


@pytest.mark.parametrize('params',[{'q':' '},{'q':'!!'},{'q':'word '*21},{'q':'word','limit':31},{'q':'word','limit':0}])
def test_search_input_bounds(client,params):
    login(client);assert client.get('/knowledge/search',params=params).status_code==422


def test_request_nonfinite_and_strict_cas_rejected(client):
    login(client);document,_=create(client)
    assert client.patch('/knowledge/'+document['id']+'/archive',json={'version':True,'archived':True}).status_code==422
    assert client.post('/knowledge',content=json.dumps(body(owner=float('nan'))),headers={'Content-Type':'application/json'}).status_code==422


def test_excerpt_offsets_and_token_normalization():
    assert tokens('ПРИЁМКА партии!')==['приемка','партии']
    text='a'*700+' приёмка партии '+'b'*700
    result=excerpt(text,['приемка']);assert text[result['start']:result['end']]==result['text']
    assert result['truncated_before'] and result['truncated_after'] and len(result['text'])<=360
