"""Tenant cash ledger with accrual totals and a separate payroll boundary."""
from collections import defaultdict
from datetime import date, timedelta
from calendar import monthrange
from decimal import Decimal
from hashlib import sha256
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy import and_, or_, select, text
from copy import deepcopy
from ..models import now
from ..opex_models import OpexEntry as Entry, CashAccount, CashCategory, CashImport, CashPayrollGrant, CashPolicy, CashRule, CashMonthlyPlan
from .cash_import import CATEGORIES, KINDS, digest, normalize
from .opex import money
from .operations import claim
from .audit import log


def can_payroll(db, user):
    # Demo roles are public identities. A grant can only name a real login.
    if user.get('id') == 'system:finance-source-sync':
        from .finance_source_access import payroll_delegate_allowed
        return payroll_delegate_allowed(db,user)
    return not user.get('demo', False) and not user['id'].startswith('demo:') and bool(db.scalar(
        select(CashPayrollGrant.id).where(CashPayrollGrant.tenant_id == user['tenant_id'],
        CashPayrollGrant.subject_hash == sha256(user['id'].encode()).hexdigest())))


def payroll_required(db, user):
    if not can_payroll(db, user): raise HTTPException(403, 'Нужно личное право finance.payroll')


def seed(db, tenant):
    from .cash_categories import default_direction, default_pnl
    existing = set(db.scalars(select(CashCategory.code).where(CashCategory.tenant_id == tenant)))
    for code, (name, kind, _) in CATEGORIES.items():
        if code not in existing: db.add(CashCategory(tenant_id=tenant, code=code, name=name, kind=kind,
                                                   direction=default_direction(kind),pnl_code=default_pnl(code,kind)))
    if not db.scalar(select(CashAccount.id).where(CashAccount.tenant_id == tenant, CashAccount.code == 'manual')):
        db.add(CashAccount(tenant_id=tenant, code='manual', name='Ручной учёт', opening_on=date(2000, 1, 1), opening_balance=0, opening_verified=False))
    db.flush()


def visible_query(db, user, include_deleted=False):
    q = select(Entry).where(Entry.tenant_id == user['tenant_id'])
    if not include_deleted: q = q.where(Entry.deleted_at.is_(None))
    if not can_payroll(db, user):
        q = q.where(or_(Entry.source['split_payroll'].as_boolean().is_(None), Entry.source['split_payroll'].as_boolean().is_(False)))
        q = q.where(Entry.kind != 'salary', Entry.category_code != 'salary', or_(Entry.source_key.is_(None), Entry.review.is_(False)))
        from ..cash_audit_models import CashEntryRevision as Revision
        private_history = select(Revision.id).where(Revision.tenant_id == user['tenant_id'], Revision.entry_id == Entry.id,
            or_(Revision.snapshot['kind'].as_string() == 'salary', Revision.snapshot['category_code'].as_string() == 'salary')).exists()
        q = q.where(~private_history)
    return q


def owned(db, user, identity, include_deleted=False):
    row = db.scalar(visible_query(db, user, include_deleted).where(Entry.id == identity).with_for_update())
    if row is None: raise HTTPException(404, 'Операция не найдена')
    return row


def present(row):
    return {'id': row.id, 'version': row.version, 'paid_on': str(row.day), 'period': str(row.period or row.day.replace(day=1)),
            **{key: getattr(row, key) for key in ('account', 'direction', 'kind', 'category', 'category_code', 'counterparty', 'note', 'planned', 'review', 'source', 'links')},
            'amount': money(row.amount), 'vat': money(row.vat) if row.vat is not None else None}


def validate(db, user, values):
    from .pnl_period_lock import assert_month_open
    assert_month_open(db, user['tenant_id'], values.get('period'), values.get('day'))
    from zoneinfo import ZoneInfo
    if values.get('day') and values['day'] > now().astimezone(ZoneInfo('Europe/Moscow')).date() and not values.get('planned'):
        raise HTTPException(422, 'Будущая дата платежа требует плановой операции')
    if values['kind'] == 'salary' or values.get('category_code') == 'salary': payroll_required(db, user)
    if values.get('category_code') == 'salary': values['kind'] = 'salary'
    account = db.scalar(select(CashAccount).where(CashAccount.tenant_id == user['tenant_id'], CashAccount.code == values['account']))
    if not account: raise HTTPException(422, 'Выберите существующий счёт')
    from .cash_categories import spec, allows_direction
    category = spec(db,user['tenant_id'],values.get('category_code',''))
    if category:
        if not category['active'] or values['kind'] != category['kind'] or not allows_direction(category,values['direction']): raise HTTPException(422, 'Статья не соответствует назначению или направлению операции')
        values['category'] = category['name']
    elif values['kind'] != 'unclassified': raise HTTPException(422, 'Выберите статью из справочника')
    else: values['category'] = 'Без статьи'
    values['review'] = values['kind'] == 'unclassified'
    values['period'] = values['period'].replace(day=1)
    for key, identity in values.get('links', {}).items():
        from ..workspace_models import PurchaseOrder, Receipt
        models = {'purchase_order_id': PurchaseOrder, 'lot_id': Receipt, 'planned_entry_id': Entry}
        model = models.get(key)
        if model is None or not db.scalar(select(model.id).where(model.tenant_id == user['tenant_id'], model.id == identity)):
            raise HTTPException(422, 'Связанный объект не найден в организации')
    return values


def write(db, user, body, identity=None, source_entry=None):
    ledger_lock(db,user['tenant_id'])
    seed(db, user['tenant_id'])
    values = body.model_dump(exclude={'id', 'version', 'create_rule'}, exclude_unset=False)
    values['day'] = values.pop('paid_on')
    values = validate(db, user, values)
    if source_entry:
        provenance=dict(source_entry['source'])
        if not provenance.get('source_owned'): provenance['resolved_import_issue']=True
        values.update(source_key=source_entry['source_key'], source=provenance)
    if identity:
        row = owned(db, user, identity)
        from .pnl_period_lock import assert_entry_open
        assert_entry_open(db, user['tenant_id'], row)
        if (row.source or {}).get('split_key'): raise HTTPException(409, 'Для разделённого платежа используйте «Изменить разделение»')
        from .expense_requests import assert_cash_editable
        assert_cash_editable(db,user['tenant_id'],identity)
        from .cash_audit import save_revision
        save_revision(db, user, row)
        claim(db, row, body.version)
        for key, value in values.items(): setattr(row, key, value)
        if not user.get('_source_review'):
            row.source={**(row.source or {}),'manual_override':True}
    else:
        row = db.scalar(select(Entry).where(Entry.id == str(body.id)))
        if row:
            if row.tenant_id != user['tenant_id']: raise HTTPException(404)
            row = owned(db, user, row.id)
            if any(getattr(row, k) != v for k, v in values.items()): raise HTTPException(409, 'Ключ операции уже использован')
            return row
        row = Entry(id=str(body.id), tenant_id=user['tenant_id'], created_by=user['id'], **values)
        db.add(row)
    db.flush()
    from .cash_audit import save_revision
    save_revision(db, user, row)
    # Audit stores references and versions, never personal bank data.
    log(db, user, 'cash.updated' if identity else 'cash.created', {'id': row.id, 'version': row.version})
    if getattr(body, 'create_rule', False):
        match = normalize(row.counterparty)
        if not match: raise HTTPException(422, 'Для правила нужен контрагент')
        rule = db.scalar(select(CashRule).where(CashRule.tenant_id == user['tenant_id'], CashRule.match_text == match).with_for_update())
        if rule: raise HTTPException(409, 'Правило для контрагента уже существует')
        db.add(CashRule(tenant_id=user['tenant_id'], match_text=match, category_code=row.category_code, kind=row.kind))
        log(db, user, 'cash.rule_created', {'operation_id': row.id})
    return row


LABEL_RULE = 'статья:'


def ledger_lock(db, tenant):
    """One import/write view of the tenant journal, shared with linked-source jobs."""
    if db.get_bind().dialect.name=='postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key,0))'),{'key':'cash-ledger-import:'+tenant})
    elif db.get_bind().dialect.name=='sqlite':
        connection=db.connection()
        if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN IMMEDIATE')


def resolve_rule(db, tenant, label, direction, source_id=None, applies_to='actual', counterparty='', description='', account=''):
    from .cash_rules import resolve
    return resolve(db,tenant,label,direction,source_id,applies_to,counterparty,description,account)


def unknown_labels(db, user, source_id=None):
    """Workbook articles of outgoing operations that no rule classifies yet."""
    from .cash_rules import unknown_labels as labels
    return labels(db,user,source_id)


def statement_key(account, day, direction, amount):
    return (account, str(day), direction, format(Decimal(amount).quantize(Decimal('.01')), 'f'))


def workbook_imports(tenant):
    return select(CashImport).where(CashImport.tenant_id == tenant,
        CashImport.snapshot['bank_statement']['document'].as_string().is_(None))


def match_statement(db, tenant, operations, *, bank=False):
    """Recognize already imported bank payments independently of file, sheet and line.

    The owner re-uploads an updated workbook: rows get inserted, the file gets a new
    identity. Financial coordinates and original metadata must identify a unique
    payment; ambiguous repeated payments remain under review. Deleted imports stay
    matched so a removed payment is never resurrected. Manual entries are not matched.
    """
    existing = defaultdict(list);by_source={}
    for entry in db.scalars(select(Entry).where(Entry.tenant_id == tenant, Entry.source_key.is_not(None)).order_by(Entry.day, Entry.created_at, Entry.id)):
        if not (entry.source or {}).get('document'): continue
        existing[statement_key(entry.account, entry.day, entry.direction, entry.amount)].append(entry)
        by_source[entry.source_key]=entry
        if bank and entry.source.get('bank_source_key'):
            by_source[entry.source['bank_source_key']] = entry
    groups=defaultdict(list)
    for operation in operations:
        if not operation.get('paid_on'): continue
        key = statement_key(operation['account'], operation['paid_on'], operation['direction'], operation['amount'])
        groups[key].append(operation)
    matched={};used=set()
    def issue(operation,code,identity=None):
        problem={'code':code,**({'existing_id':identity} if identity else {})}
        if problem not in operation.setdefault('issues',[]):operation['issues'].append(problem)
        operation['review']=True
    def signature(value):return (normalize(value.get('counterparty','')),normalize(value.get('note','')))
    def pair(operation,entry):
        operation['existing_id']=entry.id;matched[entry.id]=operation['source_key'];used.add(entry.id)
        if bank:
            return
        original=(entry.source or {}).get('imported_values') or {'period':str(entry.period) if entry.period else None,
            'category':entry.category,'counterparty':entry.counterparty,'note':entry.note}
        from .cash_rules import operation_label
        changed=any(normalize(operation.get(key))!=normalize(original.get(key)) for key in ('period','counterparty','note'))
        if 'label' in (entry.source or {}):
            changed=changed or normalize(operation_label(operation))!=normalize(entry.source['label'])
        elif entry.kind=='unclassified':changed=changed or normalize(operation_label(operation))!=normalize(original.get('category'))
        if changed:issue(operation,'changed_source_metadata',entry.id)
        if entry.planned and not operation.get('planned'):
            # Passage of time is not evidence that a planned payment was made.
            issue(operation,'payment_confirmation_required',entry.id)
    for key,candidates in groups.items():
        for operation in candidates:
            entry=by_source.get(operation['source_key'])
            if entry is not None and entry.id not in used:pair(operation,entry)
        remaining=[operation for operation in candidates if not operation.get('existing_id')]
        available=[entry for entry in existing[key] if entry.id not in used]
        if bank:
            factual = [entry for entry in available if not entry.planned]
            for operation in list(remaining):
                number = operation['source']['bank_number']
                same_document = [entry for entry in factual if entry.source.get('bank_number') == number]
                peers = [item for item in remaining if item['source']['bank_number'] == number]
                if same_document and len(same_document) == len(peers):
                    for item, entry in zip(peers, same_document):
                        pair(item, entry)
                        remaining.remove(item)
                        factual.remove(entry)
                elif same_document:
                    issue(operation, 'ambiguous_statement_match')
                    remaining.remove(operation)
            # A different document number from a previous bank import is a
            # distinct payment. The owner workbook has no bank document number.
            available = [entry for entry in factual if not entry.source.get('bank_source_key')]
            if not available and any(entry.planned for entry in existing[key]):
                for operation in remaining:
                    issue(operation, 'payment_confirmation_required')
        for operation in list(remaining):
            strong=[entry for entry in available if signature({'counterparty':entry.counterparty,'note':entry.note})==signature(operation)]
            peers=[item for item in remaining if signature(item)==signature(operation)]
            if strong and len(strong)==len(peers):
                for item,entry in zip(peers,strong):pair(item,entry);remaining.remove(item);available.remove(entry)
        if len(remaining)==len(available)==1:
            pair(remaining[0],available[0])
        elif remaining and available:
            for operation in remaining:issue(operation,'ambiguous_statement_match')
    return matched


def save_preview(db, user, name, parsed):
    # A corrected cell at an already posted source coordinate is a conflict,
    # never a second payment. Preserve both sources for an explicit correction.
    def coordinate(source):
        return tuple(source.get(k) for k in ('document', 'sheet', 'line', 'account', 'column')) if source.get('document') else None
    posted = {}
    for model in (Entry, CashMonthlyPlan):
        for record in db.scalars(select(model).where(model.tenant_id == user['tenant_id'])):
            key = coordinate(record.source or {})
            if key: posted[key] = (record.source_key, record.id)
    matched = match_statement(db, user['tenant_id'], parsed['operations'])
    for operation in parsed['operations']:
        if operation.get('existing_id'): continue
        previous = posted.get(coordinate(operation['source']))
        # A coordinate now holding another row is a correction only when its
        # former payment is gone from the file; inserted rows shift lines.
        if previous and previous[0] != operation['source_key'] and previous[1] not in matched:
            problem = {'code': 'changed_source_row', 'existing_id': previous[1]}
            if problem not in operation.setdefault('issues', []): operation['issues'].append(problem)
            operation['review'] = True
            parsed['issues'].append({**operation['source'], 'account': operation.get('account', ''), 'problems': [problem]})
    fingerprint = digest(parsed)
    row = db.scalar(select(CashImport).where(CashImport.tenant_id == user['tenant_id'], CashImport.fingerprint == fingerprint))
    if row: return row
    row = CashImport(tenant_id=user['tenant_id'], name=name, fingerprint=fingerprint, snapshot=parsed, created_by=user['id'])
    db.add(row); db.flush()
    log(db, user, 'cash.import_preview', {'id': row.id, 'rows': len(parsed['operations']), 'issues': len(parsed['issues'])})
    return row


def preview_summary(db, user, row):
    data = row.snapshot
    return {'id': row.id, 'version': row.version, 'applied': row.applied, 'name': row.name,
            'operations': len(data['operations']), 'needs_classification': sum(o['kind'] == 'unclassified' for o in data['operations']),
            'actual_operations': sum(not o.get('planned', False) for o in data['operations']),
            'monthly_plans': sum(o.get('planned', False) and not o.get('paid_on') for o in data['operations']),
            'invalid_rows': len(data['issues']), 'balance_differences': len(data['balances']),
            'already_imported': sum(bool(o.get('existing_id')) for o in data['operations']),
            'undated': undated_summary(data['operations']),
            'accounts': [{**{k: a[k] for k in ('code', 'name')}, 'opening_verified': a.get('opening_verified', True)} for a in data['accounts']],
            'pending_accounts': data.get('pending_accounts', []),
            'reports': data.get('reports', []),
            'issues': [{k: i[k] for k in ('sheet', 'line', 'account', 'problems')} for i in data['issues']],
            'balances': data['balances'] if can_payroll(db, user) else [],
            'payroll_access': can_payroll(db, user)}


def undated_summary(operations):
    """Statement rows without a payment day are not posted; their months must still show the gap."""
    months = defaultdict(lambda: {'count': 0, 'amount': Decimal(0)})
    for o in operations:
        if o.get('paid_on') or o.get('existing_id') or (o.get('planned') and o.get('period')): continue
        item = months[o.get('period') or '']; item['count'] += 1; item['amount'] += Decimal(o['amount'])
    return [{'period': period or None, 'count': v['count'], 'amount': money(v['amount'])} for period, v in sorted(months.items())]


def apply_import(db, user, row, version):
    ledger_lock(db,user['tenant_id'])
    if row.snapshot.get('bank_statement'): raise HTTPException(404, 'Импорт не найден')
    if row.version != version: raise HTTPException(409, 'Предпросмотр изменился — обновите')
    if row.applied: return {'id': row.id, 'unchanged': True, 'created': 0}
    from .pnl_period_lock import assert_month_open
    known = set(db.scalars(select(Entry.source_key).where(Entry.tenant_id == user['tenant_id'], Entry.source_key.is_not(None))))
    operations=deepcopy(row.snapshot['operations'])
    for operation in operations:
        operation.pop('existing_id',None);operation.pop('settles_planned',None)
    match_statement(db,user['tenant_id'],operations)
    for operation in operations:
        if not operation.get('existing_id') and operation['source_key'] not in known:
            assert_month_open(db, user['tenant_id'], operation.get('period'), operation.get('paid_on'))
    claim(db, row, version)
    seed(db, user['tenant_id'])
    for a in row.snapshot['accounts']:
        existing = db.scalar(select(CashAccount).where(CashAccount.tenant_id == user['tenant_id'], CashAccount.code == a['code']))
        if existing is None:
            db.add(CashAccount(tenant_id=user['tenant_id'], code=a['code'], name=a['name'],
                              opening_on=date.fromisoformat(a['opening_on']), opening_balance=Decimal(a['opening_balance']),
                              opening_verified=a.get('opening_verified', True)))
    db.flush()
    created = skipped = 0
    imported = []
    replaced = replace_monthly_plans(db, user['tenant_id'], operations, allow_payroll=can_payroll(db,user))
    monthly_keys = set(db.scalars(select(CashMonthlyPlan.source_key).where(CashMonthlyPlan.tenant_id == user['tenant_id'])))
    settled = matched = 0
    for values in operations:
        if values.get('existing_id'):
            matched += 1
            continue
        if values['source_key'] in known: continue
        if any(issue.get('code') in {'changed_source_row','changed_source_metadata','ambiguous_statement_match','payment_confirmation_required'} for issue in values.get('issues', [])):
            skipped += 1; continue
        from .cash_rules import operation_label
        label=operation_label(values);scope=values['source'].get('linked_source_id')
        purpose='plan' if values.get('planned') and not values.get('paid_on') else 'actual'
        rule=resolve_rule(db,user['tenant_id'],label,values.get('direction','out'),scope,purpose,values.get('counterparty',''),values.get('note',''),values.get('account',''))
        if rule:
            from .cash_categories import spec, allows_direction
            category=spec(db,user['tenant_id'],rule.category_code)
            if category and category['active'] and category['kind']==rule.kind and allows_direction(category,values.get('direction','out')):
                values.update(kind=rule.kind,category_code=rule.category_code,category=category['name'])
                values['review']=bool(values.get('issues')) or not values.get('period')
                values['source']={**values['source'],'label':label,'classification_rule_id':rule.id,'classification_rule_version':rule.version}
        if (values['kind']=='salary' or values.get('category_code')=='salary') and not can_payroll(db,user):
            skipped+=1;continue
        if values.get('planned') and not values.get('paid_on') and values.get('period'):
            if values['source_key'] not in monthly_keys:
                db.add(CashMonthlyPlan(tenant_id=user['tenant_id'], period=date.fromisoformat(values['period']),
                    amount=Decimal(values['amount']), category_code=values.get('category_code', ''), category=values.get('category', ''),
                    kind=values.get('kind', 'unclassified'), source_key=values['source_key'], source=values['source'], issues=values.get('issues', []),source_id=scope))
                monthly_keys.add(values['source_key']); created += 1
            continue
        if not values.get('paid_on'):
            skipped += 1; continue
        fields={'paid_on','period','amount','account','direction','kind','category_code','category','counterparty','note','planned','review','source_key','source','vat','links'}
        v = {k: value for k, value in values.items() if k in fields}
        v['source']={**v['source'],'label':label,'imported_values':{key:values.get(key) for key in ('period','category','counterparty','note')}}
        v['day'] = date.fromisoformat(v.pop('paid_on')); v['period'] = date.fromisoformat(v['period']) if v.get('period') else None
        v['amount'] = Decimal(v['amount'])
        if values.get('issues') or not v['period']:
            v['review'] = True
            v['source'] = {**v['source'], 'issues': values.get('issues', [])}
        entry = Entry(tenant_id=user['tenant_id'], created_by=user['id'], **v)
        db.add(entry); imported.append(entry)
        known.add(v['source_key']); created += 1
    row.applied = True
    db.flush()
    from .cash_audit import save_revision
    for entry in imported: save_revision(db, user, entry)
    log(db, user, 'cash.import_applied', {'id': row.id, 'created': created, 'invalid': skipped, 'already_imported': matched,
                                          'settled_plans': settled, 'replaced_monthly_plans': replaced})
    return {'id': row.id, 'created': created, 'invalid': skipped, 'unchanged': False, 'already_imported': matched,
            'settled_plans': settled, 'replaced_monthly_plans': replaced}


def replace_monthly_plans(db, tenant, operations, *, allow_payroll=True):
    """A newer plan sheet replaces the older plan for the months it covers."""
    plans = [o for o in operations if o.get('planned') and not o.get('paid_on') and o.get('period')
             and not o['source'].get('linked_source_id') and (allow_payroll or o.get('kind') not in {'salary','unclassified'})
             and not any(issue.get('code') in {'changed_source_row','changed_source_metadata','ambiguous_statement_match'} for issue in o.get('issues',[]))]
    if not plans: return 0
    scopes = {(o['source'].get('document'),normalize(o['source'].get('sheet')),date.fromisoformat(o['period'])) for o in plans}
    periods = {period for _,_,period in scopes}
    keys = {o['source_key'] for o in plans}
    old = [p for p in db.scalars(select(CashMonthlyPlan).where(CashMonthlyPlan.tenant_id == tenant, CashMonthlyPlan.period.in_(periods)))
           if ((p.source or {}).get('document'),normalize((p.source or {}).get('sheet')),p.period) in scopes and p.source_key not in keys
           and not (p.source or {}).get('manual_override') and p.source_id is None and (allow_payroll or p.kind not in {'salary','unclassified'})]
    for plan in old: db.delete(plan)
    db.flush()
    return len(old)


def accrual_rows(db, tenant, since, until):
    """One accrual selection for totals, quality and the category read model."""
    query = select(Entry).where(Entry.tenant_id == tenant, Entry.deleted_at.is_(None), Entry.planned.is_(False), or_(
        Entry.source['split_key'].as_string().is_not(None), or_(
            and_(Entry.period.is_not(None), Entry.period >= since.replace(day=1), Entry.period <= until.replace(day=1)),
            and_(Entry.period.is_(None), Entry.day >= since, Entry.day <= until))))
    from .cash_splits import parts, accrual_parts
    result = []
    for row in db.scalars(query):
        if not parts(row): result.append(row); continue
        for part in accrual_parts(row):
            if since.replace(day=1) <= part.period <= until.replace(day=1): result.append(part)
    return result


_PENDING_CACHE = {}


def pending_import(db, tenant, since, until):
    """Outgoing statement rows of the accrual window that an applied import could not post.

    Rows without a payment day or with a conflicting correction wait in the import
    review. Until resolved they make the month incomplete instead of silently missing.
    Only the newest applied import of each source document is considered.
    """
    newest, rows_by_batch = {}, {}
    for batch in db.scalars(workbook_imports(tenant).where(CashImport.applied.is_(True)).order_by(CashImport.created_at)):
        cached = _PENDING_CACHE.get((batch.id, batch.version))
        if cached is None:
            operations = batch.snapshot.get('operations', [])
            cached = ({o['source'].get('document') for o in operations},
                      [(o['source'].get('document'), o['source_key'], o.get('period'), Decimal(o['amount'])) for o in operations
                       if o.get('direction') == 'out' and not o.get('existing_id') and not (o.get('planned') and not o.get('paid_on'))
                       and (not o.get('paid_on') or any(i.get('code') == 'changed_source_row' for i in o.get('issues', [])))])
            if len(_PENDING_CACHE) > 64: _PENDING_CACHE.clear()
            _PENDING_CACHE[(batch.id, batch.version)] = cached
        documents, rows_by_batch[batch.id] = cached
        for document in documents: newest[document] = batch.id
    first, last = since.replace(day=1), until.replace(day=1)
    candidates = [item for document, batch_id in newest.items() for item in rows_by_batch[batch_id]
                  if item[0] == document and item[2] and first <= date.fromisoformat(item[2]) <= last]
    if not candidates: return {'count': 0, 'amount': Decimal(0)}
    posted = set(db.scalars(select(Entry.source_key).where(Entry.tenant_id == tenant, Entry.source_key.in_([i[1] for i in candidates]))))
    open_rows = [i for i in candidates if i[1] not in posted]
    return {'count': len(open_rows), 'amount': sum((i[3] for i in open_rows), Decimal(0))}


def accrual_totals(db, tenant, since, until):
    """Legacy undated accruals retain their exact payment-day window."""
    rows = accrual_rows(db, tenant, since, until)
    totals = defaultdict(Decimal); count = 0; monthly_accruals = False; prorated = Decimal(0)
    policy = db.scalar(select(CashPolicy).where(CashPolicy.tenant_id == tenant))
    ads_source = policy.ads_source if policy else 'unresolved'
    for row in rows:
        if row.kind == 'unclassified': totals['unclassified_out'] += row.amount
        if row.review or row.kind == 'unclassified': continue
        if row.period is not None and row.kind in {'opex', 'salary', 'tax', 'financial_expense'}: monthly_accruals = True
        if row.category_code == 'ads':
            totals['bank_ads'] += row.amount
            if ads_source not in ('bank', 'both'): continue
        if row.kind in {'opex', 'salary', 'tax'}:
            totals['opex'] += row.amount; count += 1
            if row.period:
                last = row.period.replace(day=monthrange(row.period.year, row.period.month)[1])
                prorated += row.amount * Decimal((min(until, last)-max(since, row.period)).days+1) / Decimal(last.day)
            else: prorated += row.amount
        elif row.kind == 'financial_expense': totals['financial_expense'] += row.amount
    full_months = since.day == 1 and (until + timedelta(days=1)).day == 1
    unresolved = [r for r in rows if r.review or r.kind == 'unclassified']
    pending = pending_import(db, tenant, since, until)
    return {'count': count, 'ads_source': ads_source, 'compatible_window': not monthly_accruals or full_months,
            'opex_prorated': money(prorated) if count and monthly_accruals and not full_months else None,
            'unclassified_out': {'amount': money(totals['unclassified_out']), 'count': sum(r.kind == 'unclassified' for r in rows)},
            'review_count': sum(r.review for r in rows),
            'unresolved_out': {'amount': money(sum((r.amount for r in unresolved), pending['amount'])), 'count': len(unresolved)+pending['count']},
            'pending_import': {'amount': money(pending['amount']), 'count': pending['count']},
            'accrual_since': str(since.replace(day=1)), 'accrual_until': str(until.replace(day=1)),
            **{k: money(totals[k]) for k in ('opex', 'financial_expense', 'bank_ads')}}


def cashflow(db, user, since, until, *, forecast_on=None, payouts=()):
    return _cashflow(db, user, since, until, forecast_on=forecast_on, payouts=payouts)[0]


def marketplace_cashflow(db, user, since, until):
    from .platform_payouts import forecast_rows
    today, payouts = forecast_rows(db, user, until)
    return _cashflow(db, user, since, until, forecast_on=min(today, until), payouts=payouts)


def _cashflow(db, user, since, until, *, forecast_on=None, payouts=()):
    from .calculation_math import budget
    forecast_end = forecast_on or until
    horizon = forecast_end + timedelta(days=60)
    accounts = list(db.scalars(select(CashAccount).where(CashAccount.tenant_id == user['tenant_id'])))
    # Aggregates include private payments without disclosing their rows or names.
    rows = list(db.scalars(select(Entry).where(Entry.tenant_id == user['tenant_id'], Entry.deleted_at.is_(None))))
    incomplete = defaultdict(int)
    for batch in db.scalars(workbook_imports(user['tenant_id']).where(CashImport.applied.is_(True))):
        for issue in batch.snapshot.get('issues', []):
            if issue.get('account'): incomplete[issue['account']] += 1
        for mismatch in batch.snapshot.get('balances', []):
            if mismatch.get('account'): incomplete[mismatch['account']] += 1
    result = []
    forecast_movements = Decimal(0)
    for a in accounts:
        actual = [r for r in rows if r.account == a.code and not r.planned and a.opening_on <= r.day <= until]
        balance = a.opening_balance + sum((r.amount * (1 if r.direction == 'in' else -1) for r in actual if r.day < since), Decimal(0))
        opening = balance; monthly = defaultdict(lambda: {'income': Decimal(0), 'payments': Decimal(0), 'transfers': Decimal(0)})
        for r in actual:
            if r.day < since: continue
            bucket=monthly[str(r.day.replace(day=1))]
            if r.kind=='transfer':bucket['transfers']+=r.amount*(1 if r.direction=='in' else -1)
            else:bucket['income' if r.direction=='in' else 'payments']+=r.amount
        items = []
        for period, values in sorted(monthly.items()):
            before = balance; balance += values['income'] - values['payments'] + values['transfers']
            items.append({'period': period, 'opening': money(before), **{k: money(v) for k, v in values.items()}, 'closing': money(balance)})
        planned = [r for r in rows if r.account == a.code and r.planned and not r.review
                   and forecast_end < r.day <= horizon and not r.links.get('settled_by')]
        if a.code == 'manual' and not a.opening_verified and not actual and not planned: continue
        forecast_balance = a.opening_balance + sum(
            (r.amount * (1 if r.direction == 'in' else -1) for r in actual if r.day <= forecast_end), Decimal(0))
        lines = [SimpleNamespace(day=r.day, direction=r.direction,
            category='opex', amount=r.amount, source_ref='Плановый платёж', external_ref=r.id) for r in planned]
        assigned = [p for p in payouts if p['account'] == a.code]
        lines.extend(SimpleNamespace(day=date.fromisoformat(p['day']), direction='in', category='marketplace_payout',
            amount=Decimal(p['amount']), source_ref=p['channel'], external_ref=p['id']) for p in assigned)
        scenario = SimpleNamespace(opening_cash=forecast_balance, lines=lines)
        forecast = budget(scenario)
        forecast_movements += Decimal(forecast['inflow']) - Decimal(forecast['outflow'])
        opening_known=a.opening_verified and a.opening_on<=since
        complete = opening_known and not incomplete[a.code]
        result.append({'code': a.code, 'name': a.name, 'opening_on':str(a.opening_on),'opening': money(opening) if opening_known else None,
                       'closing': money(balance) if complete else None, 'calculated_closing': money(balance) if opening_known else None,
                       'opening_verified': a.opening_verified, 'movement_coverage_complete': complete, 'unresolved_rows': incomplete[a.code],
                       'months': items if opening_known else [{**item, 'opening': None, 'closing': None} for item in items],
                       'planned_30': money(sum((r.amount for r in planned if r.day <= forecast_end+timedelta(days=30) and r.direction == 'out'), Decimal(0))),
                       'planned_60': money(sum((r.amount for r in planned if r.direction == 'out'), Decimal(0))),
                       'forecast': forecast if complete and a.opening_on <= forecast_end else None})
    unassigned = sum(Decimal(p['amount']) for p in payouts if not p['account'])
    return result, {'as_of': str(forecast_end), 'until': str(horizon), 'payouts': list(payouts),
        'marketplace_total': money(sum(Decimal(p['amount']) for p in payouts)),
        'net': money(forecast_movements + unassigned) if result or payouts else None}
