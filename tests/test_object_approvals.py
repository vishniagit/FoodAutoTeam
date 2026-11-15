from decimal import Decimal
from datetime import date
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Approval, ApprovalDecision, Notification, SKU
from apps.api.workspace_models import Idea, DesignProject, ContentCard, PurchaseOrder
from apps.api.contract_models import SupplierContract
from apps.api.security import actor
from test_api import client, login

FACTORIES={
 'idea':lambda:Idea(title='Идея тест',concept='Концепция',price=Decimal('100'),cost=Decimal('30'),fees_pct=Decimal('10'),min_margin_pct=Decimal('10'),components={}),
 'design_project':lambda:DesignProject(sku_id='sku',preset_id='preset',source_asset_id='source',result_asset_id='result',title='Макет тест',brief='Бриф',settings={}),
 'content_card':lambda:ContentCard(sku_id='sku',channel='wb',title='Контент тест',description='Описание',facts={}),
 'contract':lambda:SupplierContract(supplier_id='supplier',reference='REF',title='Договор тест',terms={'payment':'секрет'},source_text='Условия',deviations=[]),
 'purchase_order':lambda:PurchaseOrder(supplier_id='supplier',sku_id='sku',quantity=3,unit_cost=Decimal('20'),expected_on=date(2030,1,1),note='Заказ тест'),
}

def setup(client,kind,roles=None,tenant=None):
 login(client)
 tenant=tenant or 'demo'
 with Session(app.state.engine) as db:
  row=FACTORIES[kind]();row.tenant_id=tenant
  if hasattr(row,'sku_id'):
   row.sku_id=db.scalar(select(SKU.id).where(SKU.tenant_id=='demo'))
  db.add(row);db.commit();identity=row.id
 route=client.post('/approval-templates',json={'name':'Маршрут '+kind,'roles':roles or ['head']}).json()
 return identity,{'title':'Проверить объект','template_id':route['id'],'object_type':kind,'object_id':identity,'object_version':1}

def approve(client,a):
 return client.post('/approvals/'+a['id']+'/decision',json={'version':a['version'],'decision':'approve','comment':'Проверено по условиям объекта'})

@pytest.mark.parametrize('kind',FACTORIES)
def test_object_approval_does_not_execute_domain(client,kind):
 identity,body=setup(client,kind)
 a=client.post('/approvals',json=body)
 assert a.status_code==201,a.text
 a=a.json();assert a['object_current'] and a['execution_policy']=='separate_domain_action'
 assert client.post('/approvals',json=body).status_code==409
 if kind=='purchase_order':
  app.dependency_overrides[actor]=lambda:{'id':'independent-head','tenant_id':'demo','roles':['head'],'demo':True}
 approved=approve(client,a);assert approved.status_code==200,approved.text
 assert approved.json()['effective_status']=='approved'
 with Session(app.state.engine) as db:
  row=db.get(type(FACTORIES[kind]()),identity)
  assert row.status=='draft' and row.version==1
  if kind=='purchase_order':assert row.approved_by is None
  row.version+=1;db.commit()
 stored=next(item for item in client.get('/approvals').json() if item['id']==a['id'])
 assert not stored['object_current'] and stored['effective_status']=='invalidated'
 assert stored['status']=='approved' and not stored['can_decide']

@pytest.mark.parametrize('kind',FACTORIES)
def test_stale_pending_is_replaced_and_decision_is_atomic(client,kind):
 identity,body=setup(client,kind)
 a=client.post('/approvals',json=body).json()
 with Session(app.state.engine) as db:
  row=db.get(type(FACTORIES[kind]()),identity);row.version=2;db.commit()
 assert approve(client,a).status_code==409
 with Session(app.state.engine) as db:
  assert not db.scalars(select(ApprovalDecision)).all()
  assert db.get(Approval,a['id']).version==1
 body['object_version']=2
 new=client.post('/approvals',json=body);assert new.status_code==201,new.text
 with Session(app.state.engine) as db:
  assert db.get(Approval,a['id']).status=='invalidated'
  assert all(n.resolved_at for n in db.scalars(select(Notification).where(Notification.object_ref==a['id']+':0')))

@pytest.mark.parametrize('kind',FACTORIES)
def test_domain_permissions_and_tenant(client,kind):
 identity,body=setup(client,kind,roles=['designer'])
 login(client,'designer')
 result=client.post('/approvals',json=body)
 assert result.status_code==(201 if kind in {'design_project','content_card'} else 403),result.text
 login(client)
 body['object_id']='other-tenant'
 assert client.post('/approvals',json=body).status_code==404


def test_contract_not_disclosed_to_route_without_domain_read(client):
 identity,body=setup(client,'contract')
 a=client.post('/approvals',json=body).json()
 with Session(app.state.engine) as db:
  record=db.get(Approval,a['id']);record.route=['designer'];db.commit()
 login(client,'designer')
 assert not any(item['id']==a['id'] for item in client.get('/approvals').json())
 assert approve(client,a).status_code==404
 assert 'contract' not in [r['object_type'] for r in client.get('/approval-objects/options').json()]


def test_purchase_finance_field_redaction(client):
 identity,body=setup(client,'purchase_order',roles=['logistician'])
 a=client.post('/approvals',json=body).json()
 assert a['snapshot']['unit_cost']=='20.00'
 login(client,'logistician')
 a=next(item for item in client.get('/approvals').json() if item['id']==a['id'])
 assert 'unit_cost' not in a['snapshot']
 assert approve(client,a).status_code==200
 assert 'purchase_order' not in [r['object_type'] for r in client.get('/approval-objects/options').json()]


def test_snapshot_change_without_version_still_stale(client):
 identity,body=setup(client,'idea')
 a=client.post('/approvals',json=body).json()
 with Session(app.state.engine) as db:
  row=db.get(Idea,identity);row.concept='Другой текст';db.commit()
 assert approve(client,a).status_code==409
 assert not client.get('/approvals').json()[0]['object_current']



def test_foreign_object_and_route_domain_compatibility(client):
 identity,body=setup(client,'contract',tenant='foreign')
 assert client.post('/approvals',json=body).status_code==404
 assert not any(o['id']==identity for group in client.get('/approval-objects/options').json() for o in group['objects'])
 identity,body=setup(client,'idea',roles=['finance'])
 assert client.post('/approvals',json=body).status_code==422


def test_no_domain_write_even_if_route_compatible(client):
 identity,body=setup(client,'contract')
 login(client,'designer')
 assert client.post('/approvals',json=body).status_code==403
