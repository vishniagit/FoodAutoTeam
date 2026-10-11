from datetime import datetime,timezone,timedelta
from decimal import Decimal
from types import SimpleNamespace
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,event,update
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import SKU
from apps.api.workspace_models import Review,ContentCard,Idea
from apps.api.domains import growth_reads,growth
from apps.api.services import growth_reads as service

AT=datetime(2026,10,6,12,tzinfo=timezone.utc)
FIELDS={key:'0.5' for key in service.WEIGHTS}

@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(service,'now',lambda:AT)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    for model in (SKU,Review,ContentCard,Idea):model.__table__.create(engine)
    user={'id':'reader','tenant_id':'one','roles':['head'],'demo':True}
    with Session(engine) as db:
        for tenant,suffix in [('one',''),('other','-foreign')]:
            db.add(SKU(id='sku'+suffix,tenant_id=tenant,code='КОД',name='Название',category='other',stock=1,price=100,cost=77))
            for index in range(30):
                common={'tenant_id':tenant,'created_at':AT-timedelta(days=1),'updated_at':AT-timedelta(hours=1),'version':1}
                db.add(Review(id='review'+str(index)+suffix,sku_id='sku'+suffix,channel='WB',source_id=str(index),text='Отзыв100%_ '+('x'*300),rating=1,status='escalated',safety_flag=True,draft='PRIVATE_DRAFT',**common))
                db.add(ContentCard(id='card'+str(index)+suffix,sku_id='sku'+suffix,channel='WB',title='Карточка100%_',description='PRIVATE_DESCRIPTION',facts={'attribute':'PRIVATE_FACTS'},status='draft',approved_by='PRIVATE_ACTOR',**common))
                db.add(Idea(id='idea'+str(index)+suffix,title='Идея100%_',concept='PRIVATE_CONCEPT',price=Decimal('100.01'),cost=Decimal('20.02'),fees_pct=Decimal('30.00'),min_margin_pct=Decimal('20.00'),components=FIELDS,status='draft',reason='PRIVATE_REASON',**common))
        db.commit()
    app=FastAPI();app.state.engine=engine;app.include_router(growth_reads.router);app.dependency_overrides[security.actor]=lambda:user
    with TestClient(app) as client:yield client,engine,user
    engine.dispose()

@pytest.mark.parametrize('kind',['reviews','content-cards','ideas'])
def test_page25_ties_cursor_summary_no_privatefields_or_writes(app,kind):
    client,engine,_=app;sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:
        first=client.get('/'+kind+'-page').json();second=client.get('/'+kind+'-page',params={'cursor':first['next_cursor']}).json()
        summary=client.get('/growth-read/'+kind+'/summary').json()
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert len(first['items'])==25 and len(second['items'])==5 and second['next_cursor'] is None and not second['has_more']
    assert len({item['id'] for item in first['items']+second['items']})==30
    assert not any('foreign' in item['id'] for item in first['items']) and 'PRIVATE_' not in str(first)
    assert first['as_of']==second['as_of'] and summary['total']==30 and summary['trend'] is None
    assert len(sql)==3 and not any(s.lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for s in sql)
    statements=' '.join(sql).lower()
    for forbidden in ('reviews.draft','content_cards.description','content_cards.facts','content_cards.approved_by','ideas.concept','ideas.components','ideas.cost','ideas.price','skus.cost','skus.price'):
        assert forbidden not in statements
    if kind=='reviews':assert all(len(item['excerpt'])<=200 for item in first['items']) and 'substr(reviews.text' in statements

@pytest.mark.parametrize('kind,right',[('reviews','reviews.read'),('content-cards','content.read'),('ideas','ideas.read')])
@pytest.mark.parametrize('role',['head','admin','product_manager','buyer','logistician','designer','marketplace_manager','finance','analyst','viewer'])
def test_original_acl_every_role_all_read_routes(app,kind,right,role):
    client,_,user=app;user['roles']=[role];allowed=right in security.permissions(user)
    identity={'reviews':'review0','content-cards':'card0','ideas':'idea0'}[kind]
    for route in ('/'+kind+'-page','/growth-read/'+kind+'/summary','/growth-read/'+kind+'/'+identity):assert client.get(route).status_code==(200 if allowed else 403)

@pytest.mark.parametrize('kind',['reviews','content-cards','ideas'])
def test_cursor_scope_literal_unicode_filters_and_caps(app,kind):
    client,_,user=app;route='/'+kind+'-page';data=client.get(route,params={'q':'100%_','limit':1}).json();assert data['has_more']
    assert client.get(route,params={'q':'100__'}).json()['items']==[]
    assert client.get(route,params={'q':'100%_','cursor':data['next_cursor']}).status_code==200
    assert client.get(route,params={'q':'another','cursor':data['next_cursor']}).status_code==422
    user['id']='changed';assert client.get(route,params={'q':'100%_','cursor':data['next_cursor']}).status_code==422
    for params in ({'q':' '*3},{'q':'x'*121},{'limit':101},{'status':'unknown'},{'channel':'other'},{'cursor':'invalid!'}):assert client.get(route,params=params).status_code==422

@pytest.mark.parametrize('kind,model,identity',[('reviews',Review,'review0'),('content-cards',ContentCard,'card0')])
def test_foreign_parent_labels_hidden_but_owned_object_remains_visible(app,kind,model,identity):
    client,engine,_=app
    with engine.begin() as conn:conn.execute(update(model).where(model.id==identity).values(sku_id='sku-foreign'))
    data=client.get('/growth-read/'+kind+'/'+identity).json()
    assert data['parent_available'] is False and data['sku_name'] is None and data['sku_code'] is None and data['sku_version'] is None
    assert client.get('/growth-read/'+kind+'/'+identity+'-foreign').status_code==404

def test_scrub_exact_and_registered_safety_not_changed(app):
    client,engine,_=app
    with engine.begin() as conn:conn.execute(update(Review).where(Review.id=='review0').values(text='Ответ test@example.com +7 999 123 45 67',draft='test@example.com'))
    data=client.get('/growth-read/reviews/review0').json()
    assert data['text']=='Ответ [EMAIL] [PHONE]' and data['draft']=='[EMAIL]' and data['safety_flag'] is True and data['status']=='escalated'

@pytest.mark.parametrize('kind,model,identity,column',[('reviews',Review,'review0','text'),('content-cards',ContentCard,'card0','facts'),('ideas',Idea,'idea0','components')])
def test_exact_sql_case_before_transfer_oversized_missing_not_zero(app,kind,model,identity,column):
    client,engine,_=app;value='x'*100000 if column=='text' else {'PRIVATE_OVERSIZE':'x'*2200000}
    with engine.begin() as conn:conn.execute(update(model).where(model.id==identity).values(**{column:value}))
    sql=[]
    def observe(_c,_cu,s,_p,_ctx,_m):sql.append(s)
    event.listen(engine,'before_cursor_execute',observe)
    try:data=client.get('/growth-read/'+kind+'/'+identity).json()
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert data[column] is None and column in data['missing_reasons'] and 'PRIVATE_OVERSIZE' not in str(data)
    assert 'CASE WHEN' in sql[0] and len(sql)==1
    if kind=='ideas':assert data['score'] is None

def test_idea_exact_original_decimal_estimates_deliberate_acl_missing_scores_and_corrupt_zero_price(app):
    client,engine,user=app;user['roles']=['product_manager'];assert 'finance.read' not in security.permissions(user)
    data=client.get('/growth-read/ideas/idea0').json()
    original=growth.idea_dict(SimpleNamespace(id='id',title='t',concept='c',status='draft',reason='',version=1,components=FIELDS,price=Decimal('100.01'),cost=Decimal('20.02'),fees_pct=Decimal('30'),min_margin_pct=Decimal('20')))
    assert data['economics']==original['economics'] and data['score']==original['score'] and data['cost']=='20.02'
    with engine.begin() as conn:conn.execute(update(Idea).where(Idea.id=='idea0').values(components={},price=0))
    data=client.get('/growth-read/ideas/idea0').json();assert data['economics'] is None and data['score'] is None and data['missing_reasons']['economics']=='invalid_registered_economics'
    with engine.begin() as conn:conn.execute(update(Idea).where(Idea.id=='idea0').values(price=100))
    data=client.get('/growth-read/ideas/idea0').json();assert data['economics'] is not None and data['score'] is None and data['missing_reasons']['score']=='incomplete_registered_components'

def test_current_sql_summary_unknown_status_not_guessed(app):
    client,engine,_=app
    with engine.begin() as conn:conn.execute(update(ContentCard).where(ContentCard.id=='card0').values(status='unrecognized'))
    data=client.get('/growth-read/content-cards/summary').json();assert data['total']==30 and data['by_status']['draft']==29 and data['unknown_status_count']==1
    assert client.get('/ideas-page',params={'sku_id':'sku'}).status_code==422


@pytest.mark.parametrize('price',[0,float('inf'),1e100],ids=['zero','infinite','overflow'])
def test_corrupt_numeric_economics_sql_guard_null_before_decimal_conversion(app,price):
    client,engine,_=app
    with engine.begin() as conn:conn.execute(update(Idea).where(Idea.id=='idea0').values(price=price))
    response=client.get('/growth-read/ideas/idea0');assert response.status_code==200
    assert response.json()['economics'] is None and response.json()['price'] is None
    assert response.json()['missing_reasons']['economics']=='invalid_registered_economics'
