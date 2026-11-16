"""N11: local projections, ACL and existing packaging CAS/audit. Sockets denied."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy.orm import Session
from sqlalchemy import select
import pytest
from test_platform_ops import offline, client as ops_client  # noqa: F401
from test_platform_new_products import client, seed  # noqa: F401
from apps.api.domains.platform_v3 import files_research
from apps.api.models import SKU, Audit, now
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer
from apps.api.competition_models import CompetitionWatch, CompetitionObservation
from apps.api.workspace_models import DesignProject, DesignAsset
from test_crm_design import png
from hashlib import sha256
import base64


def test_research_categories_prices_history_changes_and_tenant(client):
    seed(client)
    with Session(client.app.state.engine) as db:
        db.add(SKU(id='foreign-sku',tenant_id='other',code='SECRET',name='Секрет',category='Чужая категория',stock=1,price=1,cost=1))
        db.add(MarketplaceAccount(id='account',tenant_id='test',provider='wb',account_key='fixture',secret_ref='fixture',label='WB'))
        db.add(MarketplaceOffer(id='offer',tenant_id='test',account_id='account',external_sku='1',sku_id='sku',name='Гранола'))
        db.add(CompetitionWatch(id='watch',tenant_id='test',offer_id='offer',source_key='a'*64,provider='wb',seller='Конкурент',url='https://www.wildberries.ru/catalog/1/detail.aspx',region='Москва',unit='piece',own_quantity=1,rival_quantity=1))
        for i,price in enumerate(['349.99','329.01']):
            db.add(CompetitionObservation(id=str(i),tenant_id='test',watch_id='watch',request_key='observation-'+str(i),observed_at=now()-timedelta(days=2-i),price=Decimal(price),actor='owner',condition='regular'))
        db.commit()
    value=client.get('/v3/new-products/research').json()
    assert value['assortments']==[{'category':'Еда','count':1,'price_min':'100.00','price_max':'100.00','source':'Свой ассортимент · цены из каталога, не продажи площадок'}]
    competitor=value['competitors'][0]
    assert competitor['category']=='Еда' and competitor['name']=='Гранола'
    assert [r['price'] for r in competitor['history']]==['349.99','329.01']
    assert competitor['price_change']=='-20.98'
    assert 'Чужая' not in str(value)
    assert client.get('/v3/new-products/research?offset=1&limit=1').json()['assortments']==[]
    for role,status in [('head',200),('designer',403),('marketplace_manager',403)]:
        client.app.state.user['roles']=[role]
        assert client.get('/v3/new-products/research').status_code==status


def project_seed(client):
    seed(client)
    image=base64.b64decode(png().split(',')[1])
    with Session(client.app.state.engine) as db:
        db.add(DesignAsset(id='render',tenant_id='test',sku_id='sku',name='Макет',rights='Образец теста',kind='render',data=image,width=1200,height=1500,creator='owner',sha256=sha256(image).hexdigest()))
        db.add(DesignProject(id='project',tenant_id='test',sku_id='sku',preset_id='missing-legacy',source_asset_id='render',result_asset_id='render',title='Гранола · вариант 1',brief='AI упаковка · запуск local-test\nЗадание',settings={}))
        db.commit()


def test_gallery_empty_permissions_and_decision_evidence(client):
    client.app.include_router(files_research.router,prefix='/v3')
    project_seed(client)
    path='/v3/packaging/ai/history?sku_id=sku'
    response=client.get(path);assert response.status_code==200,response.text
    assert response.headers['cache-control']=='no-store'
    p=response.json()['items'][0]
    assert p['creator']=='Автор' and p['version']==1 and p['history']==[]
    client.app.state.user['roles']=['designer']
    response=client.patch('/v3/packaging/design/projects/project',json={'version':1,'action':'submit','comment':'Проверьте дизайн'})
    assert response.status_code==200,response.text
    assert client.patch('/v3/packaging/design/projects/project',json={'version':2,'action':'approve'}).status_code==403
    client.app.state.user['roles']=['head']
    assert client.patch('/v3/packaging/design/projects/project',json={'version':2,'action':'reject','comment':''}).status_code==422
    assert client.patch('/v3/packaging/design/projects/project',json={'version':1,'action':'reject','comment':'Переделать'}).status_code==409
    assert client.patch('/v3/packaging/design/projects/project',json={'version':2,'action':'reject','comment':'Увеличить название'}).status_code==200
    p=client.get(path).json()['items'][0]
    assert p['status']=='rejected' and p['version']==3
    assert p['history'][0]['comment']=='Увеличить название' and p['history'][0]['action']=='rejected'
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(Audit).where(Audit.action=='design.decision', Audit.detail['status'].as_string()=='rejected'))
    client.app.state.user['roles']=['marketplace_manager']
    assert client.get(path).status_code==403
    client.app.state.user['roles']=['head'];client.app.state.user['tenant_id']='other'
    assert client.get(path).status_code==404
    client.app.state.user=None
    assert client.get(path).status_code==401


def test_empty_research_and_gallery(client):
    assert client.get('/v3/new-products/research').json()['assortments']==[]
    client.app.include_router(files_research.router,prefix='/v3');seed(client)
    assert client.get('/v3/packaging/ai/history?sku_id=sku').json()['items']==[]


def test_idea_restores_only_requesters_current_version_job(client):
    from test_platform_new_products import create
    from apps.api.ai_job_models import AIJob
    seed(client);idea=create(client)
    with Session(client.app.state.engine) as db:
        db.add(AIJob(id='personal',tenant_id='test',task_code='idea_research',subject_type='idea',subject_id=idea['id']+':1',requested_by='owner',roles=['head'],idempotency_key='personal-key',status='done',result={'summary':'Личный вывод'}))
        db.commit()
    path='/v3/new-products/idea/'+idea['id']
    assert client.get(path).json()['data']['research_job_id']=='personal'
    client.app.state.user['id']='colleague'
    assert client.get(path).json()['data']['research_job_id'] is None
    client.app.state.user['id']='owner'
    assert client.patch('/v3/new-products/ideas/'+idea['id'],json={'version':1,'action':'submit','reason':'На комитет'}).status_code==200
    assert client.get(path).json()['data']['research_job_id'] is None


def test_catalog_zero_is_missing_and_only_latest_saved_market_price_is_used(client):
    from datetime import date
    from apps.api.marketplace_work_models import MarketplaceFact
    seed(client)
    with Session(client.app.state.engine) as db:
        db.get(SKU,'sku').price=0
        db.add(MarketplaceAccount(id='prices-account',tenant_id='test',provider='wb',account_key='fixture',secret_ref='fixture',label='WB'))
        db.add(MarketplaceOffer(id='prices-offer',tenant_id='test',account_id='prices-account',external_sku='sku-1',sku_id='sku'))
        db.commit()
    assert client.get('/v3/new-products/research').json()['assortments'][0]['price_min'] is None
    with Session(client.app.state.engine) as db:
        for i,price in enumerate([99,329]):
            db.add(MarketplaceFact(id='price-'+str(i),tenant_id='test',account_id='prices-account',external_sku='sku-1',kind='prices',source_id='source-'+str(i),day=date.today(),category='prices',amount=price,raw={},payload_hash='a'*64,job_id='fixture',updated_at=now()-timedelta(days=2-i)))
        db.commit()
    row=client.get('/v3/new-products/research').json()['assortments'][0]
    assert row['price_min']=='329.00' and row['price_max']=='329.00' and 'сохранённые цены площадок' in row['source']
    with Session(client.app.state.engine) as db:
        db.add(MarketplaceFact(id='latest-empty',tenant_id='test',account_id='prices-account',external_sku='sku-1',kind='prices',source_id='source-empty',day=date.today(),category='prices',amount=0,raw={},payload_hash='a'*64,job_id='fixture',updated_at=now()))
        db.commit()
    assert client.get('/v3/new-products/research').json()['assortments'][0]['price_min'] is None
