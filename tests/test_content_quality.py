from decimal import Decimal
from datetime import date
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Task, Audit
from apps.api.workspace_models import ContentCard, QualityDocument
from apps.api.food_models import FoodSpecification
from apps.api.content_quality_models import ContentRequirement
from apps.api.security import actor
from test_api import client, login


def setup_card(client, **extra):
    login(client)
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'))
        sku.status='active'
        card=ContentCard(tenant_id='demo',sku_id=sku.id,channel='WB',title='Название товара',
            description='Описание товара',facts={'Бренд':sku.brand},**extra)
        db.add(card)
        db.add(QualityDocument(tenant_id='demo',sku_id=sku.id,kind='declaration',number='TEST-CONTENT',
            valid_from=date(2020,1,1),valid_until=date(2100,1,1),file_ref='manual-test-only'))
        db.commit()
        return card.id,sku.id,sku.category


def policy(category_value,**extra):
    return {'version':0,'channel':'WB','category':category_value,'enabled':True,'require_active_sku':True,
        'required_attributes':['Бренд'],'allowed_values':{},'fact_sources':{'Бренд':'brand'},
        'source_note':'Ручные правила команды',**extra}


def test_rules_cas_access_and_tenant(client):
    card,sku,category=setup_card(client)
    first=client.put('/content-quality/requirements',json=policy(category))
    assert first.status_code==200,first.text
    assert first.json()['version']==1
    assert client.put('/content-quality/requirements',json=policy(category)).status_code==409
    login(client,'designer')
    assert client.get('/content-quality/requirements').status_code==200
    assert client.put('/content-quality/requirements',json=policy(category)).status_code==403
    app.dependency_overrides[actor]=lambda:{'id':'foreign','tenant_id':'foreign','roles':['head']}
    assert client.get('/content-quality/requirements').json()['rows']==[]
    assert client.get('/content-quality/cards/'+card).status_code==404


def test_unverified_and_mismatched_facts_block_enabled_policy(client):
    card,sku,category=setup_card(client)
    with Session(app.state.engine) as db:
        row=db.get(SKU,sku);row.brand='Подтверждённый бренд'
        c=db.get(ContentCard,card);c.facts={'Бренд':'Выдуманный бренд','Польза':'лечебная'}
        db.commit()
    assert client.put('/content-quality/requirements',json=policy(category)).status_code==200
    report=client.get('/content-quality/cards/'+card).json()
    assert report['blocks_approval'] and {i['code'] for i in report['issues']}=={'fact_mismatch','attribute_without_source'}
    approval=client.post('/content-cards/'+card+'/approve',json={'version':1})
    assert approval.status_code==422 and 'внутренние проверки' in approval.json()['detail']
    assert client.put('/content-quality/requirements',json=policy(category,version=1,enabled=False)).status_code==200
    assert not client.get('/content-quality/cards/'+card).json()['blocks_approval']
    with Session(app.state.engine) as db:
        assert db.get(ContentCard,card).version==1


def test_verified_food_zero_precision_and_foreign_isolation(client):
    card,sku,category=setup_card(client)
    with Session(app.state.engine) as db:
        c=db.get(ContentCard,card);c.facts={'Энергия':'0.00'}
        db.add(FoodSpecification(tenant_id='foreign',sku_id=sku,energy_kcal=Decimal('0'),facts_confirmed=True,source_note='Private'))
        db.commit()
    cfg=policy(category,required_attributes=['Энергия'],fact_sources={'Энергия':'food.energy_kcal'})
    assert client.put('/content-quality/requirements',json=cfg).status_code==200
    assert client.get('/content-quality/cards/'+card).json()['issues'][0]['code']=='source_unconfirmed'
    with Session(app.state.engine) as db:
        db.add(FoodSpecification(tenant_id='demo',sku_id=sku,energy_kcal=Decimal('0'),facts_confirmed=False,source_note='Лабораторный протокол'))
        db.commit()
    assert client.get('/content-quality/cards/'+card).json()['blocks_approval']
    with Session(app.state.engine) as db:
        spec=db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id=='demo'));spec.facts_confirmed=True;db.commit()
    report=client.get('/content-quality/cards/'+card).json()
    assert report['ready'] and report['verified_attributes']==['Энергия']
    assert not report['legal_validation'] and not report['marketplace_api_validated']


def test_required_allowed_values_and_active_state(client):
    card,sku,category=setup_card(client)
    cfg=policy(category,required_attributes=['Тип'],allowed_values={'Тип':['Пищевой продукт']},fact_sources={})
    assert client.put('/content-quality/requirements',json=cfg).status_code==200
    with Session(app.state.engine) as db:
        c=db.get(ContentCard,card);c.facts={};s=db.get(SKU,sku);s.status='draft';db.commit()
    issues=client.get('/content-quality/cards/'+card).json()['issues']
    assert {issue['code'] for issue in issues}=={'missing_attribute','sku_not_active'}
    with Session(app.state.engine) as db:
        c=db.get(ContentCard,card);c.facts={'Тип':'Недопустимое значение'};s=db.get(SKU,sku);s.status='active';db.commit()
    assert client.get('/content-quality/cards/'+card).json()['issues'][0]['code']=='value_not_allowed'
    with Session(app.state.engine) as db:
        c=db.get(ContentCard,card);c.facts={'Тип':'Пищевой продукт'};db.commit()
    assert client.get('/content-quality/cards/'+card).json()['ready']
    assert client.post('/content-cards/'+card+'/approve',json={'version':1}).status_code==200


@pytest.mark.parametrize('extra',[
    {'required_attributes':['Бренд','Бренд']},{'fact_sources':{'Бренд':'unknown'}},
    {'allowed_values':{'Бренд':[]}},{'category':'  '},{'source_note':'  '},
    {'required_attributes':['Новый'],'fact_sources':{}},{'allowed_values':{'Бренд':['A','A']}},
])
def test_invalid_configuration(client,extra):
    card,sku,category=setup_card(client)
    assert client.put('/content-quality/requirements',json=policy(category,**extra)).status_code==422
    assert client.get('/content-quality/requirements').json()['rows']==[]


def test_moderation_manual_cas_task_dedup_and_stale_card(client):
    card,sku,category=setup_card(client,status='approved')
    path=f'/content-quality/cards/{card}/moderation'
    body={'version':0,'card_version':1,'status':'rejected','reference':'Ручной снимок статуса',
        'source_note':'Наблюдение кабинета','reason':'Ошибка атрибута'}
    assert client.put(path,json={**body,'reason':''}).status_code==422
    assert client.put(path,json={**body,'card_version':2}).status_code==409
    saved=client.put(path,json=body)
    assert saved.status_code==200,saved.text
    assert saved.json()['external_writes']==0
    assert client.put(path,json=body).status_code==409
    assert client.put(path,json={**body,'version':1}).status_code==200
    with Session(app.state.engine) as db:
        tasks=db.scalars(select(Task).where(Task.source=='moderation_rejected',Task.tenant_id=='demo')).all()
        assert len(tasks)==1 and tasks[0].status=='open'
    assert client.put(path,json={**body,'version':2,'status':'accepted'}).status_code==200
    with Session(app.state.engine) as db:
        assert db.scalar(select(Task).where(Task.source=='moderation_rejected',Task.tenant_id=='demo')).status=='done'
        c=db.get(ContentCard,card);c.version=2;c.status='draft';db.commit()
    assert not client.get('/content-quality/cards/'+card).json()['moderation']['current']
    assert client.put(path,json={**body,'version':3,'card_version':2}).status_code==422
    assert any(a['action']=='content.moderation_recorded' for a in client.get('/audit').json())
