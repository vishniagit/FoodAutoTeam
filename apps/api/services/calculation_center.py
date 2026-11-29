"""Team calculation workspace: exact identities, dated evidence and explicit decisions."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from hashlib import sha256
import json
from uuid import uuid4, uuid5
from fastapi import HTTPException
from sqlalchemy import func, select
from ..models import SKU, now
from ..calculation_models import CalculationImport as Batch, CalculationSourceRow as Row, ProductCostVersion as Cost, CalculationRecord as Record
from ..calculation_schemas import EconomicsInput, ProcurementInput, LaunchInput, CalculationCostInput
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as Fact
from ..security import permissions
from .access_scope_guard import context_for_actor, sku_predicates
from .audit import log
from .operations import claim
from . import calculation_math as math
from .offer_units import confirmed_factor, quality

CAP = 5000
BANK_SHEETS = ('затраты факт', 'план затрат', 'ДДС')


def source_privacy_conditions(db, user):
    from .cash_ledger import can_payroll
    return [] if can_payroll(db, user) else [Row.sheet.not_in(BANK_SHEETS)]


def business_today(db, tenant):
    from .catalog_quality_runtime import clock
    return clock(db, tenant, now())[1]


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str, allow_nan=False).encode()).hexdigest()


def allowed(user, permission):
    if permission not in permissions(user): raise HTTPException(403, 'Недостаточно прав')


def has_whole_workspace(user):
    context = context_for_actor(user)
    return not context.blocked and context.brands.mode == context.categories.mode == 'all'


def whole_workspace(user):
    if not has_whole_workspace(user):
        raise HTTPException(403, 'Работа с общими документами требует доступа ко всему ассортименту')


def product(db, user, identity, lock=False):
    query = select(SKU).where(SKU.id == identity, *sku_predicates(db, context_for_actor(user)))
    sku = db.scalar(query.with_for_update() if lock else query)
    if sku is None: raise HTTPException(404, 'Товар не найден')
    return sku


def owned_row(db, user, identity, lock=False):
    whole_workspace(user)
    query = select(Row).where(Row.tenant_id == user['tenant_id'], Row.id == identity)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None: raise HTTPException(404, 'Строка источника не найдена')
    if row.sheet in BANK_SHEETS:
        from .cash_ledger import can_payroll
        if not can_payroll(db, user): raise HTTPException(403, 'Содержимое банковского документа доступно по отдельному праву')
    return row


def costs_for(db, tenant, identities):
    return list(db.scalars(select(Cost).where(Cost.tenant_id == tenant, Cost.sku_id.in_(identities)).order_by(Cost.version))) if identities else []


def dated_cost(rows, as_of, *, planned=False):
    eligible = [r for r in rows if r.effective_on <= as_of and (planned or r.state == 'confirmed')]
    return max(eligible, key=lambda r: (r.effective_on, r.version), default=None)


def cost_dict(row):
    return {'id': row.id, 'sku_id': row.sku_id, 'version': row.version, 'effective_on': row.effective_on.isoformat(),
            'state': row.state, 'unit': row.unit, 'currency': row.currency, 'unit_cost': math.amount(row.unit_cost, 6),
            'lines': row.lines, 'source_ref': row.source_ref, 'source_row_id': row.source_row_id,
            'snapshot': row.snapshot, 'created_at': row.created_at.isoformat(), 'created_by': row.created_by}


def overview(db, user, as_of):
    skus = list(db.scalars(select(SKU).where(*sku_predicates(db, context_for_actor(user)), SKU.status.not_in(('paused', 'archived'))).order_by(SKU.name).limit(CAP + 1)))
    if len(skus) > CAP: raise HTTPException(422, 'Сузьте ассортимент перед расчётом')
    histories = defaultdict(list)
    for row in costs_for(db, user['tenant_id'], [s.id for s in skus]): histories[row.sku_id].append(row)
    items = []
    for sku in skus:
        current = dated_cost(histories[sku.id], as_of)
        planned = dated_cost(histories[sku.id], as_of, planned=True)
        items.append({'id': sku.id, 'code': sku.code, 'name': sku.name, 'category': sku.category, 'status': sku.status,
                      'sku_version': sku.version, 'cost_version': max((r.version for r in histories[sku.id]), default=0),
                      'cost': math.amount(current.unit_cost) if current else None,
                      'planned_cost': math.amount(planned.unit_cost) if planned else None,
                      'unit': (current or planned).unit if (current or planned) else None,
                      'source_ref': current.source_ref if current else None,
                      'legacy_cost': math.amount(sku.cost) if sku.cost > 0 else None, 'channels': sku.channels})
    return {'as_of': as_of.isoformat(), 'items': items, 'total': len(items), 'missing': sum(r['cost'] is None for r in items),
            'can_write': 'finance.write' in permissions(user), 'algorithm': math.ALGORITHM}


def match_rows(db, user, rows):
    whole_workspace(user)
    skus = list(db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']).limit(CAP + 1)))
    if len(skus) > CAP: raise HTTPException(422, 'Каталог превышает предел сопоставления')
    by_code = {s.code.casefold(): s for s in skus}
    by_id = {s.id: s for s in skus}
    offers = {(provider, external): sku_id for provider, external, sku_id in db.execute(select(Account.provider, Offer.external_sku, Offer.sku_id)
        .join(Offer, (Offer.account_id == Account.id) & (Offer.tenant_id == Account.tenant_id)).where(Account.tenant_id == user['tenant_id']))}
    result = []
    for entry in rows:
        payload = dict(entry)
        code = str(payload.get('code') or '').casefold()
        if payload.get('identifier_kind') == 'external_sku':
            sku = by_id.get(offers.get((payload.get('provider'), code)))
        else:
            sku = by_code.get(code) if code else None
        suggestions = []
        issues = list(payload.get('issues') or [])
        if sku is None and payload.get('name') and payload.get('kind') in ('cost', 'procurement', 'candidate', 'portfolio', 'launch'):
            name = payload['name'].casefold()
            ranked = sorted(((SequenceMatcher(None, name, s.name.casefold()).ratio(), s) for s in skus), key=lambda x: (-x[0], x[1].code))
            suggestions = [{'id': s.id, 'code': s.code, 'name': s.name} for score, s in ranked[:3] if score >= .6]
        if payload.get('kind') in ('cost', 'procurement', 'portfolio') and sku is None: issues.append('Нет точного совпадения с SKU')
        if sku and payload.get('product_status') == 'выведен' and sku.status == 'active': issues.append('В источнике выведен, в каталоге активен')
        result.append({'payload': payload, 'sku_id': sku.id if sku else None, 'issues': issues, 'suggestions': suggestions})
    return result


def import_preview(db, user, body):
    matched = match_rows(db, user, body.rows)
    fingerprint = digest({'name': body.name, 'source_ref': body.source_ref, 'metadata': body.metadata, 'rows': body.rows})
    return {'fingerprint': fingerprint, 'name': body.name, 'total': len(matched), 'matched': sum(r['sku_id'] is not None for r in matched),
            'kinds': dict(Counter(r['payload']['kind'] for r in matched)), 'items': matched[:100], 'preview_limit': 100}


def import_save(db, user, body):
    allowed(user, 'finance.write'); whole_workspace(user)
    # Tenant-level row lock serializes identical imports without imposing a
    # workspace-wide application lock on calculation reads.
    db.scalar(select(SKU.id).where(SKU.tenant_id == user['tenant_id']).order_by(SKU.id).limit(1).with_for_update())
    preview = import_preview(db, user, body)
    previous = db.scalar(select(Batch).where(Batch.tenant_id == user['tenant_id'], Batch.fingerprint == preview['fingerprint']))
    if previous: return {'id': previous.id, 'unchanged': True, 'total': previous.metadata_snapshot['rows']}
    batch = Batch(id=str(uuid4()), tenant_id=user['tenant_id'], name=body.name, source_ref=body.source_ref,
                  fingerprint=preview['fingerprint'], metadata_snapshot={**body.metadata, 'rows': len(body.rows), 'kinds': preview['kinds']}, created_by=user['id'])
    db.add(batch)
    matched = match_rows(db, user, body.rows)
    for i, item in enumerate(matched):
        payload = item['payload']
        db.add(Row(tenant_id=user['tenant_id'], import_id=batch.id, position=i, kind=payload['kind'], sheet=payload['sheet'],
                   source_line=payload['source_line'], payload={**payload, 'suggestions': item['suggestions']}, issues=item['issues'],
                   sku_id=item['sku_id'], status='review', resolution={}))
    log(db, user, 'calculation.import_created', {'id': batch.id, 'fingerprint': batch.fingerprint, 'rows': len(matched)})
    db.flush()
    return {'id': batch.id, 'unchanged': False, 'total': len(matched)}


def resolve(db, user, identity, body):
    allowed(user, 'finance.write')
    row = owned_row(db, user, identity, lock=True)
    if row.status in ('applied', 'development'): raise HTTPException(409, 'По строке уже принято решение; используйте новую ревизию источника')
    if body.sku_id: product(db, user, body.sku_id)
    claim(db, row, body.version)
    row.sku_id = body.sku_id
    row.status = 'rejected' if body.action == 'reject' else 'linked'
    row.resolution = {'note': body.note, 'actor': user['id'], 'at': now().isoformat()}
    log(db, user, 'calculation.source_resolved', {'id': row.id, 'version': row.version, 'sku_id': row.sku_id, 'status': row.status, 'note': body.note})
    return {'id': row.id, 'version': row.version, 'status': row.status}


def cost_candidates(db, user, as_of):
    """Evidence side by side, including unresolved identities; never guess a link."""
    whole_workspace(user)
    report = overview(db, user, as_of)
    rows = list(db.scalars(select(Row).where(Row.tenant_id == user['tenant_id'], Row.kind.in_(['cost', 'procurement']), *source_privacy_conditions(db, user))
                          .order_by(Row.import_id, Row.position).limit(12001)))
    if len(rows) > 12000: raise HTTPException(422, 'Сузьте документы перед сверкой стоимости')
    batches = {r.id: r for r in db.scalars(select(Batch).where(Batch.tenant_id == user['tenant_id']))}
    candidates = defaultdict(list)
    storefronts = defaultdict(list)
    # Exact legacy article is evidence for review, never an approved identity.
    legacy_articles = defaultdict(set)
    for row in rows:
        article = str(row.payload.get('old_article') or '').strip().casefold()
        if row.sku_id and article and row.sheet != 'Себес': legacy_articles[article].add(row.sku_id)
    unmatched = []
    for row in rows:
        value = row.payload.get('cost')
        batch = batches.get(row.import_id)
        if row.kind == 'procurement' and not value:
            if row.sku_id:
                provider = row.payload.get('provider')
                storefronts[row.sku_id].append({'provider': provider, 'sheet': row.sheet,
                    'source_line': row.source_line, 'selling_price': row.payload.get('raw', {}).get('AI' if provider == 'ozon' else 'K'),
                    'cost': None, 'document': batch.name if batch else ''})
            continue
        item = {'id': row.id, 'version': row.version, 'status': row.status, 'sheet': row.sheet,
                'source_line': row.source_line, 'cost': value, 'unit': row.payload.get('unit'),
                'name': row.payload.get('name'), 'code': row.payload.get('code'), 'issues': row.issues,
                'source_ref': batch.source_ref if batch else '', 'document': batch.name if batch else '',
                'source_group': row.import_id + ':' + row.sheet}
        if row.sku_id: candidates[row.sku_id].append(item)
        elif row.status == 'review':
            unmatched.append(item)
            article = str(row.payload.get('old_article') or '').strip().casefold()
            if row.sheet == 'Себес' and len(legacy_articles[article]) == 1:
                proposed_sku = next(iter(legacy_articles[article]))
                candidates[proposed_sku].append({**item, 'status': 'proposed', 'identity_confirmed': False})
    return {**report, 'items': [{**item, 'candidates': candidates[item['id']], 'storefronts': storefronts[item['id']]} for item in report['items']],
            'unmatched': unmatched}


def identity_comparison(db, user, identity, sku_id):
    from ..food_models import FoodSpecification
    from .calculation_import import canonical
    row = owned_row(db, user, identity)
    sku = product(db, user, sku_id)
    specification = db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id == user['tenant_id'], FoodSpecification.sku_id == sku.id))
    barcodes = sorted({str(code) for values in db.scalars(select(Offer.barcodes).where(Offer.tenant_id == user['tenant_id'], Offer.sku_id == sku.id)) for code in (values or [])})
    source = row.payload
    source_barcode = source.get('barcode')
    if not source_barcode and row.kind == 'procurement' and source.get('provider') == 'wb':
        source_barcode = canonical(source.get('raw', {}).get('B'))
    return {'source': {'name': source.get('name'), 'code': source.get('code'),
                       'ingredients': source.get('ingredients') or source.get('composition'),
                       'weight': source.get('net_weight_g') or source.get('weight'),
                       'barcodes': source.get('barcodes') or ([source_barcode] if source_barcode else [])},
            'catalog': {'name': sku.name, 'code': sku.code, 'ingredients': specification.ingredients if specification else None,
                        'weight': str(specification.net_weight_g) if specification and specification.net_weight_g is not None else None,
                        'barcodes': barcodes}, 'source_version': row.version}


def save_bulk_costs(db, user, body):
    """All selections are CAS checked before publication, in one transaction."""
    allowed(user, 'finance.write'); whole_workspace(user)
    group_hash = digest({'actor': user['id'], 'body': body.model_dump(mode='json')})
    receipt = db.scalar(select(Record).where(Record.tenant_id == user['tenant_id'], Record.request_key == str(body.request_key)))
    if receipt:
        if receipt.kind != 'cost_confirmation' or receipt.request_hash != group_hash:
            raise HTTPException(409, 'Ключ группы уже использован с другими параметрами')
        return {**receipt.snapshot, 'unchanged': True}
    if body.effective_on > business_today(db, user['tenant_id']):
        raise HTTPException(422, 'Будущую стоимость сохраняйте как план')
    selections = sorted(body.items, key=lambda item: item.sku_id)
    for item in selections: product(db, user, item.sku_id, lock=True)
    prepared = []
    for item in selections:
        row = owned_row(db, user, item.source_row_id, lock=True)
        if row.kind not in ('cost', 'procurement') or row.sku_id != item.sku_id:
            raise HTTPException(409, 'Сначала подтвердите связь строки с товаром на экране сверки')
        try:
            value = Decimal(str(row.payload.get('cost')))
            if not value.is_finite() or value <= 0 or value > 1000000000: raise ValueError()
        except (ValueError, ArithmeticError):
            raise HTTPException(422, 'В выбранной строке нет положительной стоимости') from None
        batch = db.scalar(select(Batch).where(Batch.tenant_id == user['tenant_id'], Batch.id == row.import_id))
        source_ref = f'{batch.source_ref if batch else row.import_id} · {row.sheet}, строка {row.source_line}'
        payload = CalculationCostInput.model_validate({'expected_version': item.expected_version,
            'effective_on': body.effective_on, 'state': 'confirmed', 'unit': item.unit,
            'source_ref': source_ref[:1000], 'source_row_id': row.id,
            'request_key': uuid5(body.request_key, item.sku_id), 'lines': [{'kind': 'product',
            'label': (row.payload.get('name') or 'Стоимость источника')[:200], 'quantity': '1',
            'unit_price': math.amount(value, 6), 'unit': item.unit, 'source_ref': source_ref[:1000]}]})
        previous = db.scalar(select(Cost).where(Cost.tenant_id == user['tenant_id'], Cost.request_key == str(payload.request_key)))
        if previous:
            expected_hash = digest({'sku_id': item.sku_id, 'actor': user['id'], 'body': payload.model_dump(mode='json')})
            if previous.request_hash != expected_hash or previous.snapshot.get('bulk_note') != body.note or previous.snapshot.get('source_version') != item.source_version:
                raise HTTPException(409, 'Ключ группы уже использован с другими параметрами')
        else:
            if row.version != item.source_version or row.status not in ('review', 'linked'):
                raise HTTPException(409, 'Строка источника изменилась. Обновите группу перед подтверждением')
            from .pnl_period_lock import assert_month_open
            assert_month_open(db, user['tenant_id'], body.effective_on, through_future=True)
            latest = db.scalar(select(func.max(Cost.version)).where(Cost.tenant_id == user['tenant_id'], Cost.sku_id == item.sku_id)) or 0
            if latest != item.expected_version: raise HTTPException(409, 'Стоимость изменилась. Обновите группу перед подтверждением')
        prepared.append((item, row, payload, previous))
    # A reused group key must describe the same complete set, including removals.
    fingerprint = digest(body.model_dump(mode='json'))
    for _, _, _, previous in prepared:
        if previous and previous.snapshot.get('bulk_fingerprint') != fingerprint:
            raise HTTPException(409, 'Состав группы изменился; используйте новый запрос')
    result = []
    for item, row, payload, previous in prepared:
        if not previous and row.status == 'review':
            claim(db, row, item.source_version)
            row.status = 'linked'
            row.resolution = {'note': body.note, 'actor': user['id'], 'at': now().isoformat()}
        result.append(save_cost(db, user, item.sku_id, payload, bulk_evidence=None if previous else {
            'bulk_note': body.note, 'source_version': item.source_version, 'bulk_fingerprint': fingerprint}))
    response = json.loads(json.dumps({'items': result, 'total': len(result), 'unchanged': False}, default=str))
    db.add(Record(tenant_id=user['tenant_id'], sku_id=None, kind='cost_confirmation',
        request_key=str(body.request_key), request_hash=group_hash, fingerprint=digest(response),
        snapshot=response, created_by=user['id']))
    db.flush()
    log(db, user, 'calculation.cost_group_confirmed', {'request_key': str(body.request_key), 'count': len(result),
        'effective_on': body.effective_on.isoformat()})
    return response


def save_cost(db, user, sku_id, body, *, bulk_evidence=None):
    allowed(user, 'finance.write')
    sku = product(db, user, sku_id, lock=True)
    request_hash = digest({'sku_id': sku_id, 'actor': user['id'], 'body': body.model_dump(mode='json')})
    previous = db.scalar(select(Cost).where(Cost.tenant_id == user['tenant_id'], Cost.request_key == str(body.request_key)))
    if previous:
        if previous.request_hash != request_hash: raise HTTPException(409, 'Ключ запроса уже использован с другими параметрами')
        return {**cost_dict(previous), 'unchanged': True}
    from .pnl_period_lock import assert_month_open
    assert_month_open(db, user['tenant_id'], body.effective_on, through_future=body.state == 'confirmed')
    latest = db.scalar(select(func.max(Cost.version)).where(Cost.tenant_id == user['tenant_id'], Cost.sku_id == sku_id)) or 0
    if latest != body.expected_version: raise HTTPException(409, 'Стоимость изменилась; обновите историю и сверьте новую версию')
    if body.impact_hash:
        from .cost_impact import preview as impact_preview
        if impact_preview(db, user, sku_id, body)['preview_hash'] != body.impact_hash:
            raise HTTPException(409, 'Основание расчёта изменилось; проверьте последствия ещё раз')
    if body.state == 'confirmed' and body.effective_on > business_today(db, user['tenant_id']): raise HTTPException(422, 'Будущую стоимость сохраняйте как план')
    source = None
    if body.source_row_id:
        source = owned_row(db, user, body.source_row_id, lock=True)
        if source.sku_id != sku_id or source.status != 'linked': raise HTTPException(409, 'Сначала подтвердите связь строки с товаром')
    dependency_snapshot = []
    for line in body.lines:
        if line.component_sku_id:
            if line.component_sku_id == sku_id: raise HTTPException(422, 'Товар не может быть собственным компонентом')
            component = product(db, user, line.component_sku_id)
            component_rows = costs_for(db, user['tenant_id'], [component.id])
            current = dated_cost(component_rows, body.effective_on, planned=body.state == 'planned')
            if current is None or current.unit_cost != line.unit_price: raise HTTPException(409, 'Стоимость компонента не соответствует выбранной дате')
            if line.unit != current.unit: raise HTTPException(422, 'Единица компонента должна совпадать с единицей его стоимости')
            # Existing dependency snapshots make indirect cycles detectable.
            visited = {component.id}
            pending = [current]
            while pending:
                parent = pending.pop()
                for dep in parent.snapshot.get('dependencies', []):
                    if dep['sku_id'] == sku_id: raise HTTPException(422, 'Цикл в составе набора')
                    if dep['sku_id'] not in visited:
                        visited.add(dep['sku_id'])
                        ancestor = db.scalar(select(Cost).where(Cost.tenant_id == user['tenant_id'], Cost.id == dep['cost_id']))
                        if ancestor: pending.append(ancestor)
                if len(visited) > 100: raise HTTPException(422, 'Состав набора слишком глубокий')
            dependency_snapshot.append({'sku_id': component.id, 'cost_id': current.id, 'version': current.version, 'unit': current.unit})
    try: result = math.cost(body.lines)
    except ValueError as exc: raise HTTPException(422, str(exc)) from None
    baseline = {'legacy_before': str(sku.cost)} if body.state == 'confirmed' and sku.cost > 0 and not any(r.state == 'confirmed' for r in costs_for(db, user['tenant_id'], [sku_id])) else {}
    row = Cost(tenant_id=user['tenant_id'], sku_id=sku_id, version=latest + 1, effective_on=body.effective_on, state=body.state,
               unit=body.unit, currency='RUB', unit_cost=Decimal(result['unit_cost']), source_ref=body.source_ref,
               source_row_id=body.source_row_id, lines=result['lines'], snapshot={'algorithm': math.ALGORITHM,
               'sku_version': sku.version, 'dependencies': dependency_snapshot, 'source_payload': source.payload if source else None,
               **(bulk_evidence or {})},
               request_key=str(body.request_key), request_hash=request_hash, created_by=user['id'])
    row.snapshot = {**row.snapshot, **baseline}
    db.add(row); db.flush()
    # Keep the old catalog editable contracts intact. Only publish a confirmed
    # cost that is effective now; historic and future versions stay dated evidence.
    today_cost = dated_cost(costs_for(db, user['tenant_id'], [sku_id]), business_today(db, user['tenant_id']))
    if today_cost and sku.cost != today_cost.unit_cost.quantize(Decimal('.01')):
        from ..domains.catalog import invalidate_approvals
        claim(db, sku, sku.version)
        sku.cost = today_cost.unit_cost.quantize(Decimal('.01'))
        invalidate_approvals(db, sku, user)
    if source:
        claim(db, source, source.version)
        source.status = 'applied'
        source.resolution = {**source.resolution, 'cost_id': row.id, 'cost_version': row.version}
    log(db, user, 'calculation.cost_created', {'id': row.id, 'sku_id': sku_id, 'version': row.version, 'cost': str(row.unit_cost), 'state': row.state})
    return cost_dict(row)


SCHEMAS = {'economics': EconomicsInput, 'procurement': ProcurementInput, 'launch': LaunchInput}


def preview(db, user, sku_id, kind, inputs):
    from pydantic import ValidationError
    if kind not in SCHEMAS: raise HTTPException(422, 'Неизвестный вид расчёта')
    sku = product(db, user, sku_id)
    try: body = SCHEMAS[kind].model_validate(inputs)
    except ValidationError as exc: raise HTTPException(422, exc.errors(include_context=False)) from None
    versions = costs_for(db, user['tenant_id'], [sku_id])
    current = dated_cost(versions, body.as_of, planned=True)
    value = current.unit_cost if current else None
    try: result = getattr(math, kind)(body, value)
    except ValueError as exc: raise HTTPException(422, str(exc)) from None
    snapshot = {'algorithm': math.ALGORITHM, 'sku': {'id': sku.id, 'code': sku.code, 'name': sku.name, 'version': sku.version},
                'kind': kind, 'inputs': body.model_dump(mode='json'), 'cost': cost_dict(current) if current else None, 'result': result}
    return {**snapshot, 'preview_hash': digest(snapshot), 'cost_is_plan': current.state == 'planned' if current else None}


def save_record(db, user, sku_id, body):
    allowed(user, 'finance.write')
    product(db, user, sku_id, lock=True)
    request_hash = digest({'sku_id': sku_id, 'actor': user['id'], 'body': body.model_dump(mode='json')})
    previous = db.scalar(select(Record).where(Record.tenant_id == user['tenant_id'], Record.request_key == str(body.request_key)))
    if previous:
        if previous.request_hash != request_hash: raise HTTPException(409, 'Ключ запроса уже использован')
        return {'id': previous.id, 'snapshot': previous.snapshot, 'unchanged': True}
    current = preview(db, user, sku_id, body.kind, body.inputs)
    if current['preview_hash'] != body.preview_hash: raise HTTPException(409, 'Исходные данные изменились; пересчитайте перед сохранением')
    row = Record(tenant_id=user['tenant_id'], sku_id=sku_id, kind=body.kind, request_key=str(body.request_key),
                 request_hash=request_hash, fingerprint=digest(current), snapshot=current, created_by=user['id'])
    db.add(row); db.flush()
    log(db, user, 'calculation.record_created', {'id': row.id, 'sku_id': sku_id, 'kind': body.kind, 'fingerprint': row.fingerprint})
    return {'id': row.id, 'snapshot': row.snapshot, 'unchanged': False}


def promote_candidate(db, user, row_id, body):
    allowed(user, 'ideas.write'); whole_workspace(user)
    from ..discovery_models import DevelopmentDossier
    row = owned_row(db, user, row_id, lock=True)
    if row.status == 'development': return {'id': row.resolution['dossier_id'], 'unchanged': True}
    if row.kind not in ('candidate', 'launch', 'portfolio'): raise HTTPException(422, 'Строка не является кандидатом новинки')
    if row.status == 'rejected': raise HTTPException(409, 'Кандидат отклонён')
    claim(db, row, body.version)
    dossier = DevelopmentDossier(tenant_id=user['tenant_id'], title=row.payload['name'][:200], creator=user['id'], owner=user['id'],
                                request_key='calculation:' + row.id, sku_id=row.sku_id, stage='brief',
                                specification=json.dumps({'source': row.payload, 'note': body.note}, ensure_ascii=False)[:8000],
                                history=[{'action': 'source_imported', 'actor': user['id'], 'source_row_id': row.id}])
    db.add(dossier); db.flush()
    row.status = 'development'; row.resolution = {'dossier_id': dossier.id, 'note': body.note, 'actor': user['id']}
    log(db, user, 'calculation.candidate_promoted', {'row_id': row.id, 'dossier_id': dossier.id})
    return {'id': dossier.id, 'unchanged': False}


def facts(db, user, sku_id, as_of, channel):
    """Actual facts and explicit coverage; imports remain separate snapshots."""
    from . import money_v2
    sku = product(db, user, sku_id)
    offers = list(db.scalars(select(Offer).join(Account, (Account.id == Offer.account_id) & (Account.tenant_id == Offer.tenant_id)).where(
        Offer.tenant_id == user['tenant_id'], Offer.sku_id == sku_id, Account.provider == channel)))
    start = as_of - timedelta(days=30)
    predicates = [Fact.tenant_id == user['tenant_id'], Fact.day >= start, Fact.day < as_of]
    source_ids = [(o.account_id, o.external_sku) for o in offers]
    pairs = set(source_ids)
    units_known = bool(offers) and all(confirmed_factor(o) is not None for o in offers)
    daily = defaultdict(int)
    for account, external, day, category, units in db.execute(select(Fact.account_id, Fact.external_sku, Fact.day, Fact.category, Fact.quantity)
        .where(*predicates, Fact.kind == 'sales', Fact.category == 'sale', Fact.account_id.in_([a for a, _ in source_ids] or ['']))):
        if (account, external) in pairs:
            offer = next(o for o in offers if o.account_id == account and o.external_sku == external)
            factor = confirmed_factor(offer)
            if factor is not None: daily[day] += abs(units or 0) * factor
    coverage = bool(offers) and all(money_v2.complete(db, user['tenant_id'], account, 'sales', start, as_of - timedelta(days=1)) for account in {o.account_id for o in offers})
    observations = [{'day': (start + timedelta(days=i)).isoformat(), 'units': (daily.get(start + timedelta(days=i), 0) if coverage else daily.get(start + timedelta(days=i))) if units_known else None, 'stock': None} for i in range(30)]
    total = sum(daily.values())
    return {'sku_id': sku.id, 'channel': channel, 'since': start.isoformat(), 'until': (as_of - timedelta(days=1)).isoformat(),
            'units': total if units_known else None, 'calendar_daily_average': math.amount(Decimal(total) / 30, 6) if coverage and units_known else None,
            'complete': coverage and units_known, **quality(sku.id, units_known), 'stock_history_complete': False, 'observations': observations,
            'forecast_reliable': False, 'reason': 'Для прогноза без искажения OOS нужна подтверждённая история наличия по дням',
            'registered_global_stock': sku.stock, 'global_stock_not_channel_allocation': True}


def budget_preview(db, user, body):
    whole_workspace(user)
    from . import opex
    count, total = opex.totals(db, user['tenant_id'], body.since, body.until)
    snapshot = {'algorithm': math.ALGORITHM, 'kind': 'budget', 'inputs': body.model_dump(mode='json'),
                'result': math.budget(body), 'actual_opex': {'count': count, 'total': math.amount(total), 'included_in_scenario': False}}
    return {**snapshot, 'preview_hash': digest(snapshot)}


def save_budget(db, user, body):
    allowed(user, 'finance.write'); whole_workspace(user)
    request_hash = digest({'actor': user['id'], 'body': body.model_dump(mode='json')})
    # A stable lock shared with source imports serializes request-key retries.
    db.scalar(select(SKU.id).where(SKU.tenant_id == user['tenant_id']).order_by(SKU.id).limit(1).with_for_update())
    previous = db.scalar(select(Record).where(Record.tenant_id == user['tenant_id'], Record.request_key == str(body.request_key)))
    if previous:
        if previous.request_hash != request_hash: raise HTTPException(409, 'Ключ запроса уже использован')
        return {'id': previous.id, 'snapshot': previous.snapshot, 'unchanged': True}
    current = budget_preview(db, user, body.inputs)
    if current['preview_hash'] != body.preview_hash: raise HTTPException(409, 'Факт расходов изменился; пересчитайте бюджет')
    row = Record(tenant_id=user['tenant_id'], sku_id=None, kind='budget', request_key=str(body.request_key),
                 request_hash=request_hash, fingerprint=digest(current), snapshot=current, created_by=user['id'])
    db.add(row); db.flush()
    log(db, user, 'calculation.budget_saved', {'id': row.id, 'fingerprint': row.fingerprint})
    return {'id': row.id, 'snapshot': row.snapshot, 'unchanged': False}


def forecast_preview(db, user, sku_id, body):
    sku = product(db, user, sku_id)
    snapshot = {'algorithm': math.ALGORITHM, 'kind': 'forecast', 'sku': {'id': sku.id, 'code': sku.code, 'version': sku.version},
                'inputs': body.model_dump(mode='json'), 'result': math.demand_forecast(body)}
    return {**snapshot, 'preview_hash': digest(snapshot)}


def save_forecast(db, user, sku_id, body):
    allowed(user, 'finance.write'); product(db, user, sku_id, lock=True)
    request_hash = digest({'actor': user['id'], 'sku_id': sku_id, 'body': body.model_dump(mode='json')})
    previous = db.scalar(select(Record).where(Record.tenant_id == user['tenant_id'], Record.request_key == str(body.request_key)))
    if previous:
        if previous.request_hash != request_hash: raise HTTPException(409, 'Ключ запроса уже использован')
        return {'id': previous.id, 'snapshot': previous.snapshot, 'unchanged': True}
    current = forecast_preview(db, user, sku_id, body.inputs)
    if current['preview_hash'] != body.preview_hash: raise HTTPException(409, 'Пересчитайте прогноз перед сохранением')
    row = Record(tenant_id=user['tenant_id'], sku_id=sku_id, kind='forecast', request_key=str(body.request_key), request_hash=request_hash,
                 fingerprint=digest(current), snapshot=current, created_by=user['id'])
    db.add(row); db.flush(); log(db, user, 'calculation.forecast_saved', {'id': row.id, 'sku_id': sku_id})
    return {'id': row.id, 'snapshot': row.snapshot, 'unchanged': False}


def order_from_record(db, user, identity, body):
    from uuid import uuid5, NAMESPACE_URL
    from ..workspace_models import PurchaseOrder, Supplier
    from .operations import exception_task, emit
    allowed(user, 'procurement.order.write')
    record = db.scalar(select(Record).where(Record.tenant_id == user['tenant_id'], Record.id == identity, Record.kind == 'procurement'))
    if record is None: raise HTTPException(404, 'Расчёт закупки не найден')
    sku = product(db, user, record.sku_id, lock=True)
    order_id = str(uuid5(NAMESPACE_URL, 'calculation-order:' + user['tenant_id'] + ':' + record.id))
    note = 'Расчёт ' + record.id + '. ' + body.source_ref
    previous = db.scalar(select(PurchaseOrder).where(PurchaseOrder.tenant_id == user['tenant_id'], PurchaseOrder.id == order_id))
    if previous:
        if previous.supplier_id != body.supplier_id or previous.unit_cost != body.unit_purchase_price or previous.expected_on != body.expected_on or previous.note != note:
            raise HTTPException(409, 'Из расчёта уже создан другой заказ; откройте его в закупках')
        return {'id': previous.id, 'status': previous.status, 'unchanged': True}
    if digest(record.snapshot) != record.fingerprint: raise HTTPException(409, 'Целостность расчёта нарушена')
    snapshot, result = record.snapshot, record.snapshot['result']
    if result['state'] != 'ready' or result['quantity'] <= 0: raise HTTPException(422, 'Расчёт не разрешает закупку')
    today = business_today(db, user['tenant_id'])
    if snapshot['inputs']['as_of'] != today.isoformat() or snapshot['sku']['version'] != sku.version:
        raise HTTPException(409, 'Пересчитайте закупку по актуальным данным на сегодня')
    supplier = db.scalar(select(Supplier).where(Supplier.tenant_id == user['tenant_id'], Supplier.id == body.supplier_id).with_for_update())
    if supplier is None: raise HTTPException(404, 'Поставщик не найден')
    if supplier.status == 'blocked': raise HTTPException(422, 'Поставщик заблокирован')
    if sku.status in ('paused', 'archived'): raise HTTPException(422, 'Товар отключён (пауза или выведен): закупка и изменение цены недоступны')
    quantity = result['quantity']
    if quantity < supplier.moq or quantity % supplier.pack_size: raise HTTPException(422, 'Количество не соответствует MOQ или кратности поставщика')
    if quantity * body.unit_purchase_price > Decimal(snapshot['inputs']['budget']): raise HTTPException(422, 'Закупочная цена превышает бюджет сценария')
    if body.expected_on < today: raise HTTPException(422, 'Укажите действующую дату поставки')
    from .committee_launch import plan_for_sku
    order = PurchaseOrder(id=order_id, tenant_id=user['tenant_id'], supplier_id=supplier.id, sku_id=sku.id,
                          quantity=quantity, unit_cost=body.unit_purchase_price, expected_on=body.expected_on, note=note, status='draft')
    plan_for_sku(db, user, sku.id, 'before_purchase', order=order)
    db.add(order); db.flush()
    exception_task(db, user['tenant_id'], 'purchase_order_approve', order.id, 'Проверить закупку по расчёту: ' + sku.name, 'head')
    emit(db, user['tenant_id'], 'purchase_order.created', {'order_id': order.id})
    log(db, user, 'calculation.order_draft_created', {'record_id': record.id, 'order_id': order.id, 'quantity': quantity})
    return {'id': order.id, 'status': order.status, 'unchanged': False}
