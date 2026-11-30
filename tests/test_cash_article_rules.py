"""Article decisions preserve financial source identity, manual edits and CAS."""
from datetime import date
from decimal import Decimal
from hashlib import sha256
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from test_cash_ledger import URL, statement_operation
from apps.api.main import app
from apps.api.models import now
from apps.api.opex_models import CashPayrollGrant, CashMonthlyPlan, CashRule, OpexEntry
from apps.api.pnl_models import PnlMonth
from apps.api.security import actor
from apps.api.services import cash_ledger as cash


def owner(client):
    login(client)
    with Session(app.state.engine) as db:
        db.add(CashPayrollGrant(tenant_id='demo',subject_hash=sha256(b'private-article-owner').hexdigest(),source_ref='synthetic'))
        db.commit()
    app.dependency_overrides[actor]=lambda:{'tenant_id':'demo','id':'private-article-owner','roles':['admin'],'demo':False}


def test_rule_preview_cas_targets_both_fact_and_monthly_plan_and_protects_manual(client):
    owner(client)
    with Session(app.state.engine) as db:
        for index, protected in enumerate((False,True)):
            db.add(OpexEntry(tenant_id='demo',day=date(2026,10,8),period=date(2026,10,1),amount=10,
                account='manual',direction='out',kind='unclassified',category_code='',category='Original article',
                source_key=str(index)*64,source={'label':'Original article','manual_override':protected},created_by='synthetic'))
        db.add(CashMonthlyPlan(tenant_id='demo',period=date(2026,10,1),amount=25,category_code='',category='Original article',
            kind='unclassified',source_key='p'*64,source={'label':'Original article'},issues=[]))
        db.commit()
    body={'label':'Original article','direction':'out','category_code':'services','kind':'opex','version':0}
    preview=client.post('/v3/finance/rules/preview',json=body)
    assert preview.status_code==200,preview.text
    values=preview.json()
    assert (values['operations'],values['monthly_plans'],values['protected_count'])==(1,1,1)
    assert values['amounts']=={'actual':'10.00','plan':'25.00','combined':'35.00'}
    applied=client.put('/v3/finance/rules',json={**body,'preview_hash':values['preview_hash']})
    assert applied.status_code==200,applied.text
    assert (applied.json()['reclassified'],applied.json()['monthly_plans'])==(1,1)
    assert client.put('/v3/finance/rules',json={**body,'preview_hash':values['preview_hash']}).status_code==409
    with Session(app.state.engine) as db:
        plan=db.scalar(select(CashMonthlyPlan))
        assert (plan.kind,plan.category_code,plan.version,plan.source['label'])==('opex','services',2,'Original article')
        protected=db.scalar(select(OpexEntry).where(OpexEntry.source['manual_override'].as_boolean().is_(True)))
        assert protected.kind=='unclassified' and protected.version==1
    # Preview includes row versions: changing the observed ledger invalidates acceptance.
    body['version']=1;body['category_code']='rent'
    observed=client.post('/v3/finance/rules/preview',json=body).json()
    with Session(app.state.engine) as db:
        plan=db.scalar(select(CashMonthlyPlan));plan.version+=1;plan.amount=Decimal('30');db.commit()
    assert client.put('/v3/finance/rules',json={**body,'preview_hash':observed['preview_hash']}).status_code==409


def test_categories_validate_direction_kind_destination_and_label_privacy(client):
    owner(client)
    category={'code':'custom_ads','name':'My advertising','kind':'opex','direction':'out','pnl_code':'advertising'}
    response=client.post('/v3/finance/categories',json=category)
    assert response.status_code==201,response.text
    assert response.json()['pnl_code']=='advertising'
    assert any(row['code']=='custom_ads' for row in client.get('/v3/finance/dictionary').json()['categories'])
    for invalid in ({'direction':'in'},{'kind':'financing'},{'pnl_code':'interest'}):
        assert client.post('/v3/finance/categories',json={**category,'code':'invalid',**invalid}).status_code==422
    assert client.post('/v3/finance/rules/preview',json={'label':'Original','category_code':'custom_ads','kind':'financing','version':0}).status_code==422
    app.dependency_overrides.pop(actor)
    assert client.post('/v3/finance/rules/preview',json={'label':'Private','category_code':'services','kind':'opex','version':0}).status_code==403


def test_two_previews_rematch_before_applying_and_never_duplicate_fact(client):
    login(client)
    user={'tenant_id':'demo','id':'synthetic','roles':['head']}
    empty={'issues':[],'balances':[],'accounts':[],'reports':[]}
    with Session(app.state.engine) as db:
        first=cash.save_preview(db,user,'one',{**empty,'operations':[statement_operation(2,'document-one')]})
        second=cash.save_preview(db,user,'two',{**empty,'operations':[statement_operation(8,'document-two')]})
        ids=(first.id,second.id);db.commit()
    results=[client.post('/v3/finance/imports/'+identity+'/apply',json={'version':1}) for identity in ids]
    assert all(result.status_code==200 for result in results)
    assert [result.json()['created'] for result in results]==[1,0]
    with Session(app.state.engine) as db:assert len(list(db.scalars(select(OpexEntry))))==1


def test_rule_keeps_legacy_original_label_and_leaves_manual_entry_untouched(client):
    owner(client)
    with Session(app.state.engine) as db:
        for key in (None,'legacy-source-key'):
            db.add(OpexEntry(tenant_id='demo',day=date(2026,10,8),period=date(2026,10,1),amount=10,
                account='manual',direction='out',kind='unclassified',category_code='',category='Legacy article',
                source_key=key,source={},created_by='synthetic'))
        db.commit()
    body={'label':'Legacy article','category_code':'services','kind':'opex','version':0}
    preview=client.post('/v3/finance/rules/preview',json=body).json()
    assert (preview['operations'],preview['protected_count'])==(1,1)
    assert client.put('/v3/finance/rules',json={**body,'preview_hash':preview['preview_hash']}).status_code==200
    with Session(app.state.engine) as db:
        imported=db.scalar(select(OpexEntry).where(OpexEntry.source_key.is_not(None)))
        manual=db.scalar(select(OpexEntry).where(OpexEntry.source_key.is_(None)))
        assert imported.source['label']=='Legacy article' and imported.category_code=='services'
        assert manual.category=='Legacy article' and manual.version==1


def test_global_rule_does_not_override_source_or_purpose_specific_decisions(client):
    owner(client)
    from apps.api.services.cash_rules import label_key
    with Session(app.state.engine) as db:
        db.add(CashRule(tenant_id='demo',match_text=label_key('Specific article','out','scoped-source'),category_code='delivery',kind='opex'))
        db.add(CashRule(tenant_id='demo',match_text=label_key('Specific article','out',None,'plan'),category_code='ads',kind='opex'))
        db.add(OpexEntry(tenant_id='demo',day=date(2026,10,8),period=date(2026,10,1),amount=10,
            account='manual',direction='out',kind='opex',category_code='delivery',category='Доставка',
            source_key='scoped-key',source={'label':'Specific article','linked_source_id':'scoped-source'},created_by='synthetic'))
        db.add(CashMonthlyPlan(tenant_id='demo',period=date(2026,10,1),amount=25,category_code='ads',category='Реклама',
            kind='opex',source_key='plan-key',source={'label':'Specific article'},issues=[]))
        db.commit()
    body={'label':'Specific article','category_code':'services','kind':'opex','version':0}
    preview=client.post('/v3/finance/rules/preview',json=body).json()
    assert (preview['operations'],preview['monthly_plans'],preview['protected_count'])==(0,0,2)
    assert client.put('/v3/finance/rules',json={**body,'preview_hash':preview['preview_hash']}).status_code==200
    with Session(app.state.engine) as db:
        assert db.scalar(select(OpexEntry)).category_code=='delivery'
        assert db.scalar(select(CashMonthlyPlan)).category_code=='ads'
