"""Business result commits and production-ground locks on an owned PostgreSQL schema."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from sqlalchemy import select, text, func
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from apps.api.models import SKU, Task, Audit, now
from apps.api.workspace_models import Idea, Supplier
from apps.api.contract_models import SupplierContract
from apps.api.discovery_models import DevelopmentDossier
from apps.api.task_transition_models import TaskTransitionFact
from apps.api.services import sku_launch, development, development_basis
from apps.api.domains.development import ProductionBasis
from apps.api.services.discovery import digest
from apps.api.services.recurring_v2 import today
from apps.api.main import seed
from test_postgres import postgres  # noqa: F401

USER={'id':'pg-business-head','tenant_id':'demo','roles':['head']}


def test_draft_and_registered_task_result_commit_once_on_postgres(postgres):
    with Session(postgres) as db:
        seed(db)
        idea=Idea(tenant_id='demo',title='Synthetic new product',concept='Synthetic explicit brief',status='approved',version=3,
            price=100,cost=40,fees_pct=20,min_margin_pct=15,components={})
        db.add(idea);db.flush()
        db.add(Task(id='pg-sku-task',tenant_id='demo',title='Create the linked SKU',role='product_manager',source='idea_sku_request',object_ref=idea.id,due_at=now(),version=1))
        result=sku_launch.create(db,USER,sku_launch.Create(idea_id=idea.id,idea_version=3,
            product={'code':'PG-'+uuid4().hex[:12],'name':'Synthetic PG product','category':'Synthetic','price':'100','cost':'40'},
            source_note='Explicit synthetic brief',price_source_ref='Manual planned price',cost_source_ref='Manual planned cost',idempotency_key=uuid4()))
        db.commit();identity=result['id']
        sku_launch.action(db,USER,identity,sku_launch.Action(version=1,action='approve',reason='Explicit approval',idempotency_key=uuid4()));db.commit()
        action=sku_launch.Action(version=2,action='create_draft',reason='Create the registered draft',idempotency_key=uuid4())
        created=sku_launch.action(db,USER,identity,action);db.commit()
        assert db.get(Task,'pg-sku-task').status=='done'
        assert db.get(SKU,created['sku_id']).status=='draft'
        replay=sku_launch.action(db,USER,identity,action);db.commit()
        assert replay['unchanged'] and replay['sku_id']==created['sku_id']
        assert db.scalar(select(func.count()).select_from(TaskTransitionFact).where(TaskTransitionFact.task_id=='pg-sku-task'))==1
        audit=db.scalar(select(Audit).where(Audit.action=='idea.sku_task_completed'))
        assert audit.detail['sku_id']==created['sku_id']


def test_selected_contract_is_locked_and_its_new_version_invalidates_ground(postgres):
    with Session(postgres) as db:
        seed(db);sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'))
        supplier=Supplier(tenant_id='demo',name='Synthetic document source',country='RU',language='ru',lead_days=4,moq=1,pack_size=1)
        db.add(supplier);db.flush()
        row=DevelopmentDossier(tenant_id='demo',title='Synthetic PG dossier',owner='Explicit product owner',creator=USER['id'],request_key=str(uuid4()),
            supplier_id=supplier.id,sku_id=sku.id,stage='economics',revision=1,version=1,decisions={},economics=[],history=[])
        db.add(row);db.flush()
        contract=SupplierContract(tenant_id='demo',supplier_id=supplier.id,reference='PG-CONTRACT',title='Signed contract',terms={},source_text='Explicit terms',
            status='signed',signed_reference='Synthetic signed document',signed_on=today(),approved_by=USER['id'],version=1)
        db.add(contract);db.commit();identity=row.id;document=contract.id
    def writer():
        try:
            with postgres.begin() as conn:
                conn.execute(text("SET LOCAL lock_timeout='150ms'"))
                conn.execute(text('UPDATE supplier_contracts SET version=version+1 WHERE id=:id'),{'id':document})
        except DBAPIError as error:return getattr(error.orig,'sqlstate',None)=='55P03'
        return False
    with Session(postgres) as db:
        row=db.get(DevelopmentDossier,identity);context=development.evidence(db,row)[-1]
        body=ProductionBasis(version=1,kind='contract',mode='registered',context_hash=context,request_key=uuid4(),source_note='Explicit document review',reference_id=document,reference_version=1)
        record=development_basis.make_record(db,USER,row,body,context)
        with ThreadPoolExecutor(max_workers=1) as pool:assert pool.submit(writer).result(timeout=5)
        record['at']=now().isoformat();record['record_hash']=digest(record)
        row.decisions={'production_basis':{'contract':record}};db.commit()
        assert development_basis.status(db,row,context)['contract']['state']=='current'
    with postgres.begin() as conn:conn.execute(text('UPDATE supplier_contracts SET version=version+1 WHERE id=:id'),{'id':document})
    with Session(postgres) as db:
        row=db.get(DevelopmentDossier,identity)
        assert development_basis.status(db,row,development.evidence(db,row)[-1])['contract']['state']=='stale'
