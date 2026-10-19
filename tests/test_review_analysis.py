from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.domains.review_analysis import router
from apps.api.models import Base, SKU, Task
from apps.api.workspace_models import Idea, Review
from apps.api.review_analysis_models import ReviewAnalysis, ReviewIdeaLink
from apps.api.security import actor


@pytest.fixture
def analysis():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app=FastAPI();app.state.engine=engine;app.include_router(router)
    identity={'id':'test-user','roles':['head'],'tenant_id':'one','demo':False}
    app.dependency_overrides[actor]=lambda:identity
    with Session(engine) as db:
        for tenant in ('one','two'):
            db.add(SKU(id='sku-'+tenant,tenant_id=tenant,code='SKU',name='Product',category='Food',stock=1,price=100,cost=30))
        values=[('a','Плохая упаковка, доставка повредила пакет',2,False),
                ('b','Вкус отличный',5,False),('c','Непонятный комментарий',3,False),
                ('d','После продукта аллергия',1,True)]
        for identity_value,text,rating,safety in values:
            db.add(Review(id=identity_value,tenant_id='one',sku_id='sku-one',channel='WB',source_id=identity_value,
                text=text,rating=rating,safety_flag=safety))
        db.add(Review(id='foreign',tenant_id='two',sku_id='sku-two',channel='WB',source_id='foreign',text='упаковка',rating=1,safety_flag=True))
        db.commit()
    with TestClient(app) as client:yield client,engine,identity
    engine.dispose()


def run(analysis, **body):
    c,_,_=analysis
    result=c.post('/review-analysis/runs',json=body)
    assert result.status_code==201,result.text
    return result.json()


def idea_body(cluster):
    return {'cluster_id':cluster['id'],'title':'Improve package','concept':'Research stronger packaging',
        'price':'100','cost':'30','fees_pct':'20','min_margin_pct':'15'}


def test_lexical_topics_priority_ratings_evidence_and_coverage(analysis):
    row=run(analysis)
    result=row['result'];clusters=result['clusters']
    assert clusters[0]['topic']=='safety' and clusters[0]['safety_count']==1
    assert result['selected_count']==4 and result['matched_count']==3 and result['unmatched_count']==1
    assert not result['ai_used']
    package=next(c for c in clusters if c['topic']=='packaging')
    assert package['count']==1 and package['negative_count']==1 and package['average_rating']=='2.00'
    assert package['evidence'][0]['quote']=='Плохая упаковка, доставка повредила пакет'
    assert package['evidence'][0]['matched_terms']==['упаков','пакет']
    # One review can match delivery and packaging; coverage counts it once.
    assert sum(c['count'] for c in clusters)>result['matched_count']
    assert all('foreign' not in c['review_ids'] for c in clusters)


def test_reproducible_deduplicated_snapshots_survive_source_edit(analysis):
    c,engine,_=analysis
    first=run(analysis);second=run(analysis)
    assert second['id']==first['id'] and second['unchanged']
    with Session(engine) as db:
        r=db.get(Review,'a');r.text='Другой вкус';r.version+=1;db.commit()
    assert c.get(f"/review-analysis/runs/{first['id']}/replay").json()['matches']
    changed=run(analysis)
    assert changed['id']!=first['id']


def test_lexicon_versions_validation_and_old_snapshots(analysis):
    c,_,_=analysis
    first=run(analysis)
    body={'version':0,'source':'Manual vocabulary','topics':[{'key':'unknown','name':'Комментарий','terms':['коммент']}]}
    result=c.put('/review-analysis/lexicon',json=body)
    assert result.status_code==200,result.text
    assert result.json()['version']==1
    assert c.put('/review-analysis/lexicon',json=body).status_code==409
    changed=run(analysis)
    assert changed['lexicon']['version']==1
    assert any(cluster['topic']=='unknown' for cluster in changed['result']['clusters'])
    assert c.get(f"/review-analysis/runs/{first['id']}/replay").json()['matches']
    assert c.put('/review-analysis/lexicon',json={**body,'version':1,'topics':[{'key':'safety','name':'Unsafe','terms':['пакет']}]}).status_code==422
    assert c.put('/review-analysis/lexicon',json={**body,'version':1,'topics':[{'key':'same','name':'Same','terms':['Ёж','еж']}]}).status_code==422


def test_create_draft_idea_with_manual_economics_and_source_link_idempotently(analysis):
    c,engine,_=analysis
    row=run(analysis)
    cluster=next(cluster for cluster in row['result']['clusters'] if cluster['topic']=='packaging')
    body=idea_body(cluster)
    result=c.post(f"/review-analysis/runs/{row['id']}/ideas",json=body)
    assert result.status_code==201,result.text
    response=c.post(f"/review-analysis/runs/{row['id']}/ideas",json=body)
    assert response.json()['idea_id']==result.json()['idea_id'] and response.json()['unchanged']
    response=c.post(f"/review-analysis/runs/{row['id']}/ideas",json={**body,'request_id':'review-transport-request'})
    assert response.json()['idea_id']==result.json()['idea_id'] and response.json()['unchanged']
    assert c.post(f"/review-analysis/runs/{row['id']}/ideas",json={**body,'price':'120'}).status_code==409
    with Session(engine) as db:
        idea=db.get(Idea,result.json()['idea_id'])
        assert idea.status=='draft' and 'Плохая упаковка' in idea.concept and row['id'] in idea.concept
        assert str(idea.cost)=='30.00'
        assert db.scalar(select(func.count()).select_from(ReviewIdeaLink))==1
        assert db.scalar(select(func.count()).select_from(Task))==0


def test_no_implicit_financials_or_nonexistent_cluster(analysis):
    c,_,_=analysis
    row=run(analysis);body=idea_body(row['result']['clusters'][0])
    path=f"/review-analysis/runs/{row['id']}/ideas"
    del body['cost'];assert c.post(path,json=body).status_code==422
    body=idea_body(row['result']['clusters'][0]);del body['fees_pct']
    assert c.post(path,json=body).status_code==422
    assert c.post(path,json={**idea_body(row['result']['clusters'][0]),'cluster_id':'absent'}).status_code==404


def test_quotes_are_bounded_and_contact_data_scrubbed(analysis):
    c,engine,_=analysis
    with Session(engine) as db:
        db.get(Review,'a').text='упаковка '+('длинный текст '*200)+' test@example.com'
        db.commit()
    row=run(analysis)
    package=next(cluster for cluster in row['result']['clusters'] if cluster['topic']=='packaging')
    assert len(package['evidence'][0]['quote'])<=160
    with Session(engine) as db:
        saved=db.get(ReviewAnalysis,row['id'])
        assert 'test@example.com' not in str(saved.input_snapshot)
        assert '[EMAIL]' in str(saved.input_snapshot)


def test_bounded_selection_and_permissions_tenant_isolation(analysis):
    c,_,identity=analysis
    row=run(analysis,limit=1)
    assert row['result']['truncated_selection'] and row['result']['selected_count']==1
    identity['roles']=['buyer']
    all_reviews=run(analysis)
    body=idea_body(all_reviews['result']['clusters'][0])
    assert c.post(f"/review-analysis/runs/{all_reviews['id']}/ideas",json=body).status_code==403
    identity['tenant_id']='two';identity['roles']=['head']
    assert c.get('/review-analysis/runs').json()==[]
    assert c.get(f"/review-analysis/runs/{row['id']}/replay").status_code==404
    assert c.post('/review-analysis/runs',json={'sku_id':'sku-one'}).status_code==404
    assert c.post(f"/review-analysis/runs/{row['id']}/ideas",json=body).status_code==404
    assert c.get('/review-analysis/lexicon').json()['version']==0
    identity['roles']=['viewer']
    assert c.get('/review-analysis/runs').status_code==200
    assert c.post('/review-analysis/runs',json={}).status_code==403


def test_literal_matching_does_not_fabricate_sentiment_or_execute_regex(analysis):
    c,engine,_=analysis
    with Session(engine) as db:
        db.get(Review,'a').text='Не дорогой товар';db.get(Review,'a').rating=5
        db.commit()
    row=run(analysis)
    price=next(cluster for cluster in row['result']['clusters'] if cluster['topic']=='price')
    assert price['negative_count']==0 and price['average_rating']=='5.00'
    body={'version':0,'source':'Literal-only test','topics':[{'key':'regex','name':'Regex literal','terms':['.*']} ]}
    assert c.put('/review-analysis/lexicon',json=body).status_code==200
    new=run(analysis)
    assert not any(cluster['topic']=='regex' for cluster in new['result']['clusters'])


def test_safety_cluster_idea_does_not_close_existing_review_or_create_committee_task(analysis):
    c,engine,_=analysis
    row=run(analysis);cluster=row['result']['clusters'][0]
    result=c.post(f"/review-analysis/runs/{row['id']}/ideas",json=idea_body(cluster))
    assert result.status_code==201,result.text
    with Session(engine) as db:
        idea=db.get(Idea,result.json()['idea_id'])
        assert 'требуется отдельная проверка' in idea.concept and idea.status=='draft'
        assert db.get(Review,'d').safety_flag and db.get(Review,'d').version==1
        assert db.scalar(select(func.count()).select_from(Task))==0
