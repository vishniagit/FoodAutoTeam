import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Task, Audit
from apps.api.contract_models import SupplierContract
from apps.api.workspace_models import Supplier
from apps.api.security import actor, ROLES
from test_api import client, login


def contract_body(client):
    supplier=client.post('/suppliers',json={'name':'Договорной поставщик','country':'Россия'}).json()
    return {'supplier_id':supplier['id'],'reference':'ДГ-2026-001','title':'Поставка продуктов','source_text':'Оплата 100% аванс. Поставка за 30 дней. Качество по спецификации. Ответственность сторон.',
            'terms':{'payment':'Аванс 50%','quality':'По спецификации','liability':'Неустойка 0.1%','delivery':'До 14 дней'},
            'deviations':[{'clause':'payment','source_quote':'Оплата 100% аванс.','comment':'Уточнить долю аванса','severe':True}]}


def decision(client,row,action,**extra):
    return client.post('/contracts/'+row['id']+'/decision',json={'version':row['version'],'action':action,**extra})


def test_contract_manual_review_signature_gates_and_edit_reset(client):
    login(client);body=contract_body(client)
    login(client,'buyer');created=client.post('/contracts',json=body)
    assert created.status_code==201,created.text
    row=created.json();assert row['version']==1 and row['status']=='draft'
    assert decision(client,row,'sign',signed_reference='signed01',signed_on='2020-01-01').status_code==403
    row=decision(client,row,'submit').json()
    assert row['status']=='review'
    assert decision(client,row,'approve').status_code==403
    login(client)
    assert decision(client,row,'reject',reason=' ').status_code==422
    row=decision(client,row,'reject',reason='Пересмотреть аванс').json()
    row=decision(client,row,'submit').json()
    row=decision(client,row,'approve',reason='Замечание принято ответственным').json()
    assert row['approved_by']=='demo:head'
    assert decision(client,row,'sign',signed_reference='',signed_on='2020-01-01').status_code==422
    assert decision(client,row,'sign',signed_reference='SIGNED01',signed_on='2099-01-01').status_code==422
    stale=client.put('/contracts/'+row['id'],json={**body,'version':1})
    assert stale.status_code==409
    login(client,'product_manager')
    row=client.put('/contracts/'+row['id'],json={**body,'version':row['version'],'terms':{**body['terms'],'payment':'Аванс 60%'}}).json()
    assert row['status']=='draft' and row['approved_by'] is None
    login(client);assert decision(client,row,'sign',signed_reference='SIGNED01',signed_on='2020-01-01').status_code==422
    row=decision(client,row,'submit').json();row=decision(client,row,'approve').json()
    row=decision(client,row,'sign',signed_reference='SIGNED01',signed_on='2020-01-01').json()
    assert row['status']=='signed' and row['signed_reference']=='SIGNED01' and row['supplier_status']=='found'
    assert client.put('/contracts/'+row['id'],json={**body,'version':row['version']}).status_code==422
    assert decision(client,row,'submit').status_code==422
    assert len(row['history'])==9
    tasks=[t for t in client.get('/tasks').json() if t['source']=='contract_review' and t['object_ref']==row['id']]
    assert len(tasks)==3 and all(t['status']=='done' for t in tasks)


@pytest.mark.parametrize('role',list(ROLES))
def test_contract_permissions(client,role):
    login(client);body=contract_body(client);login(client,role)
    assert client.get('/contracts').status_code==(200 if role in {'buyer','product_manager','head','admin','finance'} else 403)
    assert client.post('/contracts',json=body).status_code==(201 if role in {'buyer','product_manager','head','admin'} else 403)


def test_contract_quotes_tenant_blocked_and_rollback(client):
    login(client);body=contract_body(client)
    bad={**body,'deviations':[{'clause':'delivery','source_quote':'Не существующая цитата','comment':'Проверить условия','severe':True}]}
    assert client.post('/contracts',json=bad).status_code==422
    assert client.get('/contracts').json()==[]
    row=client.post('/contracts',json=body).json()
    app.dependency_overrides[actor]=lambda:{'id':'other','tenant_id':'other','roles':['head'],'demo':True}
    assert client.get('/contracts').json()==[]
    assert client.post('/contracts',json=body).status_code==404
    assert client.put('/contracts/'+row['id'],json={**body,'version':1}).status_code==404
    assert decision(client,row,'submit').status_code==404
    app.dependency_overrides.clear()
    assert client.patch('/suppliers/'+body['supplier_id'],json={'version':1,'status':'blocked'}).status_code==200
    assert client.post('/contracts',json=body).status_code==422
    assert client.put('/contracts/'+row['id'],json={**body,'version':1}).status_code==422
    assert decision(client,row,'submit').status_code==422
    unchanged=client.get('/contracts').json()[0]
    assert unchanged['version']==1 and len(unchanged['history'])==1


def test_contract_supplier_activation_atomic_and_stale_version(client):
    login(client);body=contract_body(client);row=client.post('/contracts',json=body).json()
    row=decision(client,row,'submit').json();row=decision(client,row,'approve').json()
    args={'signed_reference':'SIGNED-001','signed_on':'2020-01-01','activate_supplier':True,'supplier_version':1}
    assert decision(client,row,'sign',**args).status_code==422
    with Session(app.state.engine) as db:
        supplier=db.scalar(select(Supplier).where(Supplier.id==body['supplier_id'],Supplier.tenant_id=='demo'))
        supplier.status='contract';db.commit()
    assert decision(client,row,'sign',**{**args,'supplier_version':99}).status_code==409
    assert decision(client,{**row,'version':1},'sign',**args).status_code==409
    with Session(app.state.engine) as db:
        supplier=db.scalar(select(Supplier).where(Supplier.id==body['supplier_id'],Supplier.tenant_id=='demo'))
        assert supplier.status=='contract' and supplier.version==1
        saved=db.scalar(select(SupplierContract).where(SupplierContract.id==row['id'],SupplierContract.tenant_id=='demo'))
        assert saved.status=='approved' and saved.version==3
    signed=decision(client,row,'sign',**args)
    assert signed.status_code==200,signed.text
    assert signed.json()['supplier_status']=='active'
    with Session(app.state.engine) as db:
        supplier=db.scalar(select(Supplier).where(Supplier.id==body['supplier_id'],Supplier.tenant_id=='demo'))
        assert supplier.version==2
        assert len(list(db.scalars(select(Audit).where(Audit.action=='contract.sign'))))==1
