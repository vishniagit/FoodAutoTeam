"""Versioned article decisions shared by statement facts and monthly plans."""
from datetime import date
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from ..opex_models import CashRule, OpexEntry, CashMonthlyPlan
from ..pnl_models import PnlMonth
from .cash_import import normalize, digest
from . import cash_categories
from .operations import claim
from .audit import log

PREFIX = 'статья:'


def label_key(label, direction, source_id=None, applies_to='all'):
    label = normalize(label)
    if not label: return None
    return f'{PREFIX}{direction}:{label}' if source_id is None and applies_to == 'all' else f'{PREFIX}{source_id or "*"}:{applies_to}:{direction}:{label}'


def decode(rule):
    key = rule.match_text
    result = {'source_id': None, 'applies_to': 'all', 'direction': None, 'label': None,
              'match_type': 'counterparty', 'id': rule.id, 'version': rule.version,
              'match_text': key, 'category_code': rule.category_code, 'kind': rule.kind}
    if key.startswith(PREFIX):
        parts = key[len(PREFIX):].split(':', 3)
        if parts[0] in {'in', 'out'}:
            result.update(direction=parts[0], label=key[len(PREFIX)+len(parts[0])+1:], match_type='label')
        elif len(parts) == 4:
            result.update(source_id=None if parts[0]=='*' else parts[0], applies_to=parts[1], direction=parts[2], label=parts[3], match_type='label')
    elif key.startswith('expense:'):
        _, condition, value = key.split(':', 2)
        labels = {'counterparty': 'Контрагент', 'description': 'Описание содержит', 'account': 'Счёт'}
        result.update(direction='out', label=f'{labels.get(condition, condition)}: {value}', match_type=condition)
    return result


def operation_label(value):
    source = value.get('source') or {}
    return source.get('label') or source.get('article_label') or value.get('category', '')


def precedence_keys(label,direction,source_id=None,applies_to='actual'):
    keys = []
    if source_id:
        keys += [label_key(label, direction, source_id, applies_to), label_key(label, direction, source_id)]
    keys += [label_key(label, direction, None, applies_to), label_key(label, direction)]
    return keys


def resolve(db, tenant, label, direction, source_id=None, applies_to='actual', counterparty='', description='', account=''):
    keys=precedence_keys(label,direction,source_id,applies_to)
    if counterparty: keys.append(normalize(counterparty))
    rules = {row.match_text: row for row in db.scalars(select(CashRule).where(CashRule.tenant_id==tenant, CashRule.match_text.in_([k for k in keys if k])))}
    rule = next((rules[key] for key in keys if key in rules), None)
    if rule: return rule
    if direction != 'out': return None
    from .expense_suggestions import matching_rule
    return matching_rule(db, tenant, counterparty=counterparty, description=description, account=account)


def validate_target(db, user, label, direction, category_code, kind, source_id=None, applies_to='all'):
    from .cash_ledger import payroll_required
    # Source labels can contain personal names even when the proposed category is ordinary.
    payroll_required(db, user)
    key=label_key(label,direction,source_id,applies_to)
    if applies_to not in {'all','actual','plan'} or direction not in {'in','out'} or not key or len(key)>300:
        raise HTTPException(422,'Выберите исходную статью, направление и область правила')
    if source_id:
        from ..finance_source_models import FinancialLinkedSource
        if not db.scalar(select(FinancialLinkedSource.id).where(FinancialLinkedSource.tenant_id==user['tenant_id'],FinancialLinkedSource.id==source_id)):
            raise HTTPException(404,'Источник не найден')
    spec = cash_categories.spec(db,user['tenant_id'],category_code)
    if not spec or not spec['active'] or spec['kind'] != kind or not cash_categories.allows_direction(spec,direction):
        raise HTTPException(422,'Статья не соответствует назначению или направлению платежа')
    return spec


def _records(db, tenant, label, direction, source_id, applies_to):
    closed=set(db.scalars(select(PnlMonth.month).where(PnlMonth.tenant_id==tenant,PnlMonth.status=='closed')))
    from .expense_requests import allocated_payment_amounts
    entries=list(db.scalars(select(OpexEntry).where(OpexEntry.tenant_id==tenant,OpexEntry.deleted_at.is_(None),OpexEntry.direction==direction))) if applies_to!='plan' else []
    allocated=allocated_payment_amounts(db,tenant,[entry.id for entry in entries])
    existing_rules=set(db.scalars(select(CashRule.match_text).where(CashRule.tenant_id==tenant)))
    proposed_key=label_key(label,direction,source_id,applies_to)
    result=[]
    for model, records, purpose in ((OpexEntry,entries,'actual'),(CashMonthlyPlan,list(db.scalars(select(CashMonthlyPlan).where(CashMonthlyPlan.tenant_id==tenant))) if applies_to!='actual' and direction=='out' else [],'plan')):
        for row in records:
            source=row.source or {}
            if source_id and source.get('linked_source_id') != source_id and getattr(row,'source_id',None)!=source_id: continue
            if normalize(operation_label({'source':source,'category':row.category})) != normalize(label): continue
            period=row.period or (row.day.replace(day=1) if purpose=='actual' else None)
            scope=source.get('linked_source_id') or getattr(row,'source_id',None)
            precedence=precedence_keys(label,direction,scope,purpose)
            higher_priority=proposed_key in precedence and bool(existing_rules.intersection(precedence[:precedence.index(proposed_key)]))
            protected=bool(source.get('manual_override') or source.get('resolved_import_issue') or source.get('split_key') or period in closed
                or purpose=='actual' and row.day.replace(day=1) in closed
                or higher_priority or purpose=='actual' and (row.source_key is None or allocated.get(row.id)))
            result.append((row,purpose,protected))
    return result


def preview(db,user,label,direction,category_code,kind,*,source_id=None,applies_to='all',version=None):
    spec=validate_target(db,user,label,direction,category_code,kind,source_id,applies_to)
    key=label_key(label,direction,source_id,applies_to)
    rule=db.scalar(select(CashRule).where(CashRule.tenant_id==user['tenant_id'],CashRule.match_text==key))
    observed=rule.version if rule else 0
    if version is not None and version!=observed:raise HTTPException(409,'Правило изменилось; повторите предпросмотр')
    records=_records(db,user['tenant_id'],label,direction,source_id,applies_to)
    amounts={purpose:sum((row.amount for row,p,protected in records if p==purpose and not protected),Decimal(0)) for purpose in ('actual','plan')}
    basis={'key':key,'version':observed,'target':spec,'records':sorted((row.id,row.version,purpose,protected,str(row.amount),row.kind,row.category_code,str(row.period),digest(row.source or {})) for row,purpose,protected in records)}
    return {'id':rule.id if rule else None,'version':observed,'preview_hash':digest(basis),
        'operations':sum(p=='actual' and not protected for _,p,protected in records),
        'monthly_plans':sum(p=='plan' and not protected for _,p,protected in records),
        'protected_count':sum(protected for _,_,protected in records),
        'amounts':{**{p:format(value,'.2f') for p,value in amounts.items()},'combined':format(sum(amounts.values()),'.2f')}}


def save(db,user,label,direction,category_code,kind,*,source_id=None,applies_to='all',version=None,preview_hash=None):
    from .cash_ledger import ledger_lock
    ledger_lock(db,user['tenant_id'])
    observed=preview(db,user,label,direction,category_code,kind,source_id=source_id,applies_to=applies_to,version=version)
    if preview_hash is not None and preview_hash!=observed['preview_hash']:raise HTTPException(409,'Операции или статьи изменились; повторите предпросмотр')
    if (observed['version'] or source_id or applies_to!='all') and (version is None or preview_hash is None):
        raise HTTPException(409,'Для изменения правила нужны его версия и предпросмотр')
    rule=db.scalar(select(CashRule).where(CashRule.tenant_id==user['tenant_id'],CashRule.match_text==label_key(label,direction,source_id,applies_to)).with_for_update())
    if rule:
        claim(db,rule,observed['version']);rule.category_code=category_code;rule.kind=kind
    else:
        rule=CashRule(tenant_id=user['tenant_id'],match_text=label_key(label,direction,source_id,applies_to),category_code=category_code,kind=kind);db.add(rule)
    db.flush();changed=plans=0
    from .cash_audit import save_revision
    spec=cash_categories.spec(db,user['tenant_id'],category_code)
    for row,purpose,protected in _records(db,user['tenant_id'],label,direction,source_id,applies_to):
        if protected or row.kind==kind and row.category_code==category_code:continue
        original_label=operation_label({'source':row.source,'category':row.category}) or label
        if purpose=='actual':save_revision(db,user,row)
        claim(db,row,row.version)
        row.kind=kind;row.category_code=category_code;row.category=spec['name']
        row.source={**(row.source or {}),'label':original_label,'classification_rule_id':rule.id,'classification_rule_version':rule.version}
        if purpose=='actual':
            row.review=bool(row.source.get('issues')) or row.period is None
            save_revision(db,user,row);changed+=1
        else:plans+=1
    log(db,user,'cash.label_rule_saved',{'rule_id':rule.id,'version':rule.version,'reclassified':changed,'monthly_plans':plans})
    db.flush()
    from .finance_new_articles import sync_tasks
    sync_tasks(db,user)  # the mapped name's «куда отнести?» task closes
    return {**decode(rule),'reclassified':changed,'monthly_plans':plans,'protected_count':observed['protected_count']}


def unknown_labels(db,user,source_id=None):
    groups={}
    for model,purpose in ((OpexEntry,'actual'),(CashMonthlyPlan,'plan')):
        query=select(model).where(model.tenant_id==user['tenant_id'],model.kind=='unclassified')
        if purpose=='actual':query=query.where(model.deleted_at.is_(None))
        # The earliest operation supplies the display spelling when variants normalize to one key.
        day = model.day if purpose == 'actual' else model.period
        for row in db.scalars(query.order_by(day, model.created_at, model.id)):
            source=row.source or {};scope=source.get('linked_source_id') or getattr(row,'source_id',None)
            if source_id is not None and scope!=source_id:continue
            original=(operation_label({'source':source,'category':row.category}) or '').strip()
            label=normalize(original)
            if not label:continue
            direction=row.direction if purpose=='actual' else 'out'
            # The rule key stays normalized; people see the name as written in the workbook.
            group=groups.setdefault((label,direction,scope),{'label':label,'display_label':original,'direction':direction,'source_id':scope,'count':0,'amount':Decimal(0),'operations':0,'monthly_plans':0})
            group['count']+=1;group['amount']+=row.amount;group['operations' if purpose=='actual' else 'monthly_plans']+=1
    for item in groups.values():
        rule=db.scalar(select(CashRule).where(CashRule.tenant_id==user['tenant_id'],
            CashRule.match_text==label_key(item['label'],item['direction'],item['source_id'])))
        item.update(amount=format(item['amount'],'.2f'),version=rule.version if rule else 0,rule_id=rule.id if rule else None)
    return sorted(groups.values(),key=lambda item:(item['direction'],-Decimal(item['amount'])))
