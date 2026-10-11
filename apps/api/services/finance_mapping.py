"""Independent v55 manual mapping projection. No legacy P&L/ledger writes."""
from decimal import Decimal,InvalidOperation
from datetime import date
from hashlib import sha256
import json

ARTICLES={'revenue','returns','commission','logistics','storage','penalty','ads','cost','compensation','other'}
BASES={'row_sku','account_only','revenue_proportional'}
MAX_MINOR=999999999999999999
MAX_ROWS=10000
MAX_PROJECTED_SHARES=10000


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def digest(value):return sha256(canonical(value)).hexdigest()


def canonical_ascii(value):return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode('ascii')


def cents(value):
    if isinstance(value,(bool,float)) or not isinstance(value,(str,Decimal)):raise ValueError('Exact signed money must be a decimal string')
    try:amount=Decimal(value)
    except (ValueError,TypeError,InvalidOperation):raise ValueError('Invalid signed financial amount') from None
    if not amount.is_finite() or abs(amount)>Decimal(MAX_MINOR)/100 or amount*100!=(amount*100).to_integral_value():
        raise ValueError('Signed amount is outside exact cent bounds')
    return int(amount*100)


def money(value):
    sign='-' if value<0 else '';value=abs(value)
    return f'{sign}{value//100}.{value%100:02d}'


def text(value,maximum):
    return isinstance(value,str) and 1<=len(value)<=maximum and value==value.strip() and not any(ord(c)<32 for c in value)


def rules(value):
    if not isinstance(value,list) or not 1<=len(value)<=100:raise ValueError('Mapping requires 1–100 explicit rules')
    result={}
    for rule in value:
        if not isinstance(rule,dict) or set(rule)!={'source_article','article_code','allocation'}:raise ValueError('Unknown mapping rule fields')
        source=rule['source_article']
        if not text(source,80) or source in result or rule['article_code'] not in ARTICLES or rule['allocation'] not in BASES:
            raise ValueError('Invalid or duplicate exact article mapping')
        result[source]=rule
    return result


def shares(total,weights):
    """Signed largest-remainder cents, deterministic tie by tenant SKU ID."""
    if type(total) is not int or not weights or any(not text(key,100) or type(value) is not int or value<=0 for key,value in weights.items()):raise ValueError('Explicit positive integer revenue weights are required')
    denominator=sum(weights.values())
    if denominator<=0:raise ValueError('A positive revenue basis is required')
    absolute=abs(total)
    quotients={key:absolute*weight//denominator for key,weight in weights.items()}
    fractions={key:absolute*weight%denominator for key,weight in weights.items()}
    residue=absolute-sum(quotients.values())
    for key in sorted(weights,key=lambda key:(-fractions[key],key))[:residue]:quotients[key]+=1
    sign=-1 if total<0 else 1
    return {key:sign*amount for key,amount in sorted(quotients.items())}


def calculate(source_rows,configuration,*,source_complete=True):
    mapping=rules(configuration)
    if not source_complete or len(source_rows)>MAX_ROWS:
        return {'state':'insufficient_data','reason':'selected_sources_exceed_supported_bounds','items':[],
            'unmatched':[],'totals':None,'source_rows_known':False,'legacy_pnl_changed':False}
    if not source_rows:
        return {'state':'insufficient_data','reason':'no_registered_lines_in_selected_period','items':[],
            'unmatched':[],'totals':None,'source_rows_known':True,'registered_rows':0,'legacy_pnl_changed':False}
    rows=[];seen=set()
    for item in source_rows:
        try:
            if not isinstance(item,dict) or not text(item.get('id'),100) or item['id'] in seen or not text(item.get('article'),80):raise ValueError
            day=date.fromisoformat(item['day'])
            if not 2000<=day.year<=2100 or not text(item.get('channel'),10) or not text(item.get('account'),120):raise ValueError
            sku=item.get('sku_id')
            if sku is not None and not text(sku,100):raise ValueError
            amount=cents(item['amount'])
        except (KeyError,TypeError,ValueError):
            return {'state':'insufficient_data','reason':'invalid_registered_financial_source','items':[],
                'unmatched':[],'totals':None,'source_rows_known':False,'legacy_pnl_changed':False}
        seen.add(item['id']);rows.append({**item,'minor':amount,'day':day.isoformat()})
    weights={}
    for row in rows:
        rule=mapping.get(row['article'])
        if rule and rule['article_code']=='revenue' and rule['allocation']=='row_sku' and row.get('sku_current') is True and row['sku_id'] and row['minor']>0:
            scope=(row['day'],row['channel'],row['account'])
            cohort=weights.setdefault(scope,{})
            cohort[row['sku_id']]=cohort.get(row['sku_id'],0)+row['minor']
    projected_shares=0
    for row in rows:
        rule=mapping.get(row['article'])
        if rule is None:continue
        if rule['allocation']=='revenue_proportional':projected_shares+=len(weights.get((row['day'],row['channel'],row['account']),{}))
        elif rule['allocation']=='account_only' or row.get('sku_current') is True and row.get('sku_id'):projected_shares+=1
    if projected_shares>MAX_PROJECTED_SHARES:
        return {'state':'insufficient_data','reason':'projected_share_limit_exceeded','items':[],'unmatched':[],
            'totals':None,'source_rows_known':True,'registered_rows':len(rows),'projected_shares':projected_shares,
            'projected_share_limit':MAX_PROJECTED_SHARES,'legacy_pnl_changed':False}
    result=[];unmatched=[]
    for row in sorted(rows,key=lambda item:item['id']):
        rule=mapping.get(row['article']);scope=(row['day'],row['channel'],row['account'])
        base={'source_line_id':row['id'],'source_article':row['article'],'amount':money(row['minor']),
            'day':row['day'],'channel':row['channel'],'account':row['account']}
        reason=None
        if rule is None:reason='no_explicit_mapping'
        elif rule['allocation']=='row_sku' and (not row.get('sku_id') or row.get('sku_current') is not True):reason='tenant_sku_missing_or_unverified'
        elif rule['allocation']=='revenue_proportional' and not weights.get(scope):reason='positive_mapped_revenue_basis_missing'
        if reason:
            unmatched.append({**base,'reason':reason,'allocated':None});continue
        allocation=rule['allocation']
        assigned=shares(row['minor'],weights[scope]) if allocation=='revenue_proportional' else {row['sku_id'] if allocation=='row_sku' else None:row['minor']}
        result.append({**base,'article_code':rule['article_code'],'allocation':allocation,
            'shares':[{'sku_id':key,'amount':money(value),'basis_revenue':money(weights[scope][key]) if allocation=='revenue_proportional' else None,
                'account_bucket':key is None,'sku_profit_claimed':False} for key,value in assigned.items()],
            'rounding':'signed_largest_remainder_stable_sku_id' if allocation=='revenue_proportional' else 'none',
            'allocation_sum':money(sum(assigned.values()))})
    mapped=sum(cents(item['amount']) for item in result);missing=sum(cents(item['amount']) for item in unmatched)
    return {'state':'available' if not unmatched else 'unmatched','items':result,'unmatched':unmatched,
        'totals':{'registered':money(sum(row['minor'] for row in rows)),'mapped':money(mapped),'unmatched_registered':money(missing)},
        'source_rows_known':True,'registered_rows':len(rows),'sign_basis':'preserve_registered_signed_amount_no_inferred_reversal',
        'account_coverage_verified':False,'sku_profit_claimed':False,'legacy_pnl_changed':False,'external_writes':0}
