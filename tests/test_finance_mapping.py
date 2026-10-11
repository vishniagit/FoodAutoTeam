from decimal import Decimal
import pytest
from apps.api.services import finance_mapping as service


def rule(source,target,basis='row_sku'):return {'source_article':source,'article_code':target,'allocation':basis}
def row(identity,article,amount,sku='sku1',**changes):return {'id':identity,'article':article,'amount':amount,'sku_id':sku,'sku_current':True,'day':'2026-10-01','channel':'WB','account':'manual%_',**changes}


def test_signed_expense_refund_and_tied_remainders_preserve_exact_source():
    result=service.calculate([row('r1','sales','1.00','a'),row('r2','sales','1.00','b'),row('r3','sales','1.00','c'),row('expense','subscription','-0.02',None),row('refund','return','-0.50','a')],
        [rule('sales','revenue'),rule('subscription','storage','revenue_proportional'),rule('return','returns')])
    expense=next(item for item in result['items'] if item['source_line_id']=='expense')
    assert [item['amount'] for item in expense['shares']]==['-0.01','-0.01','0.00']
    assert expense['allocation_sum']=='-0.02' and result['totals']['registered']=='2.48'
    assert not result['sku_profit_claimed'] and not result['legacy_pnl_changed']


def test_account_only_is_not_sku_profit_and_missing_mapping_is_not_zero():
    result=service.calculate([row('one','fee','-25.00',None),row('unknown','new_opaque_operation','-10.00')],[rule('fee','other','account_only')])
    assert result['state']=='unmatched' and result['unmatched'][0]['allocated'] is None
    assert result['items'][0]['shares']==[{'sku_id':None,'amount':'-25.00','basis_revenue':None,'account_bucket':True,'sku_profit_claimed':False}]
    assert result['totals']['unmatched_registered']=='-10.00'


def test_no_positive_same_day_account_revenue_cannot_supply_equal_or_cross_scope_basis():
    inputs=[row('rev','sales','100.00',account='other'),row('zero','sales','0.00'),row('cost','fee','-10.00',None),row('next_day','sales','200.00',day='2026-10-02')]
    result=service.calculate(inputs,[rule('sales','revenue'),rule('fee','storage','revenue_proportional')])
    assert result['unmatched'][0]['reason']=='positive_mapped_revenue_basis_missing'
    assert result['unmatched'][0]['allocated'] is None


def test_exact_uneven_large_cent_allocation_and_reversal_keep_money_without_float():
    shares=service.shares(999999999999999999,{'a':1,'b':3,'c':7})
    assert sum(shares.values())==999999999999999999
    assert service.shares(-999999999999999999,{'a':1,'b':3,'c':7})=={key:-value for key,value in shares.items()}
    assert service.cents(Decimal('-9999999999999999.99'))==-999999999999999999


@pytest.mark.parametrize('value',['NaN','Infinity','0.001','10000000000000000.00',True,1.1])
def test_invalid_money_fails_closed_not_partial_projection(value):
    result=service.calculate([row('valid','sales','10.00'),row('bad','sales',value)],[rule('sales','revenue')])
    assert result['state']=='insufficient_data' and result['totals'] is None and result['items']==[]


def test_source_cap_unknown_and_tenant_missing_sku_unmatched():
    result=service.calculate([row('one','sales','10.00')],[rule('sales','revenue')],source_complete=False)
    assert result['totals'] is None and not result['source_rows_known']
    result=service.calculate([row('one','sales','10.00',sku_current=False)],[rule('sales','revenue')])
    assert result['unmatched'][0]['reason']=='tenant_sku_missing_or_unverified'
    empty=service.calculate([],[rule('sales','revenue')])
    assert empty['state']=='insufficient_data' and empty['totals'] is None and empty['registered_rows']==0


def test_mapping_exact_literals_duplicates_and_unknown_targets_rejected():
    mapped=[rule('literal%_','revenue')]
    assert service.calculate([row('one','literalXX','10.00')],mapped)['state']=='unmatched'
    for invalid in ([*mapped,*mapped],[rule('x','fake_tax')],[rule('x','revenue','equal_weights')]):
        with pytest.raises(ValueError):service.rules(invalid)


def test_cartesian_share_growth_is_rejected_before_any_allocation(monkeypatch):
    rows=[row('gross'+str(index),'sales','1.00','sku'+str(index)) for index in range(99)]
    rows.extend(row('expense'+str(index),'fee','-1.00',None) for index in range(102))
    def forbidden(*_):raise AssertionError('No share dictionaries may be created beyond the budget')
    monkeypatch.setattr(service,'shares',forbidden)
    result=service.calculate(rows,[rule('sales','revenue'),rule('fee','storage','revenue_proportional')])
    assert result['reason']=='projected_share_limit_exceeded' and result['totals'] is None
    assert result['projected_shares']==10197 and result['items']==[] and result['unmatched']==[]
