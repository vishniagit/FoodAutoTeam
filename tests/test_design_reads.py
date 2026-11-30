from datetime import datetime,timedelta,timezone
from decimal import Decimal
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine,event,update
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api import security
from apps.api.models import Base,SKU
from apps.api.workspace_models import BrandPreset,DesignAsset,DesignProject
from apps.api.domains import design,paged_lists
from apps.api.domains.platform_v3.design import router as platform_design
from apps.api.services import design_reads as service
AT=datetime(2026,10,6,12,tzinfo=timezone.utc)

def settings(identity='preset00',version=1):
    return {'composition':{'headline':'Заголовок','caption':'Ручной текст','layout':'portrait'},'preset':{'id':identity,'name':'Ручной пресет','background':'#FFFFFF','accent':'#112233','text_color':'#000000','font':'Arial','version':version}}

@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(paged_lists,'now',lambda:AT)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);Base.metadata.create_all(engine)
    actor={'id':'actor','tenant_id':'one','roles':['designer'],'demo':True};app=FastAPI();app.state.engine=engine;app.include_router(platform_design, prefix='/v3');app.include_router(design.compat_router);app.dependency_overrides[security.actor]=lambda:actor
    with Session(engine) as db:
        for tenant,suffix in [('one',''),('two','-foreign')]:
            db.add(SKU(id='sku'+suffix,tenant_id=tenant,code='SKU100%_'+suffix,name='Товар'+suffix,category='food',stock=10,price=Decimal('100'),cost=Decimal('20')))
            db.add(SKU(id='other'+suffix,tenant_id=tenant,code='OTHER'+suffix,name='Другая категория',category='other',stock=1,price=Decimal('100'),cost=Decimal('20')))
            for index in range(30):
                identity=f'{index:02}'+suffix;created=AT-timedelta(days=1)
                db.add(BrandPreset(id='preset'+identity,tenant_id=tenant,name='Пресет100%_'+identity,background='#FFFFFF',accent='#112233',text_color='#000000',font='Arial',created_at=created))
                db.add(DesignAsset(id='asset'+identity,tenant_id=tenant,sku_id='sku'+suffix,name='Фото100%_'+identity,kind='source',rights='PRIVATE_RIGHTS',data=b'PRIVATE_IMAGE_BYTES',width=1200,height=1500,sha256='a'*64,creator='PRIVATE_ACTOR',created_at=created))
                db.add(DesignProject(id='project'+identity,tenant_id=tenant,sku_id='sku'+suffix,preset_id='preset'+identity,source_asset_id='asset'+identity,result_asset_id='asset'+identity,title='Проект100%_'+identity,brief='PRIVATE_BRIEF',settings=settings('preset'+identity),approved_by='PRIVATE_ACTOR',status='draft',created_at=created))
        db.commit()
    with TestClient(app) as client:yield client,engine,actor
    engine.dispose()

ROUTE = '/v3/design/assets'

def test_tie_keyset_bounded_tenant_pageonly_queries_no_private_bodies_or_writes(app):
    client,engine,_=app;sql=[]
    def observe(_c,_cu,statement,_p,_ctx,_m):sql.append(statement)
    event.listen(engine,'before_cursor_execute',observe)
    try:
        first=client.get(ROUTE,params={'sku_id':'sku','limit':25}).json();second=client.get(ROUTE,params={'sku_id':'sku','limit':25,'cursor':first['next_cursor']}).json()
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert len(first['items'])==25 and len(second['items'])==5 and not second['has_more'] and second['next_cursor'] is None
    ids=[item['id'] for item in first['items']+second['items']];assert len(set(ids))==30 and not any('foreign' in identity for identity in ids)
    assert len(sql)<=8 and all(not s.lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for s in sql)
    joined=' '.join(sql).lower()
    for private in ['design_assets.data','design_assets.rights','design_assets.creator','design_projects.settings','design_projects.brief','design_projects.approved_by','skus.cost','skus.price']:
        assert private not in joined
    assert 'PRIVATE_' not in str(first)
    assert all('settings' not in item and 'brief' not in item for item in first['items'])

@pytest.mark.parametrize('role',['head','admin','designer','product_manager','analyst','buyer','logistician','finance','marketplace_manager','viewer'])
def test_real_design_read_acl_each_list_detail_and_original_image(app,role):
    client,_,actor=app;actor['roles']=[role];status=200 if 'design.read' in security.permissions(actor) else 403
    for path in [ROUTE+'?sku_id=sku',ROUTE+'/asset00',ROUTE+'/asset00/image','/design/assets/asset00/image']:
        assert client.get(path).status_code==status


def test_exact_foreign404_and_auth_image_still_rechecks_tenant(app):
    client,_,_=app
    assert client.get(ROUTE+'/asset00-foreign').status_code==404
    assert client.get(ROUTE+'/asset00-foreign/image').status_code==404
    assert client.get('/design/assets/asset00-foreign/image').status_code==404


def test_actor_scope_filters_bookmark(app):
    client,_,person=app
    params={'sku_id':'sku','limit':1}
    token=client.get(ROUTE,params=params).json()['next_cursor']
    assert client.get(ROUTE,params={**params,'sku_id':'other','cursor':token}).status_code==422
    person['tenant_id']='two'
    assert client.get(ROUTE,params={**params,'cursor':token}).status_code in (404,422)
    person['tenant_id']='one';person['id']='other'
    assert client.get(ROUTE,params={**params,'cursor':token}).status_code==422
    person['id']='actor';person['roles']=['head']
    assert client.get(ROUTE,params={**params,'cursor':token}).status_code==422
    assert client.get(ROUTE,params={**params,'limit':101}).status_code==422
