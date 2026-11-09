"""Tenant cash ledger with accrual totals and a separate payroll boundary."""
from collections import defaultdict
from datetime import date, timedelta
from calendar import monthrange
from decimal import Decimal
from hashlib import sha256
from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from ..models import now
from ..opex_models import OpexEntry as Entry, CashAccount, CashCategory, CashImport, CashPayrollGrant, CashPolicy, CashRule, CashMonthlyPlan
from .cash_import import CATEGORIES, KINDS, digest, normalize
from .opex import money
from .operations import claim
from .audit import log


def can_payroll(db, user):
    # Demo roles are public identities. A grant can only name a real login.
    return not user.get('demo', False) and not user['id'].startswith('demo:') and bool(db.scalar(
        select(CashPayrollGrant.id).where(CashPayrollGrant.tenant_id == user['tenant_id'],
        CashPayrollGrant.subject_hash == sha256(user['id'].encode()).hexdigest())))


def payroll_required(db, user):
    if not can_payroll(db, user): raise HTTPException(403, 'Нужно личное право finance.payroll')


def seed(db, tenant):
    existing = set(db.scalars(select(CashCategory.code).where(CashCategory.tenant_id == tenant)))
    for code, (name, kind, _) in CATEGORIES.items():
        if code not in existing: db.add(CashCategory(tenant_id=tenant, code=code, name=name, kind=kind))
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
    from zoneinfo import ZoneInfo
    if values.get('day') and values['day'] > now().astimezone(ZoneInfo('Europe/Moscow')).date() and not values.get('planned'):
        raise HTTPException(422, 'Будущая дата платежа требует плановой операции')
    if values['kind'] == 'salary' or values.get('category_code') == 'salary': payroll_required(db, user)
    if values['kind'] == 'salary' and values.get('category_code') != 'salary':
        raise HTTPException(422, 'Для зарплаты выберите статью Зарплата')
    if values.get('category_code') == 'salary': values['kind'] = 'salary'
    account = db.scalar(select(CashAccount).where(CashAccount.tenant_id == user['tenant_id'], CashAccount.code == values['account']))
    if not account: raise HTTPException(422, 'Выберите существующий счёт')
    category = db.scalar(select(CashCategory).where(CashCategory.tenant_id == user['tenant_id'], CashCategory.code == values.get('category_code', '')))
    if category:
        if values['kind'] != category.kind: raise HTTPException(422, 'Статья не соответствует назначению операции')
        values['category'] = category.name
    elif values['kind'] != 'unclassified': raise HTTPException(422, 'Выберите статью из справочника')
    else: values['category'] = 'Без статьи'
    values['review'] = values['kind'] == 'unclassified'
    values['period'] = values['period'].replace(day=1)
    if values['direction'] == 'in' and values['kind'] in {'opex', 'salary', 'tax', 'financial_expense', 'cogs_payment'}:
        raise HTTPException(422, 'Для этого назначения нужен расход')
    for key, identity in values.get('links', {}).items():
        from ..workspace_models import PurchaseOrder, Receipt
        models = {'purchase_order_id': PurchaseOrder, 'lot_id': Receipt, 'planned_entry_id': Entry}
        model = models.get(key)
        if model is None or not db.scalar(select(model.id).where(model.tenant_id == user['tenant_id'], model.id == identity)):
            raise HTTPException(422, 'Связанный объект не найден в организации')
    return values


def write(db, user, body, identity=None, source_entry=None):
    seed(db, user['tenant_id'])
    values = body.model_dump(exclude={'id', 'version', 'create_rule'}, exclude_unset=False)
    values['day'] = values.pop('paid_on')
    values = validate(db, user, values)
    if source_entry:
        values.update(source_key=source_entry['source_key'], source={**source_entry['source'], 'resolved_import_issue': True})
    if identity:
        row = owned(db, user, identity)
        if (row.source or {}).get('split_key'): raise HTTPException(409, 'Для разделённого платежа используйте «Изменить разделение»')
        from .expense_requests import assert_cash_editable
        assert_cash_editable(db,user['tenant_id'],identity)
        from .cash_audit import save_revision
        save_revision(db, user, row)
        claim(db, row, body.version)
        for key, value in values.items(): setattr(row, key, value)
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


def label_rule_key(label, direction):
    """Rules keyed by the article name written in the owner's workbook, per direction."""
    label = normalize(label)
    return f'{LABEL_RULE}{direction}:{label}' if label else None


def save_label_rule(db, user, label, direction, category_code, kind):
    """Classify every unresolved operation with this workbook article, now and on later imports."""
    key = label_rule_key(label, direction)
    if not key or kind == 'unclassified': raise HTTPException(422, 'Укажите статью из файла и статью системы')
    if category_code not in CATEGORIES or kind not in KINDS: raise HTTPException(422, 'Статья не найдена в справочнике')
    if kind == 'salary' or category_code == 'salary': payroll_required(db, user)
    rule = db.scalar(select(CashRule).where(CashRule.tenant_id == user['tenant_id'], CashRule.match_text == key).with_for_update())
    before = (rule.category_code, rule.kind) if rule else None
    if rule:
        claim(db, rule, rule.version); rule.category_code, rule.kind = category_code, kind
    else:
        rule = CashRule(tenant_id=user['tenant_id'], match_text=key, category_code=category_code, kind=kind); db.add(rule)
    db.flush()
    from .cash_audit import save_revision
    changed = 0
    for entry in db.scalars(select(Entry).where(Entry.tenant_id == user['tenant_id'], Entry.deleted_at.is_(None),
                                                 Entry.kind == 'unclassified', Entry.direction == direction)):
        if normalize(entry.category) != normalize(label): continue
        issues = (entry.source or {}).get('issues', [])
        save_revision(db, user, entry); claim(db, entry, entry.version)
        entry.kind, entry.category_code = kind, category_code
        # Other problems (date, amount, balance) keep the operation in review.
        entry.review = bool(issues) or entry.period is None
        save_revision(db, user, entry); changed += 1
    log(db, user, 'cash.label_rule_saved', {'rule_id': rule.id, 'before': before, 'after': (category_code, kind), 'reclassified': changed})
    return {'id': rule.id, 'version': rule.version, 'match_text': key, 'category_code': category_code, 'kind': kind, 'reclassified': changed}


def unknown_labels(db, user):
    """Workbook articles of outgoing operations that no rule classifies yet."""
    groups = {}
    for entry in db.scalars(select(Entry).where(Entry.tenant_id == user['tenant_id'], Entry.deleted_at.is_(None),
                                                 Entry.kind == 'unclassified', Entry.direction == 'out')):
        label = normalize(entry.category)
        if not label: continue
        item = groups.setdefault(label, {'label': label, 'direction': 'out', 'count': 0, 'amount': Decimal(0)})
        item['count'] += 1; item['amount'] += entry.amount
    return [{**item, 'amount': money(item['amount'])} for item in sorted(groups.values(), key=lambda i: -i['amount'])]


def statement_key(account, day, direction, amount):
    return (account, str(day), direction, format(Decimal(amount).quantize(Decimal('.01')), 'f'))


def match_statement(db, tenant, operations):
    """Recognize already imported bank payments independently of file, sheet and line.

    The owner re-uploads an updated workbook: rows get inserted, the file gets a new
    identity. A payment is the same when account, payment day, direction and amount
    match; equal payments on one day are paired in file order. Deleted imports stay
    matched so a removed payment is never resurrected. Manual entries are not matched.
    """
    existing = defaultdict(list)
    for entry in db.scalars(select(Entry).where(Entry.tenant_id == tenant, Entry.source_key.is_not(None)).order_by(Entry.day, Entry.created_at, Entry.id)):
        if not (entry.source or {}).get('document'): continue
        existing[statement_key(entry.account, entry.day, entry.direction, entry.amount)].append(entry)
    seen, matched = defaultdict(int), {}
    for operation in operations:
        if not operation.get('paid_on'): continue
        key = statement_key(operation['account'], operation['paid_on'], operation['direction'], operation['amount'])
        index = seen[key]; seen[key] += 1
        if index < len(existing[key]):
            entry = existing[key][index]
            operation['existing_id'] = entry.id
            if entry.planned and not operation.get('planned'): operation['settles_planned'] = True
            matched[entry.id] = operation['source_key']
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
    if row.version != version: raise HTTPException(409, 'Предпросмотр изменился — обновите')
    if row.applied: return {'id': row.id, 'unchanged': True, 'created': 0}
    claim(db, row, version)
    seed(db, user['tenant_id'])
    for a in row.snapshot['accounts']:
        existing = db.scalar(select(CashAccount).where(CashAccount.tenant_id == user['tenant_id'], CashAccount.code == a['code']))
        if existing is None:
            db.add(CashAccount(tenant_id=user['tenant_id'], code=a['code'], name=a['name'],
                              opening_on=date.fromisoformat(a['opening_on']), opening_balance=Decimal(a['opening_balance']),
                              opening_verified=a.get('opening_verified', True)))
    db.flush()
    known = set(db.scalars(select(Entry.source_key).where(Entry.tenant_id == user['tenant_id'], Entry.source_key.is_not(None))))
    rules = {r.match_text: r for r in db.scalars(select(CashRule).where(CashRule.tenant_id == user['tenant_id']))}
    created = skipped = 0
    imported = []
    replaced = replace_monthly_plans(db, user['tenant_id'], row.snapshot['operations'])
    monthly_keys = set(db.scalars(select(CashMonthlyPlan.source_key).where(CashMonthlyPlan.tenant_id == user['tenant_id'])))
    settled = matched = 0
    for values in row.snapshot['operations']:
        if values.get('existing_id'):
            matched += 1
            entry = db.get(Entry, values['existing_id'])
            if values.get('settles_planned') and entry is not None and entry.tenant_id == user['tenant_id'] and entry.planned and entry.deleted_at is None:
                from .cash_audit import save_revision
                save_revision(db, user, entry); claim(db, entry, entry.version)
                entry.planned = False
                entry.source = {k: v for k, v in (entry.source or {}).items() if k != 'future_payment_needs_confirmation'}
                save_revision(db, user, entry); settled += 1
            continue
        if values['source_key'] in known: continue
        if any(issue.get('code') == 'changed_source_row' for issue in values.get('issues', [])):
            skipped += 1; continue
        if values.get('planned') and not values.get('paid_on') and values.get('period'):
            if values['source_key'] not in monthly_keys:
                db.add(CashMonthlyPlan(tenant_id=user['tenant_id'], period=date.fromisoformat(values['period']),
                    amount=Decimal(values['amount']), category_code=values.get('category_code', ''), category=values.get('category', ''),
                    kind=values.get('kind', 'unclassified'), source_key=values['source_key'], source=values['source'], issues=values.get('issues', [])))
                monthly_keys.add(values['source_key']); created += 1
            continue
        if not values.get('paid_on'):
            skipped += 1; continue
        v = {k: value for k, value in values.items() if k != 'issues'}
        v['day'] = date.fromisoformat(v.pop('paid_on')); v['period'] = date.fromisoformat(v['period']) if v.get('period') else None
        v['amount'] = Decimal(v['amount'])
        if values.get('issues') or not v['period']:
            v['review'] = True
            v['source'] = {**v['source'], 'issues': values.get('issues', [])}
        rule = rules.get(label_rule_key(v['category'], v['direction'])) or rules.get(normalize(v['counterparty']))
        if rule and v['kind'] == 'unclassified' and not values.get('issues') and v['period']:
            v.update(kind=rule.kind, category_code=rule.category_code, review=False)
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


def replace_monthly_plans(db, tenant, operations):
    """A newer plan sheet replaces the older plan for the months it covers."""
    plans = [o for o in operations if o.get('planned') and not o.get('paid_on') and o.get('period')]
    if not plans: return 0
    periods = {date.fromisoformat(o['period']) for o in plans}
    sheets = {normalize(o['source'].get('sheet')) for o in plans}
    keys = {o['source_key'] for o in plans}
    old = [p for p in db.scalars(select(CashMonthlyPlan).where(CashMonthlyPlan.tenant_id == tenant, CashMonthlyPlan.period.in_(periods)))
           if normalize((p.source or {}).get('sheet')) in sheets and p.source_key not in keys]
    for plan in old: db.delete(plan)
    db.flush()
    return len(old)


def accrual_rows(db, tenant, since, until):
    """One accrual selection for totals, quality and the category read model."""
    query = select(Entry).where(Entry.tenant_id == tenant, Entry.deleted_at.is_(None), Entry.planned.is_(False), or_(
        Entry.source['split_key'].as_string().is_not(None), and_(Entry.direction == 'out', or_(
            and_(Entry.period.is_not(None), Entry.period >= since.replace(day=1), Entry.period <= until.replace(day=1)),
            and_(Entry.period.is_(None), Entry.day >= since, Entry.day <= until)))))
    from .cash_splits import parts, accrual_parts
    result = []
    for row in db.scalars(query):
        if not parts(row): result.append(row); continue
        for part in accrual_parts(row):
            if part.direction == 'out' and since.replace(day=1) <= part.period <= until.replace(day=1): result.append(part)
    return result


_PENDING_CACHE = {}


def pending_import(db, tenant, since, until):
    """Outgoing statement rows of the accrual window that an applied import could not post.

    Rows without a payment day or with a conflicting correction wait in the import
    review. Until resolved they make the month incomplete instead of silently missing.
    Only the newest applied import of each source document is considered.
    """
    newest, rows_by_batch = {}, {}
    for batch in db.scalars(select(CashImport).where(CashImport.tenant_id == tenant, CashImport.applied.is_(True)).order_by(CashImport.created_at)):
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
            if ads_source != 'bank': continue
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


def accrual_by_category(db, tenant, since, until, *, hide_payroll=False):
    """Aggregates only; payroll row identities and payment text never leave here."""
    categories = defaultdict(Decimal)
    private_history = set()
    if hide_payroll:
        from ..cash_audit_models import CashEntryRevision as Revision
        private_history = set(db.scalars(select(Revision.entry_id).where(Revision.tenant_id == tenant,
            or_(Revision.snapshot['kind'].as_string() == 'salary', Revision.snapshot['category_code'].as_string() == 'salary'))))
    for row in accrual_rows(db, tenant, since, until):
        if not row.review and row.kind in {'opex', 'salary', 'tax', 'financial_expense'}:
            key = '_private' if hide_payroll and (row.id in private_history or row.kind == 'salary' or row.category_code == 'salary' or row.source.get('split_payroll')) else row.category_code or row.kind
            if key == '_private' and row.category_code == 'ads': key = '_private_ads'
            categories[key] += row.amount
    return {key: money(value) for key, value in categories.items()}


def cashflow(db, user, since, until):
    accounts = list(db.scalars(select(CashAccount).where(CashAccount.tenant_id == user['tenant_id'])))
    # Aggregates include private payments without disclosing their rows or names.
    rows = list(db.scalars(select(Entry).where(Entry.tenant_id == user['tenant_id'], Entry.deleted_at.is_(None))))
    incomplete = defaultdict(int)
    for batch in db.scalars(select(CashImport).where(CashImport.tenant_id == user['tenant_id'], CashImport.applied.is_(True))):
        for issue in batch.snapshot.get('issues', []):
            if issue.get('account'): incomplete[issue['account']] += 1
        for mismatch in batch.snapshot.get('balances', []):
            if mismatch.get('account'): incomplete[mismatch['account']] += 1
    result = []
    for a in accounts:
        actual = [r for r in rows if r.account == a.code and not r.planned and a.opening_on <= r.day <= until]
        balance = a.opening_balance + sum((r.amount * (1 if r.direction == 'in' else -1) for r in actual if r.day < since), Decimal(0))
        opening = balance; monthly = defaultdict(lambda: {'income': Decimal(0), 'payments': Decimal(0)})
        for r in actual:
            if r.day < since: continue
            monthly[str(r.day.replace(day=1))]['income' if r.direction == 'in' else 'payments'] += r.amount
        items = []
        for period, values in sorted(monthly.items()):
            before = balance; balance += values['income'] - values['payments']
            items.append({'period': period, 'opening': money(before), **{k: money(v) for k, v in values.items()}, 'closing': money(balance)})
        planned = [r for r in rows if r.account == a.code and r.planned and not r.review and until < r.day <= until + timedelta(days=60) and not r.links.get('settled_by')]
        if a.code == 'manual' and not a.opening_verified and not actual and not planned: continue
        from types import SimpleNamespace
        from .calculation_math import budget
        scenario = SimpleNamespace(opening_cash=balance, lines=[SimpleNamespace(day=r.day, direction=r.direction,
            category='opex', amount=r.amount, source_ref='Плановый платёж', external_ref=r.id) for r in planned])
        forecast = budget(scenario)
        complete = a.opening_verified and not incomplete[a.code]
        result.append({'code': a.code, 'name': a.name, 'opening': money(opening) if a.opening_verified else None,
                       'closing': money(balance) if complete else None, 'calculated_closing': money(balance) if a.opening_verified else None,
                       'opening_verified': a.opening_verified, 'movement_coverage_complete': complete, 'unresolved_rows': incomplete[a.code],
                       'months': items if a.opening_verified else [{**item, 'opening': None, 'closing': None} for item in items],
                       'planned_30': money(sum((r.amount for r in planned if r.day <= until+timedelta(days=30) and r.direction == 'out'), Decimal(0))),
                       'planned_60': money(sum((r.amount for r in planned if r.direction == 'out'), Decimal(0))), 'forecast': forecast if complete else None})
    return result
