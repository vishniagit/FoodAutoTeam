"""Monthly P&L forms: real sources, exact arithmetic, manual provenance and closes."""
import json
from datetime import date
from decimal import Decimal
import pytest
from sqlalchemy import select,text,func
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import now,SKU
from apps.api.pnl_models import PnlMonth,PnlManualLine,PnlRevision
from apps.api.opex_models import OpexEntry,CashPolicy
from apps.api.services import pnl
from apps.api.security import actor
from test_api import client,login
from test_money_v2 import seed,money

MONTH='2026-09';PATH='/pnl/'+MONTH


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):monkeypatch.setattr(pnl,'today',lambda:date(2026,10,24))


def get(client):
    login(client);response=client.get(PATH);assert response.status_code==200,response.text
    return response.json()


def values(data,**changes):
    totals={code:'0.00' for code in pnl.LABELS}
    totals.update(sales='1000.12',returns='100.11',cogs='300.01',marketplace_costs='100.00',compensation='10.00',advertising='50.00',company_opex='100.00',depreciation='20.00',interest='10.00',taxes='30.00');totals.update(changes)
    return {'version':data['version'],'source_hash':data['source_hash'],
            'settings':{**data['settings'],'tax_regime':'Режим подтверждён бухгалтером','vat_status':'not_payer','business_expenses_confirmed':True,'delivery_treatment':'included_in_cogs','self_buyouts':'as_source'},
            'lines':[{'code':code,'mode':'replace','amount':amount,'source_note':'Подтверждённый документ за сентябрь','verified':True} for code,amount in totals.items()]}


def saved(client,body):
    response=client.put(PATH,json=body);assert response.status_code==200,response.text
    return response.json()


def transition(client,action,data):return client.post(PATH+'/'+action,json={'version':data['version'],'source_hash':data['source_hash'],'reason':'Подтверждённая проверка месяца'})


def test_empty_sources_remain_unknown_and_get_never_creates_a_book(client):
    data=get(client)
    assert data['version']==0 and not data['can_close']
    assert next(r for r in data['rows'] if r['code']=='sales')['amount'] is None
    assert next(r for r in data['totals'] if r['key']=='net_profit')['amount'] is None
    assert next(r for r in data['rows'] if r['code']=='taxes')['auto']['amount'] is None
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(PnlMonth))==0


def test_missing_inputs_explain_the_document_or_source_and_never_claim_zero(client):
    data=get(client)
    for row in data['rows']:
        assert row['status']=='missing' and row['issues'] and row['auto']['calculation']
        assert all(issue['title'] and issue['href'].startswith('/') for issue in row['issues'])
    assert all(total['known_count']==0 and total['row_codes'] and total['amount'] is None for total in data['totals'])
    rows={r['code']:r for r in data['rows']}
    assert 'ЕНП' in rows['taxes']['issues'][0]['title']
    assert rows['advertising']['issues'][-1]['code']=='ads_source'


def test_product_breakdown_reconciles_kopeck_rounding_without_changing_source_total():
    from apps.api.services.pnl_sources import describe
    from apps.api.pnl_schemas import PnlSettings
    rows={code:{'amount':None,'complete':False,'href':'/finance'} for code in pnl.LABELS}
    rows['cogs']['amount']='2.01'
    finance={'gaps':[],'total':{'cogs':'2.010000'},'products':[{'code':code,'name':code,'cogs':'1.005000','units':1} for code in ('A','B')]}
    describe(None,{},date(2026,9,1),date(2026,9,30),PnlSettings(),finance,[],rows,[],{'ads_source':'unresolved','unresolved_out':{'count':0}},True)
    parts=rows['cogs']['details']
    assert rows['cogs']['amount']=='2.01' and sum(Decimal(p['amount']) for p in parts)==Decimal('2.01')
    assert parts[-1]['label']=='Округление разбивки до копеек' and parts[-1]['amount']=='0.01'


def test_manual_verified_total_resolves_the_gap_but_keeps_source_warning(client):
    report=saved(client,values(get(client)))
    rows={r['code']:r for r in report['rows']}
    assert rows['sales']['status']=='complete' and not rows['sales']['issues']
    assert rows['sales']['auto']['issues'] and rows['sales']['auto']['amount'] is None
    assert rows['delivery']['status']=='confirmed_zero'
    assert next(t for t in report['totals'] if t['key']=='net_profit')['known_count']==len(report['rows'])


def test_exact_manual_form_and_no_existing_finance_mutations(client):
    data=get(client)
    with Session(app.state.engine) as db:before={s.id:s.cost for s in db.scalars(select(SKU))}
    report=saved(client,values(data));totals={r['key']:r for r in report['totals']}
    assert totals['net_revenue']['amount']=='900.01' and totals['gross_profit']['amount']=='600.00'
    assert totals['ebitda']['amount']=='360.00' and totals['operating_profit']['amount']=='340.00' and totals['net_profit']['amount']=='300.00'
    assert report['can_close'] and report['version']==1
    with Session(app.state.engine) as db:assert before=={s.id:s.cost for s in db.scalars(select(SKU))}
    assert client.put(PATH,json=values(data)).status_code==409


def test_real_autofill_sales_returns_and_retention_reconcile(client):
    day=date(2026,9,15)
    sold={'docTypeName':'Продажа','sellerOperName':'Продажа','quantity':1,'nmId':123,'retailPriceWithDisc':1000,'forPay':800}
    returned={**sold,'docTypeName':'Возврат','sellerOperName':'Возврат','retailPriceWithDisc':100,'forPay':80}
    posting={'total_amount':money(180),'posting':{'products':[{'sku':456,'quantity':1,'commission':{'sale_amount':money(200),'sale_commission':money(-20)}}]}}
    seed([('wb','finance','123',day,'unclassified',None,None,sold),('wb','finance','123',day,'unclassified',None,None,returned),('ozon','finance','456',day,'unclassified',None,None,posting)],date(2026,9,1),date(2026,9,30),wb_finance=True)
    data=get(client);rows={r['code']:r for r in data['rows']}
    assert rows['sales']['auto']['amount']=='1200.00' and rows['returns']['auto']['amount']=='100.00'
    assert rows['marketplace_costs']['auto']['amount']=='200.00'
    assert rows['sales']['auto']['complete'] and not rows['advertising']['auto']['complete']
    assert sum(Decimal(p['amount']) for p in rows['sales']['auto']['details'])==Decimal('1200.00')
    assert sum(Decimal(p['amount']) for p in rows['returns']['auto']['details'])==Decimal('100.00')
    assert sum(Decimal(p['amount']) for p in rows['marketplace_costs']['auto']['details'])==Decimal('200.00')


def test_operational_wb_sales_are_explicitly_partial_for_accrual_pnl(client):
    seed([('wb','sales','123',date(2026,9,15),'sale',Decimal('1000.12'),1,{'forPay':'800.00'})],date(2026,9,1),date(2026,9,30))
    row=next(r for r in get(client)['rows'] if r['code']=='sales')
    assert row['amount']=='1000.12' and row['status']=='partial' and not row['complete']
    assert any('оперативные' in issue['title'] for issue in row['issues'])


def test_manual_add_and_replace_are_different_and_missing_inputs_do_not_become_zero(client):
    data=get(client);body=values(data)
    body['lines']=[{'code':'sales','mode':'add','amount':'10.00','source_note':'Дополнение','verified':True}]
    report=saved(client,body)
    assert next(r for r in report['rows'] if r['code']=='sales')['amount'] is None
    assert not report['can_close']
    row=next(r for r in report['rows'] if r['code']=='sales');assert row['manual']['mode']=='add'


@pytest.mark.parametrize('change',[{'amount':None},{'source_note':''},{'amount':True},{'amount':1.1},{'code':'salary'},{'code':'loan_principal'}])
def test_invalid_manual_values_and_non_pnl_articles_are_rejected(client,change):
    data=get(client);body=values(data);body['lines'][0].update(change)
    assert client.put(PATH,json=body).status_code==422
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(PnlMonth))==0


def test_unverified_money_does_not_certify_profit(client):
    data=get(client);body=values(data);body['lines'][0]['verified']=False
    report=saved(client,body)
    assert not report['can_close'] and next(r for r in report['totals'] if r['key']=='net_profit')['amount'] is None
    assert transition(client,'close',report).status_code==422


def test_payments_principal_and_tax_cash_are_not_automatically_recognized_as_pnl(client):
    get(client)
    with Session(app.state.engine) as db:
        for kind,code,amount in [('financing','financing','5000'),('cogs_payment','production','1000'),('tax','tax','123.45'),('salary','salary','300'),('opex','rent','50')]:
            db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),period=date(2026,9,1),amount=Decimal(amount),category=code,category_code=code,kind=kind,created_by='fixture',note='Private payroll person' if kind=='salary' else ''))
        db.commit()
    response=client.get(PATH);data=response.json();rows={r['code']:r for r in data['rows']}
    assert rows['sales']['auto']['amount'] is None and rows['taxes']['auto']['amount'] is None
    assert data['bank_tax_payments']=='123.45' and rows['company_opex']['auto']['amount']=='350.00'
    assert 'details' not in rows['company_opex']['auto'] and 'Private payroll person' not in response.text


def test_shipping_setting_prevents_duplicate_recognition(client):
    data=get(client)
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),period=date(2026,9,1),amount=Decimal(50),category='delivery',category_code='delivery',kind='opex',created_by='fixture'));db.commit()
    data=client.get(PATH).json();body=values(data);body['lines']=[]
    report=saved(client,body);assert next(r for r in report['rows'] if r['code']=='delivery')['auto']['amount']=='0.00'
    body={**body,'version':report['version'],'source_hash':report['source_hash'],'settings':{**report['settings'],'delivery_treatment':'journal_opex'}}
    report=saved(client,body);assert next(r for r in report['rows'] if r['code']=='delivery')['auto']['amount']=='50.00'


def test_changed_automatic_sources_block_stale_save(client):
    data=get(client)
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),amount=Decimal(123),category='rent',category_code='rent',kind='opex',created_by='fixture'));db.commit()
    assert client.put(PATH,json=values(data)).status_code==409


def test_closing_freezes_values_reopening_keeps_immutable_history(client):
    report=saved(client,values(get(client)));response=transition(client,'close',report);assert response.status_code==200,response.text
    closed=response.json();assert closed['status']=='closed' and closed['history_count']==1
    assert client.put(PATH,json=values(closed)).status_code==409
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),amount=Decimal(99),category='rent',category_code='rent',kind='opex',created_by='fixture'));db.commit()
    assert next(r for r in client.get(PATH).json()['totals'] if r['key']=='net_profit')['amount']=='300.00'
    reopened=transition(client,'reopen',closed);assert reopened.status_code==200,reopened.text
    assert reopened.json()['status']=='draft' and reopened.json()['version']>closed['version']
    assert len(client.get(PATH+'/history').json()['items'])==2
    with pytest.raises(Exception):
        with app.state.engine.begin() as db:db.execute(text("UPDATE pnl_revisions SET reason='changed'"))


def test_frozen_evidence_keeps_marketplace_breakdown_and_omits_payroll_details(client,monkeypatch):
    sold={'docTypeName':'Продажа','sellerOperName':'Продажа','quantity':1,'nmId':123,'retailPriceWithDisc':1000,'forPay':800}
    seed([('wb','finance','123',date(2026,9,15),'unclassified',None,None,sold)],date(2026,9,1),date(2026,9,30),wb_finance=True)
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),period=date(2026,9,1),amount=Decimal(50),category='salary',category_code='salary',kind='salary',note='Private payroll person',created_by='fixture'));db.commit()
    monkeypatch.setattr('apps.api.services.cash_ledger.can_payroll',lambda *_:True)
    data=get(client);assert next(r for r in data['rows'] if r['code']=='company_opex')['auto']['details']
    report=saved(client,values(data));closed=transition(client,'close',report);assert closed.status_code==200,closed.text
    monkeypatch.setattr('apps.api.services.cash_ledger.can_payroll',lambda *_:False)
    result=client.get(PATH);rows={r['code']:r for r in result.json()['rows']}
    assert sum(Decimal(p['amount']) for p in rows['sales']['auto']['details'] if p['amount'] is not None)==Decimal('1000.00')
    assert 'details' not in rows['company_opex']['auto'] and 'Private payroll person' not in result.text


def test_month_and_tenant_boundaries_and_read_only_rights(client):
    get(client)
    for month in ('2026-00','2026-13','bad','1999-12'):assert client.get('/pnl/'+month).status_code==422
    own=saved(client,values(client.get(PATH).json()))
    login(client,'viewer');assert client.get(PATH).status_code==403
    app.dependency_overrides[actor]=lambda:{'id':'other','tenant_id':'other','roles':['finance']}
    other=client.get(PATH);assert other.status_code==200 and other.json()['version']==0
    assert client.put(PATH,json=values(own)).status_code==409


def test_tampered_closed_cache_is_never_presented_as_verified(client):
    report=saved(client,values(get(client)));assert transition(client,'close',report).status_code==200
    with Session(app.state.engine) as db:
        book=db.scalar(select(PnlMonth).where(PnlMonth.tenant_id=='demo'))
        book.closed_snapshot={**book.closed_snapshot,'month':'1999-01'};db.commit()
    assert client.get(PATH).status_code==409


def article(client,name='Сертификация',parent='company_opex'):
    response=client.post('/pnl/articles',json={'name':name,'parent_code':parent})
    assert response.status_code==200,response.text
    return response.json()


def custom(data,entry,**changes):
    parent=next(row for row in data['rows'] if row['code']==entry['parent_code'])
    return {'article_id':entry['id'],'catalog_version':entry['version'],'effect':'additional','amount':'20.01','source_note':'Акт за сентябрь','verified':True,'source_proof':parent['source_proof'],**changes}


def edit_custom(client,data,items):
    return saved(client,{'version':data['version'],'source_hash':data['source_hash'],'settings':data['settings'],'lines':[],'custom_articles':items})


def test_custom_addition_and_detail_exact_stages_no_double_count(client):
    base=saved(client,values(get(client)));extra=article(client);detail=article(client,'Аренда')
    report=edit_custom(client,base,[custom(base,extra),custom(base,detail,effect='detail',amount='40.15')])
    totals={row['key']:row for row in report['totals']};rows={row['code']:row for row in report['rows']}
    assert totals['gross_profit']['amount']=='600.00' and totals['net_profit']['amount']=='279.99'
    assert rows['company_opex']['amount']=='100.00' and rows['company_opex']['breakdown']['remainder']=='59.85'
    assert 'custom:'+detail['id'] not in totals['net_profit']['row_codes']
    assert report['can_close'] and len(report['layout'])==24
    assert report['layout'].index({'kind':'row','code':'custom:'+extra['id']})==report['layout'].index({'kind':'row','code':'company_opex'})+1
    # An old client omitting the composition preserves all bindings.
    preserved=saved(client,{'version':report['version'],'source_hash':report['source_hash'],'settings':report['settings'],'lines':[{'code':r['code'],**r['manual'],'amount':'999.99'} for r in report['rows'] if r.get('custom')]})
    assert next(t for t in preserved['totals'] if t['key']=='net_profit')['amount']=='279.99'
    assert len([r for r in preserved['rows'] if r.get('custom')])==2


def test_custom_blank_and_unverified_detail_blocks_close_but_not_profit(client):
    base=saved(client,values(get(client)));entry=article(client,'Аренда')
    report=edit_custom(client,base,[custom(base,entry,effect='detail',amount=None,source_note='',verified=False,source_proof=None)])
    assert not report['can_close'] and transition(client,'close',report).status_code==422
    assert next(r for r in report['totals'] if r['key']=='net_profit')['amount']=='300.00'
    row=next(r for r in report['rows'] if r.get('custom'));assert row['amount'] is None and not row['complete']
    report=edit_custom(client,report,[custom(report,entry,effect='detail',amount='120.01')])
    parent=next(r for r in report['rows'] if r['code']=='company_opex')
    assert parent['breakdown']['remainder']=='-20.01' and parent['breakdown']['warning']
    assert next(r for r in report['totals'] if r['key']=='net_profit')['amount']=='300.00'


def test_custom_income_negative_correction_and_missing_base(client):
    base=saved(client,values(get(client)));income=article(client,'Начисление партнёра','other_income');expense=article(client)
    report=edit_custom(client,base,[custom(base,income,amount='10.99'),custom(base,expense,amount='-2.01')])
    assert next(t for t in report['totals'] if t['key']=='net_profit')['amount']=='313.00'
    empty=client.get('/pnl/2026-08').json()
    response=client.put('/pnl/2026-08',json={'version':0,'source_hash':empty['source_hash'],'settings':empty['settings'],'custom_articles':[custom(empty,expense)]})
    assert response.status_code==200,response.text
    result=response.json();assert next(r for r in result['rows'] if r['code']=='company_opex')['amount'] is None
    assert next(t for t in result['totals'] if t['key']=='net_profit')['amount'] is None


def test_catalog_optimistic_archive_tenant_isolation_and_snapshot_definition(client):
    base=saved(client,values(get(client)));entry=article(client)
    report=edit_custom(client,base,[custom(base,entry)])
    body={'version':entry['version'],'name':'Сертификация — новое имя','active':False}
    response=client.patch('/pnl/articles/'+entry['id'],json=body);assert response.status_code==200
    assert client.patch('/pnl/articles/'+entry['id'],json=body).status_code==409
    current=client.get(PATH).json()
    assert current['source_hash']==report['source_hash']
    assert next(r for r in current['rows'] if r.get('custom'))['label']=='Сертификация'
    assert edit_custom(client,current,[custom(current,entry)])['can_close']
    other=client.get('/pnl/2026-08').json()
    assert client.put('/pnl/2026-08',json={'version':0,'source_hash':other['source_hash'],'settings':other['settings'],'custom_articles':[custom(other,entry)]}).status_code==422
    from apps.api.pnl_models import PnlArticle
    with Session(app.state.engine) as db:
        db.add(PnlArticle(id='foreign',tenant_id='another',name='Private catalog',parent_code='company_opex'));db.commit()
    assert 'Private catalog' not in client.get('/pnl/articles').text
    assert client.patch('/pnl/articles/foreign',json={**body,'version':1}).status_code==404
    current=client.get(PATH).json();bad=custom(current,entry,article_id='foreign')
    assert client.put(PATH,json={'version':current['version'],'source_hash':current['source_hash'],'settings':current['settings'],'custom_articles':[bad]}).status_code==422
    assert client.get(PATH).json()['version']==current['version']


def test_custom_verification_detects_changed_composition_even_equal_total(client,monkeypatch):
    base=saved(client,values(get(client)));entry=article(client)
    report=edit_custom(client,base,[custom(base,entry)])
    # Date and permissions do not change the parent evidence fingerprint.
    oldproof=next(r for r in report['rows'] if r['code']=='company_opex')['source_proof']
    monkeypatch.setattr(pnl,'today',lambda:date(2026,10,25))
    reread=client.get(PATH).json();assert next(r for r in reread['rows'] if r.get('custom'))['complete']
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),period=date(2026,9,1),amount=Decimal('20.01'),category='certification',category_code='other',kind='opex',created_by='fixture'));db.commit()
    reread=client.get(PATH).json();parent=next(r for r in reread['rows'] if r['code']=='company_opex')
    assert parent['source_proof']!=oldproof and parent['amount']=='100.00' # base manually replaced
    row=next(r for r in reread['rows'] if r.get('custom'));assert not row['manual']['verified'] and not reread['can_close']
    # Echoing an old checked checkbox with a fresh source_hash cannot reverify.
    echo=edit_custom(client,reread,[custom(report,entry)])
    assert not next(r for r in echo['rows'] if r.get('custom'))['complete']
    checked=edit_custom(client,echo,[custom(echo,entry)])
    # The base manual total now also needs explicit review of its changed source.
    assert not checked['can_close']
    parent=next(r for r in checked['rows'] if r['code']=='company_opex')
    reviewed=saved(client,{'version':checked['version'],'source_hash':checked['source_hash'],'settings':checked['settings'],
        'lines':[{'code':'company_opex',**parent['manual'],'verified':True,'source_proof':parent['auto']['basis_hash']}]})
    checked=edit_custom(client,reviewed,[custom(reviewed,entry)])
    assert checked['can_close']
    with Session(app.state.engine) as db:
        ledger=db.scalar(select(OpexEntry).where(OpexEntry.created_by=='fixture'));ledger.category_code='rent';ledger.version+=1;db.commit()
    changed=client.get(PATH).json()
    assert next(r for r in changed['rows'] if r['code']=='company_opex')['auto']['amount']=='20.01'
    assert not next(r for r in changed['rows'] if r.get('custom'))['complete']


def test_custom_closed_snapshot_removed_audit_and_explicit_next_month(client):
    from apps.api.models import Audit
    base=saved(client,values(get(client)));entry=article(client)
    report=edit_custom(client,base,[custom(base,entry)])
    closed=transition(client,'close',report);assert closed.status_code==200,closed.text
    frozen=closed.json()
    assert client.patch('/pnl/articles/'+entry['id'],json={'version':1,'name':'Переименована','active':True}).status_code==200
    assert client.get(PATH).json()['rows']==frozen['rows']
    assert not any(r.get('custom') for r in client.get('/pnl/2026-10').json()['rows'])
    opened=transition(client,'reopen',frozen).json();removed=edit_custom(client,opened,[])
    assert not any(r.get('custom') for r in removed['rows'])
    assert client.get(PATH+'/history').json()['items'][1]['snapshot']['rows']==frozen['rows']
    with Session(app.state.engine) as db:
        audit=db.scalars(select(Audit).where(Audit.action=='pnl.custom_articles_saved')).all()
        assert any(change['action']=='remove' for event in audit for change in event.detail['changes'])


@pytest.mark.parametrize('changes',[{'amount':1.1},{'amount':True},{'amount':'1.001'},{'catalog_version':0},{'effect':'multiply'},{'verified':True,'source_proof':None}])
def test_custom_rejects_inexact_or_unprovable_input(client,changes):
    base=saved(client,values(get(client)));entry=article(client)
    response=client.put(PATH,json={'version':base['version'],'source_hash':base['source_hash'],'settings':base['settings'],'custom_articles':[custom(base,entry,**changes)]})
    assert response.status_code==422,response.text


def test_custom_duplicate_and_changed_catalog_versions_are_atomic(client):
    base=saved(client,values(get(client)));entry=article(client)
    body={'version':base['version'],'source_hash':base['source_hash'],'settings':base['settings'],'custom_articles':[custom(base,entry),custom(base,entry)]}
    assert client.put(PATH,json=body).status_code==422
    assert client.patch('/pnl/articles/'+entry['id'],json={'version':1,'name':'Changed','active':True}).status_code==200
    body['custom_articles']=body['custom_articles'][:1]
    assert client.put(PATH,json=body).status_code==409
    assert client.get(PATH).json()['version']==base['version']


def test_custom_parent_proof_independent_of_payroll_reader_and_changes_with_base(client,monkeypatch):
    base=saved(client,values(get(client)));entry=article(client)
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),amount=Decimal(10),category='salary',category_code='salary',kind='salary',note='Do not expose person',created_by='fixture'));db.commit()
    base=client.get(PATH).json();report=edit_custom(client,base,[custom(base,entry)])
    monkeypatch.setattr('apps.api.services.cash_ledger.can_payroll',lambda *_:True)
    privileged=client.get(PATH).json()
    monkeypatch.setattr('apps.api.services.cash_ledger.can_payroll',lambda *_:False)
    regular=client.get(PATH).json()
    assert next(r for r in regular['rows'] if r.get('custom'))['complete']
    assert next(r for r in privileged['rows'] if r['code']=='company_opex')['source_proof']==next(r for r in regular['rows'] if r['code']=='company_opex')['source_proof']
    assert 'Do not expose person' not in json.dumps(regular,ensure_ascii=False)
    proof=next(r for r in regular['rows'] if r['code']=='company_opex')['auto']['basis_hash']
    body={'version':regular['version'],'source_hash':regular['source_hash'],'settings':regular['settings'],'lines':[{'code':'company_opex','mode':'replace','amount':'120.01','source_note':'Изменён итог компании','verified':True,'source_proof':proof}],'custom_articles':[custom(regular,entry)]}
    updated=saved(client,body)
    assert not next(r for r in updated['rows'] if r.get('custom'))['complete']
    login(client,'viewer');assert client.get('/pnl/articles').status_code==403
    assert client.post('/pnl/articles',json={'name':'Forbidden','parent_code':'sales'}).status_code==403
