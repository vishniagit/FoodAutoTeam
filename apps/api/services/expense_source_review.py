"""Human corrections produce new immutable previews through existing source logic."""
from copy import deepcopy
from decimal import Decimal
from collections import Counter
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from ..models import now
from ..finance_source_models import FinancialLinkedSource as Source, FinancialSourceRun as Run, FinancialSourceJob as Job
from . import cash_ledger as cash, cash_rules, finance_sources, finance_sources_review as review
from .cash_import import digest, normalize
from .operations import claim
from .audit import log


def corrected_operations(source, operations):
    overrides = source.configuration.get('row_corrections', {})
    result = []
    seen = Counter()
    for original in operations:
        value = deepcopy(original)
        mapped = {**original, 'account': source.configuration.get('account_mapping', {}).get(original.get('account'), original.get('account'))}
        original_key = review.operation_key(mapped)
        occurrence = seen[original_key]; seen[original_key] += 1
        correction = overrides.get(digest(original), {})
        if correction.get('skip'): continue
        if correction.get('paid_on'):
            uid = original.get('source', {}).get('operation_id') or original.get('source', {}).get('uid')
            identity = digest({'source': source.id, 'type': 'operation', 'uid': str(uid)}) if uid else digest(
                {'source': source.id, 'type': 'operation', 'key': original_key, 'occurrence': occurrence})
            value['source'] = {**value.get('source', {}), 'review_identity': identity}
            value['paid_on'] = correction['paid_on']
            value['period'] = value.get('period') or correction['paid_on'][:7] + '-01'
            value['issues'] = [i for i in value.get('issues', []) if i.get('code') not in {'invalid_date', 'invalid_period'}]
        result.append(value)
    return result


def errors(db, user):
    if not cash.can_payroll(db, user): return {'items': []}
    items = []
    for source in db.scalars(select(Source).where(Source.tenant_id == user['tenant_id'], Source.latest_run_id.is_not(None))):
        finance_sources.private_access(db, user, source)
        run = db.get(Run, source.latest_run_id)
        if run is None or run.tenant_id != user['tenant_id']: continue
        current = review.build_preview(db, source, run.snapshot['parsed'])
        for row in current['rows']:
            if row['action'] not in {'invalid', 'conflict'}: continue
            label = cash_rules.operation_label(row['after'])
            reason = ('Статья «' + label + '» не найдена в справочнике — сопоставьте со статьёй'
                if row['reason'] == 'unknown_category' else 'Нет даты платежа' if not row['after'].get('paid_on') and row['target_type'] == 'operation'
                else {'category_direction_conflict': 'Статья не соответствует направлению платежа',
                    'closed_month': 'Месяц закрыт', 'manual_changed': 'Запись исправлена вручную',
                    'unknown_account': 'Счёт не найден в справочнике', 'source_issues': 'Проверьте дату и сумму в источнике',
                    'source_formula_error': 'Ошибка формулы в источнике', 'ambiguous_identity': 'Нельзя однозначно сопоставить строку'}.get(row['reason'], 'Требуется проверка исходной строки'))
            items.append({'run_id': run.id, 'source_id': source.id, 'source_name': source.name, 'source_version': source.version,
                'preview_hash': current['preview_hash'], 'row': row, 'explanation': reason})
    return {'items': items}


def resolve(db, user, identity, body):
    cash.ledger_lock(db, user['tenant_id'])
    source, run = finance_sources.owned_run(db, user, identity)
    source = finance_sources.owned(db, user['tenant_id'], source.id, lock=True)
    finance_sources.private_access(db, user, source)
    finance_sources.source_owner(db, source)
    if source.version != body.source_version or source.latest_run_id != run.id:
        raise HTTPException(409, 'Предпросмотр изменился — обновите')
    current = review.build_preview(db, source, run.snapshot['parsed'])
    if current['preview_hash'] != body.preview_hash: raise HTTPException(409, 'Расходы изменились — повторите предпросмотр')
    row = next((r for r in current['rows'] if r['id'] == body.row_id), None)
    if row is None: raise HTTPException(404, 'Строка не найдена')
    after = row['after']
    if body.action == 'map':
        from .cash_categories import spec
        category = spec(db, user['tenant_id'], body.category_code)
        if category is None: raise HTTPException(422, 'Статья не найдена')
        label = cash_rules.operation_label(after)
        options = dict(source_id=source.id, applies_to='all')
        preview = cash_rules.preview(db, user, label, after['direction'], category['code'], category['kind'], **options)
        cash_rules.save(db, user, label, after['direction'], category['code'], category['kind'],
            version=preview['version'], preview_hash=preview['preview_hash'], **options)
    else:
        if body.action == 'skip' and row.get('target_id'):
            raise HTTPException(409, 'Строка уже в журнале — проверьте изменение в предпросмотре источника')
        if body.action == 'date' and (body.paid_on is None or after.get('paid_on') or row['target_type'] != 'operation'):
            raise HTTPException(422, 'Укажите дату строки без даты')
        ref = after.get('source', {})
        originals = [o for o in run.snapshot['parsed'].get('operations', []) if
            o.get('source', {}).get('sheet') == ref.get('sheet') and o.get('source', {}).get('line') == ref.get('line') and
            normalize(cash_rules.operation_label(o)) == normalize(cash_rules.operation_label(after)) and
            Decimal(o.get('amount', 0)) == Decimal(after.get('amount', 0))]
        if len(originals) != 1: raise HTTPException(409, 'Строка неоднозначна — исправьте исходную таблицу')
        if body.action == 'date':
            from .pnl_period_lock import assert_month_open
            assert_month_open(db, user['tenant_id'], body.paid_on, after.get('period'))
        key = digest(originals[0])
        source.configuration = {**source.configuration, 'row_corrections': {**source.configuration.get('row_corrections', {}),
            key: {'skip': True, 'identity': row['id']} if body.action == 'skip' else {'paid_on': body.paid_on.isoformat()}}}
        if body.action == 'skip':
            from ..finance_source_models import FinancialSourceItem
            pending = db.scalar(select(FinancialSourceItem).where(FinancialSourceItem.tenant_id == user['tenant_id'],
                FinancialSourceItem.source_id == source.id, FinancialSourceItem.identity_key == row['id'],
                FinancialSourceItem.target_id == '').with_for_update())
            if pending is not None: pending.removed = True
        claim(db, source, source.version)
    result = review.build_preview(db, source, run.snapshot['parsed'])
    job = Job(tenant_id=source.tenant_id, source_id=source.id, source_version=source.version,
        slot_key='review:' + str(uuid4()), state='succeeded', next_attempt_at=now())
    db.add(job); db.flush()
    updated = Run(tenant_id=source.tenant_id, source_id=source.id, job_id=job.id, source_version=source.version,
        raw_hash=run.raw_hash, content_hash=run.content_hash, preview_hash=result['preview_hash'], summary=result['summary'],
        snapshot={**run.snapshot, **result, 'review_of': run.id})
    db.add(updated); db.flush()
    source.latest_run_id = updated.id; job.run_id = updated.id
    log(db, user, 'finance.source_row_resolved', {'source_id': source.id, 'run_id': run.id,
        'new_run_id': updated.id, 'row_id': row['id'], 'action': body.action})
    return {'run_id': updated.id, 'source_version': source.version, **result}
