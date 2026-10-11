"""Actual catalog/import writers honor permanent reservations atomically."""
from uuid import uuid4
from sqlalchemy import func,select
from sqlalchemy.orm import Session
from apps.api.domains import catalog,platform
from apps.api.models import SKU,Audit
from apps.api.workspace_models import Idea,ImportBatch,ProductLink,OutboxEvent
from apps.api.services import sku_launch as launch
from test_sku_matrix import matrix_api,request,row,xlsx,preview,apply_body


def reserve(engine,user,code='NEW-1'):
    with Session(engine) as db:
        db.add(Idea(id='approved-idea',tenant_id=user['tenant_id'],title='Synthetic approved idea',concept='Synthetic manual concept',status='approved',version=1,price=100,cost=50,fees_pct=20,min_margin_pct=10,components={}))
        db.commit()
        result=launch.create(db,user,launch.Create(idea_id='approved-idea',idea_version=1,product={'code':code,'name':'Synthetic declared product','category':'Synthetic','price':'100','cost':'50'},source_note='Synthetic launch source',price_source_ref='Manual price register',cost_source_ref='Manual cost register',idempotency_key=uuid4()))
        db.commit()
        return result


def counts(engine):
    with Session(engine) as db:
        return tuple(db.scalar(select(func.count()).select_from(model)) for model in (SKU,ImportBatch,ProductLink,OutboxEvent,Audit))


def test_xlsx_reserved_create_rejects_entire_plan_and_keeps_preview_readonly(matrix_api):
    client,engine,user=matrix_api
    reserve(engine,user)
    payload=request(xlsx([row('UNRESERVED'),row('NEW-1',wb='10002')]))
    report=preview(client,payload)
    before=counts(engine)
    body=apply_body(payload,report,selections=[{'row':index,'mode':'create','reason':'Manual reviewed source'} for index in (2,3)])
    result=client.post('/sku-matrix/apply',json=body)
    assert result.status_code==409,result.text
    assert counts(engine)==before
    assert preview(client,payload)['catalog_hash']==report['catalog_hash']


def test_csv_reserved_code_rolls_back_all_rows_and_dry_run_remains_nonbinding(matrix_api):
    client,engine,user=matrix_api
    client.app.include_router(platform.router)
    reserve(engine,user)
    body={'source_key':'synthetic-reserved','csv_text':'code;name;category;price;cost\nUNRESERVED;Manual one;Synthetic;100;50\nNEW-1;Manual two;Synthetic;100;50','mapping':{key:key for key in ('code','name','category','price','cost')},'dry_run':True}
    before=counts(engine)
    result=client.post('/catalog-import',json=body)
    assert result.status_code==200 and result.json()['new']==2
    assert counts(engine)==before
    result=client.post('/catalog-import',json={**body,'dry_run':False})
    assert result.status_code==409,result.text
    assert counts(engine)==before


def test_catalog_code_change_rejected_but_linked_draft_can_retain_reserved_code(matrix_api):
    client,engine,user=matrix_api
    client.app.include_router(catalog.router)
    reservation=reserve(engine,user)
    before=counts(engine)
    result=client.put('/catalog/existing',json={'version':1,'code':'NEW-1','name':'Existing manual','category':'Synthetic','price':'100','cost':'50','stock':0})
    assert result.status_code==409,result.text
    assert counts(engine)==before
    with Session(engine) as db:
        launch.action(db,user,reservation['id'],launch.Action(version=1,action='approve',reason='Synthetic internal approval',idempotency_key=uuid4()))
        db.commit()
        created=launch.action(db,user,reservation['id'],launch.Action(version=2,action='create_draft',reason='Synthetic manual draft',idempotency_key=uuid4()))
        db.commit()
    result=client.put('/catalog/'+created['sku_id'],json={'version':1,'code':'NEW-1','name':'Updated declared name','category':'Synthetic','price':'100','cost':'50','stock':0})
    assert result.status_code==200,result.text
    with Session(engine) as db:
        assert db.get(SKU,created['sku_id']).version==2
