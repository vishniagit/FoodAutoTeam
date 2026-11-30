from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, Task, Approval
from apps.api.approval_policy_models import ApprovalExecution, ApprovalPolicy, ApprovalPolicyBinding
from apps.api.workspace_models import ProductPolicy, ExternalChange, Idea
from apps.api.services.approval_gates import requirements, binding_current
from apps.api.services.approval_objects import snapshot
from apps.api.change_models import PriceChange, AdvertisingChange
from apps.api.security import actor
from test_api import client,login


def setup(client):
    login(client)
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo'));sku.price=Decimal('100.00')
        policy=db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id=='demo',ProductPolicy.sku_id==sku.id))
        if policy is None:
            policy=ProductPolicy(tenant_id='demo',sku_id=sku.id,price_floor=Decimal('50'),price_ceiling=Decimal('500'));db.add(policy)
        else:policy.price_floor=Decimal('50');policy.price_ceiling=Decimal('500')
        policy.max_price_step_pct=Decimal('10');db.commit()
        return sku.id


def body(sku,**extra):
    return {'title':'Изменение цены','sku_id':sku,'system':'wb','amount':'110.00','source_note':'Решение команды по цене',
        'idempotency_key':'change-review-test-1',**extra}


def ads_policy(sku,**extra):
    return {'version':0,'sku_id':sku,'system':'wb','campaign':'Кампания товара','baseline_budget':'100.00',
        'budget_ceiling':'500.00','source_note':'Ручной снимок бюджета кабинета',**extra}


def test_old_policy_bindings_remain_current_when_new_threshold_unset(client):
    login(client)
    with Session(app.state.engine) as db:
        idea=Idea(tenant_id='demo',title='Старая идея',concept='Описание старой идеи',price=Decimal('100'),cost=Decimal('10'),
            fees_pct=Decimal('30'),min_margin_pct=Decimal('20'),components={})
        policy=ApprovalPolicy(tenant_id='demo',object_type='idea',enabled=True,roles=['head'],version=1)
        db.add_all([idea,policy]);db.flush();db.refresh(idea)
        review=Approval(tenant_id='demo',title='Согласование до v15',requester='demo:head',requester_roles=['head'],
            template_id='legacy-route',route=['head'],object_type='idea',object_id=idea.id,object_version=idea.version,
            snapshot=snapshot('idea',idea))
        db.add(review);db.flush()
        required=requirements(db,'demo','idea',idea)
        old_shape={key:value for key,value in required.items() if key not in {'change_pct_threshold','percentage'}}
        db.add(ApprovalPolicyBinding(tenant_id='demo',approval_id=review.id,policy_version=1,requirements=old_shape))
        db.commit()
        assert binding_current(db,review,idea)
        policy.version=2;db.commit()
        assert not binding_current(db,review,idea)
