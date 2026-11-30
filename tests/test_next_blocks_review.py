"""Cross-block acceptance for content identity, launch readiness and team counts."""
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from test_api import client, login
from test_sales_decisions import commercial

from apps.api.main import app
from apps.api.models import SKU, Task, now
from apps.api.workspace_models import ContentCard, Supplier, PurchaseOrder, Receipt, QualityDocument
from apps.api.food_models import FoodSpecification
from apps.api.discovery_models import DevelopmentDossier
from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplaceFact as Fact
from apps.api.services import content_v2, development, workload_v2, workspace_signals, tasks_v2
from apps.api.workspace_v2_models import WorkspaceSignalRule
from apps.api.services.task_transitions import record_created, change_status


@pytest.mark.parametrize('account_count',[1,2])
def test_legacy_signal_members_are_replaced_only_for_one_known_account(client, commercial, monkeypatch, account_count):
    _,offers=commercial
    with Session(app.state.engine) as db:
        accounts=[db.get(Offer,identity).account_id for identity in offers[:account_count]]
    monkeypatch.setattr(content_v2,'latest_cards',lambda *_:{(account,'123'):({'nmID':123,'title':'Signal review','photos':[],'dimensions':{'isValid':False}},now()) for account in accounts})
    monkeypatch.setattr(content_v2,'ozon_cards',lambda *_:{})
    with Session(app.state.engine) as db:
        rule=db.scalar(select(WorkspaceSignalRule).where(WorkspaceSignalRule.tenant_id=='demo',WorkspaceSignalRule.code=='S9'))
        if rule is None:
            rule=WorkspaceSignalRule(tenant_id='demo',code='S9',mode='active',config={});db.add(rule);db.flush()
        else:rule.mode='active'
        # S9 always observes declaration/dimension errors, including unsold cards.
        row=Task(tenant_id='demo',title='Legacy group',role='designer',source='v2.s9',object_ref='issue:wb:dimensions',due_at=now(),
            sla_snapshot={'signal_group':{'title':'Не указаны габариты','items':[{'ref':'123','label':'Legacy WB 123','href':'/products/content'}]}})
        db.add(row);db.flush()
        workspace_signals.run(db,rule)
        members=row.sla_snapshot['signal_group']['items']
        if account_count==1:
            assert all(member['ref']!='123' for member in members),members
        else:
            assert any(member['ref']=='123' and member.get('observed') is False for member in members),members
        active,known=workspace_signals.candidates(db,rule,now())
        assert ('123' in known)==(account_count==1)


def test_ambiguous_legacy_task_context_does_not_choose_first_seller(client, commercial, monkeypatch):
    sku,offers=commercial
    with Session(app.state.engine) as db:
        accounts=[db.get(Offer,identity).account_id for identity in offers]
    monkeypatch.setattr(content_v2,'latest_cards',lambda *_:{(account,'123'):({'nmID':123,'title':'Context review','photos':[]},now()) for account in accounts})
    monkeypatch.setattr(content_v2,'ozon_cards',lambda *_:{})
    with Session(app.state.engine) as db:
        task=Task(tenant_id='demo',title='Ambiguous legacy',role='designer',source='v2.content',object_ref='wb:123',due_at=now())
        db.add(task);db.flush()
        skus,refs,_=tasks_v2.lookups(db,'demo',[task])
        assert tasks_v2.sku_of(task,skus,refs) is None
        task.object_ref=sku+':wb:123'
        context=tasks_v2.context(db,{'id':'review','tenant_id':'demo','roles':['head']},task)
        assert context['title']=='Уточните кабинет карточки',context
        assert context['facts']==[],context


def test_even_sized_workload_sample_uses_the_middle_pair():
    assert workload_v2.median([1,3])==2
