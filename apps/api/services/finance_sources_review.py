"""Conservative source/portal comparison and explicit optimistic applications."""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
import json
from uuid import UUID, NAMESPACE_URL, uuid5
from fastapi import HTTPException
from sqlalchemy import select
from ..finance_source_models import FinancialSourceItem as Item, FinancialSourceApplication as Application
from ..opex_models import OpexEntry, CashMonthlyPlan, CashAccount
from ..pnl_models import PnlMonth
from ..calculation_models import CalculationImport, CalculationSourceRow
from . import cash_ledger as cash
from .cash_import import digest, normalize
from .cash_rules import operation_label
from .finance_sources_download import google_document, SourceDownloadError
from .operations import claim
from .audit import log
from . import calc_settings

FIELDS = ('paid_on', 'period', 'amount', 'account', 'direction', 'kind', 'category_code', 'counterparty', 'note', 'planned')


def canonical(value):
    return json.loads(json.dumps(value, default=str, ensure_ascii=False))


def financial(operation):
    value = {key: operation.get(key) for key in FIELDS}
    value['amount'] = format(Decimal(operation['amount']).quantize(Decimal('.01')), 'f')
    value['period'] = str(operation['period'])[:7]+'-01' if operation.get('period') else None
    value['planned'] = bool(plan_row('operation', operation))
    return canonical(value)


def existing_operation(entry):
    return financial({'paid_on': str(entry.day), 'period': str(entry.period) if entry.period else None,
        'amount': str(entry.amount), 'account': entry.account, 'direction': entry.direction, 'kind': entry.kind,
        'category_code': entry.category_code, 'counterparty': entry.counterparty, 'note': entry.note, 'planned': entry.planned})


def existing_plan(plan):
    return financial({'period': str(plan.period), 'amount': str(plan.amount), 'account': '', 'direction': 'out',
        'kind': plan.kind, 'category_code': plan.category_code, 'counterparty': '', 'note': '', 'planned': True})


def operation_key(operation):
    return (operation.get('account'), operation.get('paid_on'), operation.get('direction'),
        format(Decimal(operation['amount']).quantize(Decimal('.01')), 'f'), normalize(operation.get('counterparty')))


def plan_row(target_type, operation):
    return target_type == 'plan' or operation.get('planned', False) or operation.get('purpose') == 'plan'


def unchanged_missing_plans(selected, original, current):
    def plans(rows):
        return {row['id']: row for row in rows if row['id'] in selected and row['reason'] == 'missing_from_source'
                and row['can_apply'] and plan_row(row['target_type'], row['after'])}
    before = plans(original)
    return bool(selected) and set(before) == selected and before == plans(current)


def source_documents(db, source):
    documents = {source.id}
    if source.configuration.get('legacy_import_id'): documents.add(source.configuration['legacy_import_id'])
    for batch in db.scalars(select(CalculationImport).where(CalculationImport.tenant_id == source.tenant_id)):
        try: document, _ = google_document(batch.source_ref)
        except SourceDownloadError: continue
        if document == source.document_id: documents.add(batch.id)
    return documents


def resolve_category(db, source, operation, applies_to):
    result = canonical(operation)
    result['source'] = {**result.get('source', {}), 'linked_source_id': source.id,
        'article_label': operation_label(result)}
    label = result['source']['article_label']
    rule = cash.resolve_rule(db, source.tenant_id, label, result.get('direction', 'out'), source_id=source.id,
        applies_to=applies_to, counterparty=result.get('counterparty', ''), description=result.get('note', ''), account=result.get('account', ''))
    if rule:
        result.update(category_code=rule.category_code, kind=rule.kind)
        result['source'].update(rule_id=rule.id, rule_version=rule.version)
    from .cash_categories import spec
    category = spec(db, source.tenant_id, result.get('category_code', '')) if result.get('category_code') else None
    if not category or not category['active']:
        return result, 'unknown_category'
    from .cash_categories import allows_direction
    if category['kind'] != result.get('kind') or not allows_direction(category,result.get('direction','out')):
        return result, 'category_direction_conflict'
    result['category'] = category['name']
    return result, None


def content_hash(parsed):
    # Coordinates, formatting, export ZIP timestamps and captured_at never define
    # a financial event. Duplicates remain a multiset, not a deduplicating set.
    rows = []
    for operation in parsed.get('operations', []):
        row = financial(operation)
        row['article'] = normalize(operation_label(operation))
        row['sheet'] = operation.get('source', {}).get('sheet')
        row['issues'] = sorted(issue.get('code', '') for issue in operation.get('issues', []))
        rows.append(row)
    return digest({'reader': parsed.get('profile_metadata', {}).get('reader_version', 'linked-finance-v1'),
        'rows': sorted(rows, key=lambda row: json.dumps(row, sort_keys=True)),
        'semantic_errors': sorted((item.get('sheet'), item.get('code')) for item in parsed.get('semantic_errors', []))})


def build_preview(db, source, parsed):
    accounts = set(db.scalars(select(CashAccount.code).where(CashAccount.tenant_id == source.tenant_id)))
    documents = source_documents(db, source)
    entries = list(db.scalars(select(OpexEntry).where(OpexEntry.tenant_id == source.tenant_id).order_by(OpexEntry.created_at, OpexEntry.id)))
    plans = list(db.scalars(select(CashMonthlyPlan).where(CashMonthlyPlan.tenant_id == source.tenant_id)))
    bindings = {item.identity_key: item for item in db.scalars(select(Item).where(Item.tenant_id == source.tenant_id, Item.source_id == source.id))}
    by_operation = {entry.id: entry for entry in entries}
    by_plan = {plan.id: plan for plan in plans}
    own_entries = [entry for entry in entries if (entry.source or {}).get('document') in documents or (entry.source or {}).get('linked_source_id') == source.id]
    own_plans = [plan for plan in plans if (plan.source or {}).get('document') in documents or getattr(plan, 'source_id', None) == source.id]
    legacy_labels = {(row.import_id, row.sheet, row.source_line): row.payload.get('raw', {}).get(row.payload.get('source_columns', {}).get('article', 'A'))
        for row in db.scalars(select(CalculationSourceRow).where(CalculationSourceRow.tenant_id == source.tenant_id, CalculationSourceRow.import_id.in_(documents), CalculationSourceRow.sheet == 'план затрат'))}
    def plan_label(plan):
        ref = plan.source or {}
        return ref.get('label') or ref.get('article_label') or legacy_labels.get((ref.get('document'), ref.get('sheet'), ref.get('line'))) or plan.category
    balance_coordinates = {(item.get('account'),item.get('sheet'),item.get('line')) for item in parsed.get('balances', [])}

    matching = defaultdict(list)
    bank_movements = defaultdict(list)
    for entry in own_entries:
        matching[(entry.planned, operation_key(existing_operation(entry)))].append(entry)
    for entry in entries:
        if (entry.source or {}).get('bank_source_key') and not entry.planned:
            bank_movements[cash.statement_key(entry.account, entry.day, entry.direction, entry.amount)].append(entry)
    months = list(db.scalars(select(PnlMonth).where(PnlMonth.tenant_id == source.tenant_id).with_for_update()))
    closed = {str(month.month)[:7] for month in months if month.status=='closed'}
    from .expense_requests import allocated_payment_amounts
    allocated = allocated_payment_amounts(db,source.tenant_id,[entry.id for entry in entries])
    prepared = []
    from .expense_source_review import corrected_operations
    for raw in corrected_operations(source, parsed.get('operations', [])):
        operation = canonical(raw)
        operation['planned'] = bool(plan_row('operation', operation))
        if operation.get('planned') and not operation.get('paid_on') and operation.get('period'):
            prepared.append(('plan', operation)); continue
        original_account = operation.get('account', '')
        operation['account'] = source.configuration.get('account_mapping', {}).get(original_account, original_account)
        operation['source'] = {**operation.get('source', {}), 'original_account': original_account}
        prepared.append(('operation', operation))
    # Monthly figures without exact payment dates use source-scoped article/month
    # groups. Inserting a row cannot turn an old plan into a new payment.
    groups = {}
    actual = []
    for target_type, operation in prepared:
        if target_type == 'operation': actual.append(operation); continue
        key = (operation['source'].get('sheet'), operation['period'], normalize(operation_label(operation)))
        if key not in groups:
            groups[key] = {**operation, 'amount': '0.00', 'source': {**operation['source'], 'lines': []}}
        groups[key]['amount'] = str(Decimal(groups[key]['amount']) + Decimal(operation['amount']))
        groups[key]['source']['lines'].append(operation['source'].get('line'))
        groups[key].setdefault('issues', []).extend(operation.get('issues', []))
    all_keys = Counter((plan_row('operation', operation), operation_key(operation))
                       for operation in actual if operation.get('amount') is not None)
    seen = Counter(); used_targets = set(); rows = []; factual_dates = []
    for target_type, raw in [('operation', operation) for operation in actual] + [('plan', operation) for operation in groups.values()]:
        operation, category_issue = resolve_category(db, source, raw, 'actual' if target_type == 'operation' else 'plan')
        if target_type == 'plan':
            operation.update(account='', direction='out', counterparty='', note='', planned=True, paid_on=None)
            basis = [operation['source'].get('sheet'), operation.get('period'), normalize(operation['source']['article_label'])]
            identity = digest({'source': source.id, 'type': 'plan', 'group': basis})
        else:
            base_key = operation_key(operation)
            occurrence = seen[base_key]; seen[base_key] += 1
            uid = operation.get('source', {}).get('operation_id') or operation.get('source', {}).get('uid')
            identity = digest({'source': source.id, 'type': 'operation', 'uid': str(uid)}) if uid else digest({'source': source.id, 'type': 'operation', 'key': base_key, 'occurrence': occurrence})
            identity = operation.get('source', {}).get('review_identity') or identity
        value = financial(operation)
        binding = bindings.get(identity)
        target = (by_operation if target_type == 'operation' else by_plan).get(binding.target_id) if binding else None
        ambiguous = False
        initial_review_pending = bool(binding and not binding.target_id and binding.source_ref.get('pending_initial_review'))
        if not binding or initial_review_pending:
            if target_type == 'operation':
                same_kind_key = (plan_row(target_type, operation), operation_key(operation))
                candidates = [entry for entry in matching.get(same_kind_key, []) if entry.id not in used_targets]
                target = candidates[0] if candidates else None
                if target is None:
                    # A changed cell at a legacy coordinate is reviewable only
                    # when its former payment is absent elsewhere in the file.
                    candidates = [entry for entry in own_entries if entry.id not in used_targets and
                        (entry.source or {}).get('sheet') == operation['source'].get('sheet') and
                        (entry.source or {}).get('line') == operation['source'].get('line') and
                        entry.account == operation['account'] and entry.planned == same_kind_key[0]
                        and not all_keys.get((entry.planned, operation_key(existing_operation(entry))))]
                    if len(candidates) == 1: target = candidates[0]
                    elif candidates: ambiguous = True
                if target is None and not ambiguous:
                    bank_key = cash.statement_key(operation['account'], operation['paid_on'], operation['direction'], operation['amount'])
                    statement = [entry for entry in bank_movements[bank_key] if entry.id not in used_targets] if not same_kind_key[0] else []
                    if len(statement) == 1 and not statement[0].deleted_at:
                        target = statement[0]
                    elif statement:
                        ambiguous = True
                if target is None and not ambiguous:
                    manual = [entry for entry in entries if entry.id not in used_targets
                              and (entry.planned, operation_key(existing_operation(entry))) == same_kind_key]
                    if len(manual) == 1: target = manual[0]; ambiguous = True
                    elif manual: ambiguous = True
                if all_keys[same_kind_key] > 1 and target is None: ambiguous = True
            else:
                candidates = [plan for plan in own_plans if plan.id not in used_targets and str(plan.period) == value['period'] and
                    normalize((plan.source or {}).get('sheet')) == normalize(operation['source'].get('sheet')) and
                    normalize(plan_label(plan)) == normalize(operation['source']['article_label'])]
                if len(candidates) == 1: target = candidates[0]
                elif candidates: ambiguous = True
                else:
                    # Missing legacy labels must not turn an old monthly plan
                    # into a second forecast. Bridge a unique equivalent figure;
                    # any unresolved same-period/category pool remains review.
                    pool = [plan for plan in own_plans if plan.id not in used_targets and str(plan.period) == value['period'] and
                        normalize((plan.source or {}).get('sheet')) == normalize(operation['source'].get('sheet')) and
                        (plan.category_code == value['category_code'] or not plan.category_code)]
                    equal = [plan for plan in pool if Decimal(plan.amount) == Decimal(value['amount'])]
                    if len(equal) == 1: target = equal[0]
                    elif pool: ambiguous = True
        before = existing_operation(target) if target is not None and target_type == 'operation' else existing_plan(target) if target is not None else None
        issues = canonical(operation.get('issues', []))
        action, reason, can_apply = 'new', None, True
        if target is not None: used_targets.add(target.id)
        if initial_review_pending and target is None:
            action, reason = 'new', 'initial_review_required'
        elif binding and (target is None or binding.removed or getattr(target, 'deleted_at', None)):
            action, reason, can_apply = 'conflict', 'portal_removed', False
        elif ambiguous:
            action, reason, can_apply = 'conflict', 'ambiguous_identity', False
        elif target_type == 'operation' and target is not None and (target.source or {}).get('bank_source_key'):
            if not binding or value == binding.last_source:
                action = 'unchanged'
            else:
                action, reason, can_apply = 'conflict', 'manual_changed', False
        elif before is not None:
            if before == value:
                action = 'unchanged'
            elif binding and (target.version != binding.target_version or before != binding.last_source or (target.source or {}).get('manual_override')):
                action, reason = 'conflict', 'manual_changed'
            else:
                action, reason = 'changed', 'source_changed'
        invalid_codes = {'invalid_date', 'invalid_period', 'invalid_money', 'negative_movement', 'multiple_movements'}
        if category_issue:
            action, reason, can_apply = 'invalid', category_issue, False
        elif target_type == 'operation' and operation.get('account') not in accounts:
            action, reason, can_apply = 'invalid', 'unknown_account', False
        elif not operation.get('period') or target_type == 'operation' and not operation.get('paid_on') or not Decimal('0') < Decimal(operation['amount']) <= Decimal('9999999999999999.99'):
            action, reason, can_apply = 'invalid', 'invalid_data', False
        elif any(issue.get('code') in invalid_codes for issue in issues):
            action, reason, can_apply = 'invalid', 'source_issues', False
        elif action != 'unchanged' and any(str(period)[:7] in closed for period in (value.get('period'), before.get('period') if before else None) if period):
            action, reason, can_apply = 'conflict', 'closed_month', False
        if target_type=='operation' and target is not None and action!='unchanged':
            if allocated.get(target.id): action,reason,can_apply='conflict','expense_payment_linked',False
            elif target.vat is not None and Decimal(value['amount'])<target.vat:
                action,reason,can_apply='invalid','vat_exceeds_source_amount',False
        balance_at_row = (operation['source'].get('original_account',operation.get('account')),operation['source'].get('sheet'),operation['source'].get('line')) in balance_coordinates
        if balance_at_row: issues.append({'code':'balance_difference'})
        if target_type == 'operation' and action != 'invalid' and not operation.get('planned') and not issues and operation.get('paid_on'):
            factual_dates.append(operation['paid_on'])
        rows.append({'id': identity, 'target_type': target_type, 'action': action, 'reason': reason,
            'target_id': target.id if target is not None else None, 'target_version': target.version if target is not None else None,
            'before': before, 'after': {**value, 'category': operation.get('category'), 'source': operation['source']},
            'issues': issues, 'can_apply': can_apply, 'selected_default': action == 'new' and can_apply and not issues and not initial_review_pending and not balance_at_row})
    identities = {row['id'] for row in rows}
    skipped = {item.get('identity') for item in source.configuration.get('row_corrections', {}).values() if item.get('skip')}
    for identity, binding in bindings.items():
        if identity in skipped: continue
        if identity in identities or binding.removed or binding.target_id in used_targets: continue
        rows.append({'id': digest({'missing': identity}), 'target_type': binding.target_type, 'action': 'conflict',
            'reason': 'missing_from_source', 'target_id': binding.target_id, 'target_version': binding.target_version,
            'before': binding.last_source, 'after': {**binding.last_source,'source':{**binding.source_ref,'missing_identity':identity}}, 'issues': [], 'can_apply': True, 'selected_default': False, 'review_action':'acknowledge_missing'})
    missing_days = defaultdict(set)
    missing_amounts = defaultdict(set)
    for row in rows:
        old = row['after']
        if row['reason'] != 'missing_from_source' or plan_row(row['target_type'], old) or not old.get('paid_on'):
            continue
        account, paid_on = old['account'], date.fromisoformat(old['paid_on'])
        missing_days[account].add(paid_on)
        missing_amounts[account, Decimal(old['amount'])].add(paid_on)
    window = calc_settings.get(db, source.tenant_id, 'channels.source_correction_days')
    for row in rows:
        value = row['after']
        if row['action'] != 'new' or plan_row(row['target_type'], value):
            continue
        account, paid_on = value['account'], date.fromisoformat(value['paid_on'])
        if paid_on in missing_days.get(account, ()) or any(
                abs((paid_on - old).days) <= window
                for old in missing_amounts.get((account, Decimal(value['amount'])), ())):
            row.update(action='conflict', reason='possible_source_correction', can_apply=False, selected_default=False)
    duplicated = Counter(row['id'] for row in rows)
    for index, row in enumerate(rows):
        if duplicated[row['id']] > 1:
            row.update(id=digest({'duplicate': row['id'], 'index': index}), action='invalid', reason='duplicate_source_id', can_apply=False, selected_default=False)
        source_ref = row['after'].get('source', {})
        lines = set(source_ref.get('lines') or [source_ref.get('line')])
        blocking = [error for error in parsed.get('semantic_errors', []) if error.get('blocking', True) and
            error.get('sheet') == source_ref.get('sheet') and (not error.get('cell') or
            int(''.join(char for char in error['cell'] if char.isdigit()) or '0') in lines)]
        if blocking:
            row.update(action='invalid', reason='source_formula_error', can_apply=False, selected_default=False)
    counts = Counter(row['action'] for row in rows)
    summary = {key: counts[key] for key in ('new', 'changed', 'conflicts', 'unchanged', 'invalid')}
    summary['conflicts'] = counts['conflict']
    from zoneinfo import ZoneInfo
    from ..models import now
    today = now().astimezone(ZoneInfo('Europe/Moscow')).date().isoformat()
    summary['factual_data_date'] = max((row['after']['paid_on'] for row in rows if row['target_type']=='operation' and
        row['reason']!='source_formula_error' and not row['after'].get('planned') and not any(issue.get('code') in
        {'invalid_date','invalid_money','negative_movement','multiple_movements','date_year_corrected','date_year_inferred'} for issue in row['issues']) and
        row['after'].get('paid_on') and row['after']['paid_on'] <= today), default=None)
    semantic_errors = parsed.get('semantic_errors', [])
    if semantic_errors:
        summary['semantic_errors'] = len(semantic_errors)
    basis = {'source_id': source.id, 'source_version': source.version, 'rows': rows,
        'semantic_errors': semantic_errors, 'balances': parsed.get('balances', [])}
    return {'rows': rows, 'summary': summary, 'preview_hash': digest(basis)}


def bind_item(db, source, row, target):
    if row['target_type'] == 'plan' and getattr(target, 'source_id', None) is None:
        # Explicitly accepted legacy plans become source-owned metadata without
        # changing their amount. A later file import cannot delete this binding.
        claim(db, target, target.version)
        target.source_id = source.id
        target.source = {**target.source, 'linked_source_id': source.id, 'identity_key': row['id']}
    item = db.scalar(select(Item).where(Item.tenant_id == source.tenant_id, Item.source_id == source.id, Item.identity_key == row['id']).with_for_update())
    if item is None:
        item = Item(tenant_id=source.tenant_id, source_id=source.id, identity_key=row['id'], target_type=row['target_type'],
            target_id=target.id, target_version=target.version, source_fingerprint=digest(financial(row['after'])),
            last_source=financial(row['after']), source_ref=row['after'].get('source', {}))
        db.add(item)
    else:
        item.target_id = target.id; item.target_version = target.version; item.source_fingerprint = digest(financial(row['after']))
        item.last_source = financial(row['after']); item.source_ref = row['after'].get('source', {}); item.removed = False
    for other in db.scalars(select(Item).where(Item.tenant_id == source.tenant_id, Item.source_id == source.id,
        Item.target_id == target.id, Item.target_type == row['target_type'], Item.identity_key != row['id'])):
        other.removed = True


def apply_rows(db, user, source, rows, selected, *, automatic=False):
    from ..domains.cash_ledger import Operation, Edit
    changed = created = unchanged = 0
    for row in rows:
        choose = row['id'] in selected
        if row['action'] == 'unchanged' and row['target_id']:
            target = db.get(OpexEntry if row['target_type'] == 'operation' else CashMonthlyPlan, row['target_id'])
            bind_item(db, source, row, target); unchanged += 1
            continue
        if not choose: continue
        if row['reason']=='missing_from_source':
            item = db.scalar(select(Item).where(Item.tenant_id==source.tenant_id,Item.source_id==source.id,
                Item.identity_key==row['after']['source']['missing_identity']).with_for_update())
            if item: item.removed=True
            unchanged += 1
            continue
        if not row['can_apply'] or automatic and (row['action'] != 'new' or not row['selected_default']):
            raise HTTPException(422, 'Выбранная строка требует исправления или ручной проверки')
        value = row['after']; ref = {**value.get('source', {}), 'document': source.id, 'linked_source_id': source.id,
            'identity_key': row['id'], 'source_owned': True, 'issues': [], 'source_reviewed': not automatic}
        if row['target_type'] == 'operation':
            values = {key: value[key] for key in FIELDS}
            values['amount'] = Decimal(values['amount'])
            previous = db.get(OpexEntry, row['target_id']) if row['target_id'] else None
            body = Edit(**values, version=row['target_version'],vat=previous.vat,links=previous.links) if previous is not None else Operation(**values,
                id=UUID(str(uuid5(NAMESPACE_URL, 'linked-finance:'+source.tenant_id+':'+source.id+':'+row['id']))))
            actor = {**user, '_source_review': True}
            target = cash.write(db, actor, body, identity=row['target_id'], source_entry={
                'source_key': previous.source_key if previous is not None and previous.source_key else digest({'source': source.id, 'identity': row['id']}),
                'source': {**(previous.source if previous is not None else {}), **ref}})
        else:
            if row['target_id']:
                target = db.scalar(select(CashMonthlyPlan).where(CashMonthlyPlan.id == row['target_id'], CashMonthlyPlan.tenant_id == source.tenant_id).with_for_update())
                claim(db, target, row['target_version'])
            else:
                target = CashMonthlyPlan(tenant_id=source.tenant_id, source_key=digest({'source': source.id, 'identity': row['id']}))
                db.add(target)
            target.period = date.fromisoformat(value['period']); target.amount = Decimal(value['amount'])
            target.category_code = value['category_code']; target.category = value.get('category', '')
            target.kind = value['kind']; target.source_id = source.id; target.source = ref; target.issues = []
        db.flush(); bind_item(db, source, row, target)
        if row['target_id']: changed += 1
        else: created += 1
    # Article names the platform does not know yet get a «куда отнести?» task.
    from .finance_new_articles import sync_tasks
    sync_tasks(db, user)
    return {'created': created, 'changed': changed, 'unchanged': unchanged}


def apply(db, user, identity, body):
    from .finance_sources import owned_run, owned, private_access, source_owner, next_run
    source, run = owned_run(db, user, identity)
    if source.configuration.get('profile') == 'unit_economics_v1':
        from . import unit_sync
        return unit_sync.apply(db, user, identity, body)
    from ..models import now
    previous = db.scalar(select(Application).where(Application.tenant_id == user['tenant_id'], Application.request_key == str(body.request_key)))
    if previous:
        if previous.run_id != run.id or previous.preview_hash != body.preview_hash or sorted(previous.selected_rows) != sorted(body.selected_rows) or previous.result.get('_activate') != body.activate:
            raise HTTPException(409, 'Ключ применения уже использован с другими условиями')
        return {key: value for key, value in previous.result.items() if not key.startswith('_')}
    cash.ledger_lock(db, source.tenant_id)
    source = owned(db, user['tenant_id'], source.id, lock=True)
    private_access(db, user, source); source_owner(db, source)
    if source.version != body.source_version or run.source_version != source.version or source.latest_run_id != run.id:
        raise HTTPException(409, 'Настройки источника изменились; обновите предпросмотр')
    current = build_preview(db, source, run.snapshot['parsed'])
    selected = set(body.selected_rows)
    plan_review = (not body.activate and source.initial_accepted_at is not None
                   and unchanged_missing_plans(selected, run.snapshot['rows'], current['rows']))
    if run.preview_hash != body.preview_hash:
        raise HTTPException(409, 'Журнал, правила или источник изменились; создайте новый предпросмотр')
    if current['preview_hash'] != body.preview_hash:
        # A scheduled run can post new facts right after saving the preview.
        # Under the ledger lock, let the user acknowledge the same missing plans.
        if not plan_review:
            raise HTTPException(409, 'Журнал, правила или источник изменились; создайте новый предпросмотр')
    keys = {row['id'] for row in current['rows']}
    if not selected <= keys: raise HTTPException(422, 'Выбранная строка отсутствует в предпросмотре')
    was_initial = source.initial_accepted_at is None
    rows_to_apply = [row for row in current['rows'] if row['id'] in selected] if plan_review else current['rows']
    result = apply_rows(db, user, source, rows_to_apply, selected)
    missing = [row for row in current['rows'] if row['id'] in selected and row['reason'] == 'missing_from_source']
    missing_plans = sum(bool(plan_row(row['target_type'], row['after'])) for row in missing)
    if was_initial or len(missing) > missing_plans:
        # Initial acceptance is a baseline, not permission to import unchecked
        # historical rows at the next daily run. They remain explicitly reviewable.
        for row in current['rows']:
            if row['target_id'] or row['id'] in body.selected_rows or row['action']=='unchanged': continue
            if not was_initial and row['reason']!='possible_source_correction': continue
            previous_item = db.scalar(select(Item).where(Item.tenant_id==source.tenant_id, Item.source_id==source.id, Item.identity_key==row['id']))
            if previous_item is None:
                db.add(Item(tenant_id=source.tenant_id,source_id=source.id,identity_key=row['id'],target_type=row['target_type'],
                    target_id='',target_version=0,source_fingerprint=digest(financial(row['after'])),last_source=financial(row['after']),
                    source_ref={**row['after'].get('source',{}),'pending_initial_review':True}))
    source.initial_accepted_at = source.initial_accepted_at or now()
    if body.activate and not source.enabled:
        source.enabled = True; claim(db, source, source.version)
    source.next_run_at = next_run(source.configuration) if source.enabled else None
    public = {'id': str(body.request_key), 'source_id': source.id, **result, 'enabled': source.enabled, 'version': source.version}
    db.add(Application(tenant_id=source.tenant_id, source_id=source.id, run_id=run.id, source_version=body.source_version,
        preview_hash=body.preview_hash, request_key=str(body.request_key), selected_rows=body.selected_rows,
        result={**public, '_activate': body.activate, '_plan_review': plan_review}))
    log(db, user, 'finance.source_applied', {'source_id': source.id, 'run_id': run.id, **result,
        'acknowledged_missing_plans': missing_plans, 'activated': body.activate})
    db.flush()
    return public
