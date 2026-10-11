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
from apps.api.domains import design_reads,design,paged_lists
from apps.api.services import design_reads as service
AT=datetime(2026,10,6,12,tzinfo=timezone.utc)

def settings(identity='preset00',version=1):
    return {'composition':{'headline':'Заголовок','caption':'Ручной текст','layout':'portrait'},'preset':{'id':identity,'name':'Ручной пресет','background':'#FFFFFF','accent':'#112233','text_color':'#000000','font':'Arial','version':version}}

@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(paged_lists,'now',lambda:AT)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);Base.metadata.create_all(engine)
    actor={'id':'actor','tenant_id':'one','roles':['designer'],'demo':True};app=FastAPI();app.state.engine=engine;app.include_router(design_reads.router);app.include_router(design.router);app.dependency_overrides[security.actor]=lambda:actor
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

@pytest.mark.parametrize('route',['/design/projects-page','/design/assets-page','/design/presets-page'])
def test_tie_keyset_bounded_tenant_pageonly_queries_no_private_bodies_or_writes(app,route):
    client,engine,_=app;sql=[]
    def observe(_c,_cu,statement,_p,_ctx,_m):sql.append(statement)
    event.listen(engine,'before_cursor_execute',observe)
    try:
        first=client.get(route).json();second=client.get(route,params={'cursor':first['next_cursor']}).json()
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert len(first['items'])==25 and len(second['items'])==5 and not second['has_more'] and second['next_cursor'] is None
    ids=[item['id'] for item in first['items']+second['items']];assert len(set(ids))==30 and not any('foreign' in identity for identity in ids)
    assert first['as_of']==second['as_of'] and first['cursor_signed'] is False
    assert len(sql)<=8 and all(not s.lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for s in sql)
    joined=' '.join(sql).lower()
    for private in ['design_assets.data','design_assets.rights','design_assets.creator','design_projects.settings','design_projects.brief','design_projects.approved_by','skus.cost','skus.price']:
        assert private not in joined
    assert 'PRIVATE_' not in str(first)
    assert all('settings' not in item and 'brief' not in item for item in first['items'])

@pytest.mark.parametrize('role',['head','admin','designer','product_manager','analyst','buyer','logistician','finance','marketplace_manager','viewer'])
def test_real_design_read_acl_each_list_detail_and_original_image(app,role):
    client,_,actor=app;actor['roles']=[role];status=200 if 'design.read' in security.permissions(actor) else 403
    for path in ['/design/projects-page','/design/assets-page','/design/presets-page','/design-read/projects/project00','/design-read/assets/asset00','/design-read/presets/preset00','/design/assets/asset00/image']:
        assert client.get(path).status_code==status

@pytest.mark.parametrize('kind,identity',[('projects','project00-foreign'),('assets','asset00-foreign'),('presets','preset00-foreign')])
def test_exact_foreign404_and_auth_image_still_rechecks_tenant(app,kind,identity):
    client,_,_=app;assert client.get('/design-read/'+kind+'/'+identity).status_code==404
    assert client.get('/design/assets/asset00-foreign/image').status_code==404

@pytest.mark.parametrize('route',['/design/projects-page','/design/assets-page','/design/presets-page'])
def test_actor_scope_filters_bookmark_and_literal_search(app,route):
    client,_,actor=app;token=client.get(route,params={'limit':1}).json()['next_cursor']
    assert client.get(route,params={'cursor':token,'q':'100%_'}).status_code==422
    actor['tenant_id']='two';assert client.get(route,params={'cursor':token}).status_code==422
    actor['tenant_id']='one';actor['id']='other';assert client.get(route,params={'cursor':token}).status_code==422
    actor['id']='actor';actor['roles']=['head'];assert client.get(route,params={'cursor':token}).status_code==422
    assert len(client.get(route,params={'q':'100%_'}).json()['items'])==25
    assert client.get(route,params={'q':'100__'}).json()['items']==[]
    assert client.get(route,params={'q':' '*3}).status_code==422
    assert client.get(route,params={'q':'x'*121}).status_code==422
    assert client.get(route,params={'limit':101}).status_code==422


def test_sku_category_status_and_asset_kind_filters_are_actual_sources(app):
    client,engine,_=app
    with Session(engine) as db:
        db.execute(update(DesignProject).where(DesignProject.id=='project00').values(status='review'))
        db.add(DesignAsset(id='render-filter',tenant_id='one',sku_id='sku',name='Render filter',kind='render',rights='Legacy rights',data=b'legacy',width=100,height=100,sha256='a'*64,creator='fixture',created_at=AT-timedelta(days=1)))
        db.add(DesignAsset(id='future-render',tenant_id='one',sku_id='sku',name='Future render',kind='render',rights='Legacy rights',data=b'legacy',width=100,height=100,sha256='a'*64,creator='fixture',created_at=AT+timedelta(seconds=1)));db.commit()
    assert client.get('/design/projects-page',params={'status':'review','sku_id':'sku','category':'food'}).json()['items'][0]['id']=='project00'
    assert client.get('/design/projects-page',params={'category':'other'}).json()['items']==[]
    assert [item['id'] for item in client.get('/design/assets-page',params={'kind':'render'}).json()['items']]==['render-filter']
    assert client.get('/design/projects-page',params={'status':'wrong'}).status_code==422
    assert client.get('/design/assets-page',params={'kind':'jpeg'}).status_code==422


def test_foreign_and_wrong_sku_parents_redacted_no_image_or_frozen_foreign_preset(app):
    client,engine,_=app
    with Session(engine) as db:
        db.add(DesignAsset(id='malformed',tenant_id='one',sku_id='other',name='Malformed legacy',kind='render',rights='Legacy rights',data=b'legacy',width=100,height=100,sha256='a'*64,creator='fixture'))
        db.execute(update(DesignProject).where(DesignProject.id=='project00').values(preset_id='preset00-foreign',source_asset_id='asset00-foreign',result_asset_id='malformed'));db.commit()
    result=client.get('/design-read/projects/project00').json()
    assert result['preset_id'] is None and result['source_asset_id'] is None and result['result_asset_id'] is None
    assert result['image_url'] is None and result['settings']['preset'] is None and not result['parent_links_complete']
    with Session(engine) as db:
        db.add(DesignAsset(id='legacy-foreign-parent',tenant_id='one',sku_id='sku-foreign',name='Legacy asset',kind='source',rights='Legacy rights',data=b'legacy',width=100,height=100,sha256='a'*64,creator='fixture'));db.commit()
    result=client.get('/design-read/assets/legacy-foreign-parent').json();assert result['sku_id'] is None and result['sku_name'] is None and not result['parent_links_complete']


def test_exact_project_snapshot_current_preset_mismatch_and_no_invented_history(app):
    client,engine,_=app;result=client.get('/design-read/projects/project00')
    assert result.status_code==200 and result.headers['cache-control']=='no-store'
    assert result.json()['settings']==settings() and result.json()['brief']=='PRIVATE_BRIEF'
    assert result.json()['history']['available'] is False and result.json()['history']['reason']=='no_captured_history'
    assert result.json()['saved_preset_version']==1 and result.json()['preset_matches_current_version'] is True
    with Session(engine) as db:db.execute(update(BrandPreset).where(BrandPreset.id=='preset00').values(version=2));db.commit()
    result=client.get('/design-read/projects/project00').json();assert result['settings']['preset']['version']==1 and result['current_preset_version']==2 and result['preset_matches_current_version'] is False


def test_asset_detail_rights_manual_only_no_bytes_private_creator_and_safe_authenticated_url(app):
    client,engine,_=app;sql=[]
    def observe(_c,_cu,statement,_p,_ctx,_m):sql.append(statement)
    event.listen(engine,'before_cursor_execute',observe)
    try:response=client.get('/design-read/assets/asset00')
    finally:event.remove(engine,'before_cursor_execute',observe)
    assert response.status_code==200 and response.json()['rights_basis']=='manual_unverified_usage_statement'
    assert response.json()['image_url']=='/api/design/assets/asset00/image' and 'data' not in response.json() and 'creator' not in response.json()
    assert 'design_assets.data' not in ' '.join(sql).lower()
    assert service.image_url('id/?#')=='/api/design/assets/id%2F%3F%23/image'
    assert service.image_url('bad\n') is None

@pytest.mark.parametrize('fault',['bytes','keys','composition','preset'])
def test_explicit_detail_json_caps_structure_fail_no_partial_list_still_available(app,fault):
    client,engine,_=app;data=settings()
    if fault=='bytes':data['giant']='x'*(2*1024*1024+1)
    elif fault=='keys':data['layers']=[{'private':'not-supported'}]
    elif fault=='composition':data['composition']['layout']='html'
    else:data['preset']['background']='PRIVATE_BAD_TOKEN'
    with Session(engine) as db:db.execute(update(DesignProject).where(DesignProject.id=='project00').values(settings=data));db.commit()
    response=client.get('/design-read/projects/project00');assert response.status_code==422 and 'PRIVATE_BAD' not in response.text
    assert client.get('/design/projects-page').status_code==200


def test_presets_exact_current_parameters_and_response_bytecap(app,monkeypatch):
    client,_,_=app;result=client.get('/design-read/presets/preset00')
    assert result.json()['background']=='#FFFFFF' and result.json()['version']==1 and result.headers['cache-control']=='no-store'
    monkeypatch.setattr(service,'MAX_BYTES',20)
    assert client.get('/design-read/presets/preset00').status_code==422
    assert client.get('/design-read/assets/asset00').status_code==422
