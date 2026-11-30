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
    response=client.post('/v3/team/knowledge',json=body(**extra));assert response.status_code==201,response.text
    return response.json()['document'],response.json()['content']


def append(client,document,**extra):
    payload=body(**extra);payload.pop('code')
    return client.post(f'/v3/team/knowledge/{document['id']}/versions',json=payload|{'version':document['version']})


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
    login(client);assert client.post('/v3/team/knowledge',json=body(**extra)).status_code==422
    with Session(app.state.engine) as db:assert not db.scalars(select(KnowledgeDocument)).all()


def test_plaintext_markup_not_interpreted_and_duplicate_code(client):
    login(client);document,version=create(client,source_ref='https://example.invalid/source',sections=[{'key':'plain','title':'Ручной текст','text':'<script>alert(1)</script> — источник не выполняется.'}])
    assert client.post('/v3/team/knowledge',json=body()).status_code==409
    read=client.get(f'/v3/team/knowledge/{document['id']}/versions/{version['id']}').json()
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


def test_request_nonfinite_and_strict_cas_rejected(client):
    login(client);document,_=create(client)
    assert client.patch(f'/v3/team/knowledge/{document['id']}/archive',json={'version':True,'archived':True}).status_code==422
    assert client.post('/v3/team/knowledge',content=json.dumps(body(owner=float('nan'))),headers={'Content-Type':'application/json'}).status_code==422


def test_excerpt_offsets_and_token_normalization():
    assert tokens('ПРИЁМКА партии!')==['приемка','партии']
    text='a'*700+' приёмка партии '+'b'*700
    result=excerpt(text,['приемка']);assert text[result['start']:result['end']]==result['text']
    assert result['truncated_before'] and result['truncated_after'] and len(result['text'])<=360
