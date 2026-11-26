"""Unit workbook proposals, fenced diff application, and immutable source evidence."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from uuid import NAMESPACE_URL, uuid5
from fastapi import HTTPException
from sqlalchemy import select, func
from ..models import SKU, Audit, now
from ..workspace_models import ProductLink
from ..unit_sync_models import UnitArticleLink as Link, FFNorm
from ..finance_source_models import FinancialSourceRun as Run, FinancialSourceApplication as Application, FinancialSourceItem as Item
from ..calculation_models import ProductCostVersion as Cost, CalculationRecord as Record
from ..calculation_schemas import CalculationCostInput
from . import calculation_center as costs, finance_sources as sources
from .finance_source_access import source_owner
from .finance_sources_review import canonical
from .calculation_center import digest as content_hash
from .unit_workbook import norm, PROFILE
from .audit import log
from .operations import claim, exception_task, resolve_task

ACCEPTED = ('confirmed_claude', 'confirmed_human')
KIND = 'unit_workbook_scenario'


def key(row):
    return norm(row['article']) or ('onec:'+norm(row['onec_code']) if row['onec_code'] else
        'name:'+norm(row['name']) if row['name'] else '')


def state(link):
    return {k: (str(getattr(link, k)) if k == 'factor' else getattr(link, k)) for k in
            ('id', 'name', 'onec_code', 'sku_id', 'factor', 'status', 'confidence', 'evidence', 'version', 'decided_by')}


def propose(db, source, parsed, actor):
    tenant = source.tenant_id
    skus = list(db.scalars(select(SKU).where(SKU.tenant_id == tenant)))
    from .catalog_codes import resolver, lookup_key
    current, previous = resolver(db, tenant, skus)
    by_code = {**previous, **current}
    existing = {l.internal_key: l for l in db.scalars(select(Link).where(Link.tenant_id == tenant))}
    known = defaultdict(set)
    for link in db.scalars(select(ProductLink).where(ProductLink.tenant_id == tenant, ProductLink.system == 'onec', ProductLink.status == 'confirmed')):
        if link.sku_id and link.unit_factor and link.confirmed_by:
            known[link.external_id].add((link.sku_id, Decimal(link.unit_factor)))
    grouped = defaultdict(list)
    for row in parsed['rows']: grouped[key(row)].append(row)
    for internal, rows in grouped.items():
        if not internal: continue
        # Existing human/rejected decisions survive future downloads unchanged.
        if internal in existing: continue
        codes = {lookup_key(r['catalog_code']) for r in rows if r['catalog_code']}
        onec = {r['onec_code'] for r in rows if r['onec_code']}
        candidates = {(by_code[c].id, Decimal(1)) for c in codes if c in by_code}
        unknown_code = any(c not in by_code for c in codes)
        for c in onec: candidates |= known[c]
        exact = len(candidates) == 1 and not unknown_code and len(onec) <= 1 and bool(rows[0]['article'] or onec)
        if not candidates:
            ranked = sorted(skus, key=lambda s: SequenceMatcher(None, internal, norm(s.name)).ratio(), reverse=True)
            candidates = {(ranked[0].id, Decimal(1))} if ranked and SequenceMatcher(None, internal, norm(ranked[0].name)).ratio() >= .45 else set()
        target, factor = next(iter(candidates)) if len(candidates) == 1 else (None, Decimal(1))
        row = Link(tenant_id=tenant, internal_key=internal, name=rows[0]['article'] or rows[0]['name'],
            onec_code=next(iter(onec)) if len(onec) == 1 else None, sku_id=target, factor=Decimal(factor),
            status='confirmed_claude' if exact else 'pending', confidence='high' if exact else 'low',
            decided_by='Claude: точное соответствие в файле владельца' if exact else None,
            evidence={'source_id': source.id, 'catalog_codes': sorted(codes), 'onec_codes': sorted(onec),
                      'candidates': [{'sku_id': s, 'factor': str(f)} for s, f in sorted(candidates)],
                      'reason': 'Точное имя ↔ код каталога/подтверждённый код 1С' if exact else 'Проверьте название, код и коэффициент'})
        db.add(row); db.flush()
        log(db, actor, 'finance.unit_article_decision', {'link_id': row.id, 'before': None, 'after': state(row)})


def listing(db, user):
    costs.whole_workspace(user)
    from .cash_ledger import payroll_required
    payroll_required(db, user)
    links = list(db.scalars(select(Link).where(Link.tenant_id == user['tenant_id']).order_by(Link.name)))
    products = [{'id': s.id, 'code': s.code, 'name': s.name, 'is_component': s.is_component} for s in
                db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']).order_by(SKU.code))]
    return {'items': [state(l) for l in links], 'products': products}


def review_link(db, user, identity, body):
    costs.allowed(user, 'finance.write'); costs.whole_workspace(user)
    from .cash_ledger import payroll_required
    payroll_required(db, user)
    from .cash_ledger import ledger_lock
    ledger_lock(db, user['tenant_id'])
    row = db.scalar(select(Link).where(Link.tenant_id == user['tenant_id'], Link.id == identity).with_for_update())
    if row is None: raise HTTPException(404, 'Сопоставление не найдено')
    if row.version != body.version: raise HTTPException(409, 'Сопоставление изменилось; обновите список')
    before = state(row)
    if body.action == 'confirm':
        target = body.sku_id or row.sku_id
        costs.product(db, user, target)
        row.sku_id, row.factor = target, body.factor
    claim(db, row, body.version)
    row.status = 'confirmed_human' if body.action == 'confirm' else 'rejected'
    row.decided_by = user['id']
    db.flush()
    log(db, user, 'finance.unit_article_decision', {'link_id': row.id, 'before': before, 'after': state(row)})
    if before['sku_id'] and before['sku_id'] != row.sku_id:
        exception_task(db, user['tenant_id'], 'unit_article_remapped', row.id,
                       'Юнит-экономика: связь перенесена; проверьте ранее применённую себестоимость прежнего товара', 'finance')
    return state(row)


def history(db, user, identity):
    listing(db, user)
    if not db.scalar(select(Link.id).where(Link.tenant_id == user['tenant_id'], Link.id == identity)):
        raise HTTPException(404, 'Сопоставление не найдено')
    from ..workspace_models import Employee
    from .finance_source_access import SERVICE_ID
    names = dict(db.execute(select(Employee.subject, Employee.name).where(Employee.tenant_id == user['tenant_id'])).all())
    names[SERVICE_ID] = 'Служебная синхронизация'
    return {'items': [{'id': a.id, 'at': a.created_at, 'actor': a.actor, 'actor_name': names.get(a.actor, a.actor), **a.detail} for a in db.scalars(
        select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action == 'finance.unit_article_decision',
            Audit.detail['link_id'].as_string() == identity).order_by(Audit.created_at, Audit.id))]}


def preview(db, source, parsed):
    links = {l.internal_key: l for l in db.scalars(select(Link).where(Link.tenant_id == source.tenant_id))}
    items = {i.identity_key: i for i in db.scalars(select(Item).where(Item.tenant_id == source.tenant_id, Item.source_id == source.id))}
    rows, seen_targets = [], defaultdict(list)
    for source_row in parsed['rows']:
        if source_row['kind'] == 'commission': continue
        link = links.get(key(source_row))
        identity = content_hash([source_row['kind'], key(source_row), source_row['month'], source_row['provider']])
        values = canonical(source_row['values'])
        factor = link.factor if link else Decimal(1)
        # Internal article quantities convert to catalog units, including components.
        for k, v in list(values.items()):
            if isinstance(v, str): values[k] = format(Decimal(v)/factor, '.6f')
        fingerprint = content_hash({'values': values, 'sku_id': link.sku_id if link else None, 'factor': str(factor)})
        previous = items.get(identity)
        reason = ''
        if not source_row['valid']: reason = 'invalid_values'
        elif not link or link.status not in ACCEPTED or not link.sku_id: reason = 'article_confirmation_required'
        elif source_row['kind'] == 'cost':
            from .pnl_period_lock import assert_month_open
            try: assert_month_open(db, source.tenant_id, date.fromisoformat(source_row['month']+'-01'), through_future=True)
            except HTTPException: reason = 'closed_month'
            current = db.scalar(select(Cost).where(Cost.tenant_id == source.tenant_id, Cost.sku_id == link.sku_id,
                Cost.state == 'confirmed', Cost.effective_on == date.fromisoformat(source_row['month']+'-01')).order_by(Cost.version.desc()).limit(1))
            if current and not current.source_ref.startswith('unit_workbook:'): reason = 'existing_manual_cost'
        action = 'unchanged' if previous and previous.source_fingerprint == fingerprint else 'changed' if previous else 'new'
        pending_initial = bool(previous and previous.source_ref.get('pending_initial_review'))
        if pending_initial:
            action = 'new'
            if not reason: reason = 'initial_review_required'
        applicable = reason in ('', 'initial_review_required')
        row = {'id': identity, 'kind': source_row['kind'], 'article': source_row['article'] or source_row['name'],
            'month': source_row['month'], 'provider': source_row['provider'], 'sku_id': link.sku_id if link else None,
            'link_version': link.version if link else None, 'fingerprint': fingerprint, 'values': values, 'source': source_row,
            'action': action, 'reason': reason, 'can_apply': applicable, 'selected_default': not reason and action != 'unchanged',
            'before': previous.last_source if previous else None}
        rows.append(row)
        if row['sku_id']: seen_targets[row['kind'], row['sku_id'], row['month'], row['provider']].append(row)
    for group in seen_targets.values():
        if len(group) > 1:
            for row in group: row.update(reason='duplicate_target', can_apply=False, selected_default=False)
    present_ids = {r['id'] for r in rows}
    for identity, item in items.items():
        if identity not in present_ids:
            rows.append({'id': identity, 'kind': item.target_type, 'article': '', 'month': item.source_ref.get('month'),
                'values': {}, 'action': 'removed', 'reason': 'missing_from_source', 'can_apply': False, 'selected_default': False,
                'before': item.last_source})
    summary = {k: sum(r['action'] == k for r in rows) for k in ('new', 'changed', 'unchanged', 'removed')}
    summary.update(invalid=sum(bool(r['reason']) for r in rows),
        automatic_articles=sum(l.status == 'confirmed_claude' for l in links.values()),
        pending_articles=sum(l.status == 'pending' for l in links.values()))
    return {'rows': rows, 'summary': summary, 'preview_hash': content_hash(rows)}


def apply_rows(db, actor, source, run, rows, selected):
    result = {'cost': 0, 'ff': 0, 'scenario': 0}
    for row in rows:
        if row['id'] not in selected or row['action'] == 'unchanged': continue
        if not row['can_apply']: raise HTTPException(409, 'Строка требует исправления или подтверждения сопоставления')
        values, sku, month = row['values'], row['sku_id'], date.fromisoformat(row['month']+'-01')
        item = db.scalar(select(Item).where(Item.tenant_id == source.tenant_id, Item.source_id == source.id, Item.identity_key == row['id']))
        revision = item.target_version+1 if item else 1
        source_ref = 'unit_workbook:'+run.id
        basis = {'source_ref': source_ref, 'source_id': source.id, 'month': row['month'], 'sheet': row['source']['sheet'],
            'line': row['source']['line'], 'article': row['article'], 'values': values, 'link_version': row['link_version']}
        if row['kind'] == 'cost':
            version = db.scalar(select(func.max(Cost.version)).where(Cost.tenant_id == source.tenant_id, Cost.sku_id == sku)) or 0
            body = CalculationCostInput(expected_version=version, effective_on=month, state='confirmed', unit='шт', source_ref=source_ref,
                request_key=uuid5(NAMESPACE_URL, source.id+':'+row['id']+':'+str(revision)),
                lines=[{'label': label, 'kind': kind, 'quantity': '1', 'unit_price': values[field], 'unit': 'шт', 'source_ref': source_ref}
                       for label, kind, field in [('Стоимость 1С', 'product', 'onec_cost'), ('Упаковка', 'packaging', 'packaging')]])
            target = costs.save_cost(db, actor, sku, body, bulk_evidence={'basis': basis})
            identity = target['id']
        elif row['kind'] == 'ff':
            target = FFNorm(tenant_id=source.tenant_id, sku_id=sku, month=month, normative=values['normative'], actual=values['actual'],
                source_id=source.id, run_id=run.id, identity_key=row['id'], revision=revision, basis=basis)
            db.add(target); db.flush(); identity = target.id
        else:
            target = Record(tenant_id=source.tenant_id, sku_id=sku, kind=KIND,
                request_key=str(uuid5(NAMESPACE_URL, source.id+':'+row['id']+':'+str(revision))), request_hash=row['fingerprint'],
                fingerprint=content_hash(basis), snapshot={**basis, 'provider': row['provider'], 'revision': revision}, created_by=actor['id'])
            db.add(target); db.flush(); identity = target.id
        result[row['kind']] += 1
        if item is None:
            item = Item(tenant_id=source.tenant_id, source_id=source.id, identity_key=row['id'])
            db.add(item)
        item.target_type, item.target_id, item.target_version = row['kind'], identity, revision
        item.source_fingerprint, item.last_source, item.source_ref = row['fingerprint'], values, basis
        item.removed = False
        log(db, actor, 'finance.unit_workbook_applied', {'run_id': run.id, 'row': row['id'], 'kind': row['kind'], 'target_id': identity})
    db.flush()
    return result


def apply(db, user, identity, body):
    from .cash_ledger import ledger_lock
    ledger_lock(db, user['tenant_id'])
    source, run = sources.owned_run(db, user, identity)
    source = sources.owned(db, user['tenant_id'], source.id, lock=True)
    source_owner(db, source)
    if source.configuration.get('profile') != PROFILE: raise HTTPException(422, 'Другой профиль источника')
    receipt = db.scalar(select(Application).where(Application.tenant_id == user['tenant_id'], Application.request_key == str(body.request_key)))
    command = content_hash({'run': identity, 'body': body.model_dump(mode='json')})
    if receipt:
        if receipt.result.get('command_hash') != command: raise HTTPException(409, 'Ключ запроса уже использован')
        return receipt.result
    if source.latest_run_id != run.id or source.version != body.source_version or run.source_version != source.version:
        raise HTTPException(409, 'Появилась новая версия источника; обновите предпросмотр')
    current = preview(db, source, run.snapshot['parsed'])
    if body.preview_hash != current['preview_hash']: raise HTTPException(409, 'Сопоставления или данные изменились; обновите предпросмотр')
    selected = set(body.selected_rows)
    if selected - {r['id'] for r in current['rows']}: raise HTTPException(422, 'Неизвестные строки')
    result = apply_rows(db, user, source, run, current['rows'], selected)
    if source.initial_accepted_at is None:
        # Remember excluded baseline rows. Merely enabling the schedule must
        # never override a person's unchecked selection on the next download.
        for row in current['rows']:
            if row['id'] in selected or 'fingerprint' not in row: continue
            item = db.scalar(select(Item).where(Item.tenant_id == source.tenant_id, Item.source_id == source.id, Item.identity_key == row['id']))
            if item is None:
                db.add(Item(tenant_id=source.tenant_id, source_id=source.id, identity_key=row['id'], target_type=row['kind'],
                    target_id='', target_version=0, source_fingerprint=row['fingerprint'], last_source=row['values'],
                    source_ref={'pending_initial_review': True, 'month': row['month']}, removed=False))
    source.initial_accepted_at = source.initial_accepted_at or now()
    if body.activate: source.enabled = True
    source.next_run_at = sources.next_run(source.configuration) if source.enabled else None
    result.update(enabled=source.enabled, command_hash=command)
    db.add(Application(tenant_id=source.tenant_id, source_id=source.id, run_id=run.id, source_version=source.version,
        preview_hash=body.preview_hash, request_key=str(body.request_key), selected_rows=sorted(selected), result=result))
    log(db, user, 'finance.unit_workbook_accepted', {'run_id': run.id, 'result': result})
    return result


def reconcile(db, user, source, parsed):
    """A comparison only: workbook commissions never post facts or ledger entries."""
    from . import money_v2, pnl
    links = {l.internal_key: l for l in db.scalars(select(Link).where(Link.tenant_id == source.tenant_id))}
    reports = {}
    output = []
    for row in parsed['rows']:
        if row['kind'] != 'commission': continue
        link = links.get(key(row))
        if row['month'] not in reports:
            start, end = pnl.month_dates(row['month'])
            reports[row['month']] = money_v2.finance(db, user, start, end, provider='wb')
        report = reports[row['month']]
        facts = [r for r in report['products'] if link and link.status in ACCEPTED and r.get('id') == link.sku_id]
        complete = bool(facts) and all(r.get('fees_complete') for r in facts) and bool(report['providers']) and all(
            p['complete'] and not p['estimate'] and not set(p.get('unknown', [])) & {'commission', 'acquiring', 'logistics'} for p in report['providers'])
        values = {k: sum((Decimal(str(f.get('expense_groups', {}).get(k, 0))) for f in facts), Decimal(0)) if complete else None
                  for k in ('commission', 'acquiring', 'logistics')}
        output.append({'article': row['article'] or row['name'] or 'Без артикула', 'sku_id': link.sku_id if link else None,
            'month': row['month'], 'file': row['values'], 'system': {k: str(v) if v is not None else None for k, v in values.items()},
            'difference': {k: str(Decimal(row['values'][k])-v) if row['values'][k] is not None and v is not None else None for k, v in values.items()},
            'reason': None if complete else 'Нет подтверждённой связи или полного отчёта WB', 'read_only': True})
    return output


def update_review_task(db, source, current):
    if current['summary']['invalid']:
        exception_task(db, source.tenant_id, 'unit_workbook_review', source.id,
                       'ЮНИТ ОБЩИЙ: проверьте артикулы, формулы и изменения источника', 'finance')
    else: resolve_task(db, source.tenant_id, 'unit_workbook_review', source.id)
