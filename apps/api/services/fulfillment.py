"""Local fulfillment decisions. No network transports and no implicit confirmations."""
from decimal import Decimal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, select

from . import product_policy_defaults
from ..models import Audit, SKU
from ..warehouse_stock_models import FulfillmentDecision as Decision
from ..workspace_models import BundleComponent, ProductLink
from ..workspace_v2_models import WorkspaceProductDetail
from . import catalog_codes, onec_stock
from .audit import log

CLAUDE = 'Claude по поручению владельца'
ACCEPTED = ('confirmed_claude', 'confirmed_human')


class Component(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sku_id: str
    quantity: int = Field(gt=0, le=1000000)


class Proposal(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sku_id: str | None = None
    factor: Decimal = Field(default=Decimal(1), gt=0, le=1000000, max_digits=18, decimal_places=6)
    components: list[Component] = Field(default_factory=list, max_length=200)
    new_code: str | None = Field(default=None, min_length=1, max_length=64)
    new_name: str | None = Field(default=None, min_length=1, max_length=500)
    new_is_component: bool = True

    @model_validator(mode='after')
    def unique_components(self):
        if len({c.sku_id for c in self.components}) != len(self.components):
            raise ValueError('Компонент повторяется в составе')
        if bool(self.new_code) != bool(self.new_name) or (self.new_code and self.sku_id):
            raise ValueError('Укажите товар либо код и название нового товара')
        return self


def decisions(db, tenant):
    return list(db.scalars(select(Decision).where(Decision.tenant_id == tenant).order_by(Decision.kind, Decision.code)))


def state(row):
    return {k: getattr(row, k) for k in ('status', 'proposal', 'confidence', 'explanation', 'version', 'decided_by')}


def record_change(db, user, row, before):
    db.flush()
    log(db, user, 'fulfillment.decision', {'decision_id': row.id, 'kind': row.kind, 'code': row.code,
        'source': row.source, 'before': before, 'after': state(row)})


def product(db, tenant, identity):
    sku = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.id == identity))
    if sku is None:
        raise HTTPException(404, 'Товар или компонент отсутствует в вашей организации')
    return sku


def create_product(db, user, code, name, is_component=True, *, ean=None, audit_context=None):
    from ..security import permissions
    if 'catalog.write' not in permissions(user):
        raise HTTPException(403, 'Создание товара требует права изменения каталога')
    from .catalog_code_reservation import guard_codes
    guard_codes(db, user['tenant_id'], [code])
    if catalog_codes.resolve(db, user['tenant_id'], code):
        raise HTTPException(409, 'Такой код товара уже существует')
    sku = product_policy_defaults.initialize(db, SKU(tenant_id=user['tenant_id'], code=code, name=name, category='Компоненты' if is_component else '',
        is_component=is_component, ean=ean, stock=0, price=0, cost=0, status='active'))
    db.add(sku); db.flush()
    log(db, user, 'fulfillment.product_created', {'sku_id': sku.id, 'code': code, 'is_component': is_component,
        'cost_reason': 'Себестоимость не задана; закупка требует заполненных условий', **(audit_context or {})})
    return sku


def effective(db, user, row):
    """Mirror accepted decisions into existing links/recipes, under the same lock/transaction."""
    tenant = user['tenant_id']
    proposal = Proposal.model_validate(row.proposal)
    accepted = row.status in ACCEPTED
    if row.kind == 'article':
        links = list(db.scalars(select(ProductLink).where(ProductLink.tenant_id == tenant,
            ProductLink.system == 'onec', ProductLink.external_id == row.code)))
        # Historical alternate accounts must not leave a second effective link.
        for link in links:
            link.status = 'rejected'
        if accepted:
            product(db, tenant, proposal.sku_id)
            link = next((l for l in links if l.account == 'stock:'+row.code), None)
            if link is None:
                link = ProductLink(tenant_id=tenant, system='onec', account='stock:'+row.code, external_id=row.code)
                db.add(link)
            link.sku_id, link.unit_factor = proposal.sku_id, proposal.factor
            link.status, link.confirmed_by = 'confirmed', row.decided_by
    else:
        kit = product(db, tenant, proposal.sku_id)
        detail = db.scalar(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id == tenant,
            WorkspaceProductDetail.sku_id == kit.id))
        if detail is None:
            detail = WorkspaceProductDetail(tenant_id=tenant, sku_id=kit.id)
            db.add(detail)
        detail.is_bundle = True
        db.execute(delete(BundleComponent).where(BundleComponent.tenant_id == tenant, BundleComponent.bundle_id == kit.id))
        if accepted:
            if not proposal.components:
                raise HTTPException(422, 'Заполните состав набора перед подтверждением')
            graph = {}
            for c in db.scalars(select(BundleComponent).where(BundleComponent.tenant_id == tenant)):
                graph.setdefault(c.bundle_id, []).append(c.component_id)
            graph[kit.id] = [c.sku_id for c in proposal.components]
            def walk(sid, path):
                if sid in path:
                    raise HTTPException(422, 'Цикл в составе набора')
                for child in graph.get(sid, []):
                    walk(child, path | {sid})
            walk(kit.id, set())
            for c in proposal.components:
                product(db, tenant, c.sku_id)
                db.add(BundleComponent(tenant_id=tenant, bundle_id=kit.id, component_id=c.sku_id, quantity=c.quantity))
    db.flush()


def reapply(db, user):
    snapshot = onec_stock.latest(db, user['tenant_id'])
    if snapshot:
        onec_stock.reapply(db, user, snapshot)


def prepare_article(db, user, code):
    """Move a new unmatched article into review without inventing a product."""
    from .catalog_code_reservation import writer_lease
    writer_lease(db)
    onec_stock.integration_lock(db, user['tenant_id'])
    existing = db.scalar(select(Decision).where(Decision.tenant_id == user['tenant_id'], Decision.kind == 'article', Decision.code == code))
    if existing:
        return {'id': existing.id, 'unchanged': True}
    view = onec_stock.overview(db, user['tenant_id'])
    article = next((r for r in view['products'] if r['code'] == code), None)
    if article is None:
        raise HTTPException(404, 'Артикул отсутствует в текущем снимке фулфилмента')
    if article['sku']:
        raise HTTPException(409, 'Артикул уже сопоставлен')
    row = Decision(tenant_id=user['tenant_id'], kind='article', code=code, name=article['name_1c'] or code,
        confidence='low', status='pending', explanation='Новый артикул фулфилмента: выберите товар или создайте компонент',
        source='Снимок фулфилмента '+view['snapshot']['id'], proposal=Proposal().model_dump(mode='json'))
    db.add(row)
    record_change(db, user, row, None)
    return {'id': row.id, 'unchanged': False}


def apply_file(db, tenant, document, *, apply=False):
    """Validate everything before writes; existing decisions (including human edits) always win."""
    if document.get('version') != 1:
        raise ValueError('Неизвестная версия файла сопоставления')
    user = {'id': CLAUDE, 'tenant_id': tenant, 'roles': ['head'], 'demo': False}
    if apply:
        from .catalog_code_reservation import writer_lease
        writer_lease(db)
        onec_stock.integration_lock(db, tenant)
    current, previous = catalog_codes.resolver(db, tenant)
    skus = {**previous, **current}
    if not skus:
        raise ValueError('Каталог организации пуст; проверьте tenant')
    existing = {(d.kind, d.code): d for d in decisions(db, tenant)}
    components = document['components']
    lookup_key = catalog_codes.lookup_key
    planned_codes = {c['ff_code']: lookup_key(c['ff_code'] if c['action'] == 'create_component' else c.get('sku'))
                     for c in components}
    for c in components:
        if c['action'] not in ('create_component', 'link', 'needs_decision'):
            raise ValueError('Неизвестное действие')
        target = skus.get(planned_codes[c['ff_code']])
        if c['action'] == 'link' and target is None:
            raise ValueError('Нет товара каталога: '+c['sku'])
        if c['action'] == 'create_component' and target and not target.is_component and ('article', c['ff_code']) not in existing:
            raise ValueError('Код компонента занят продаваемым товаром: '+c['ff_code'])
    planned = []
    for kind, entries in [('article', components), ('kit', document['kits'])]:
        for entry in entries:
            code = entry['ff_code'] if kind == 'article' else lookup_key(entry['sku'])
            if entry['confidence'] not in ('high', 'medium', 'low'):
                raise ValueError('Неизвестная уверенность')
            accepted = entry['confidence'] == 'high' and entry.get('action') != 'needs_decision'
            if kind == 'kit':
                target_sku = skus.get(code)
                if target_sku:
                    prior = next((d for (k, _), d in existing.items() if k == 'kit' and d.proposal.get('sku_id') == target_sku.id), None)
                    code = prior.code if prior else target_sku.code
                    skus[code] = target_sku
                if code not in skus:
                    raise ValueError('Нет набора каталога: '+code)
                if accepted and not entry['components']:
                    raise ValueError('Подтверждённый набор без состава')
                targets = []
                for c in entry['components']:
                    target = planned_codes.get(c.get('ff_code')) if 'ff_code' in c else lookup_key(c['sku_component'])
                    if not target or (target not in skus and target not in planned_codes.values()):
                        raise ValueError('Неизвестный компонент: '+str(target))
                    if type(c['qty']) is not int or not 0 < c['qty'] <= 1000000:
                        raise ValueError('Некорректное количество')
                    targets.append(skus[target].id if target in skus else target)
                if len(set(targets)) != len(targets):
                    raise ValueError('Повтор компонента')
            planned.append({'kind': kind, 'code': code, 'status': 'confirmed_claude' if accepted else 'pending',
                'operation': 'unchanged' if (kind, code) in existing else entry.get('action', 'recipe'), 'entry': entry})
    if len({(p['kind'], p['code']) for p in planned}) != len(planned):
        raise ValueError('Повтор строки в файле')
    if apply:
        for item in planned:
            if item['operation'] == 'unchanged':
                continue
            e, kind, code = item['entry'], item['kind'], item['code']
            if kind == 'article':
                target = planned_codes[code]
                if e['action'] == 'create_component' and target not in skus:
                    skus[target] = create_product(db, user, e['ff_code'], e['name'])
                proposal = Proposal(sku_id=skus[target].id if target else None, factor=e.get('factor', 1))
            else:
                proposal = Proposal(sku_id=skus[code].id, components=[Component(
                    sku_id=skus[planned_codes[c['ff_code']] if 'ff_code' in c else lookup_key(c['sku_component'])].id,
                    quantity=c['qty']) for c in e['components']])
            row = Decision(tenant_id=tenant, kind=kind, code=code, name=e.get('name', e.get('ff_name', code)),
                status=item['status'], confidence=e['confidence'], explanation=e.get('note') or document['confidence_legend'][e['confidence']],
                source=document['prepared_by']+'; '+document['source'], proposal=proposal.model_dump(mode='json'),
                decided_by=CLAUDE if item['status'] in ACCEPTED else None)
            db.add(row); db.flush()
            effective(db, user, row)
            record_change(db, user, row, None)
        if any(p['operation'] != 'unchanged' for p in planned):
            reapply(db, user)
    return {'dry_run': not apply, 'articles': len(components), 'components_or_links': sum(c['action'] != 'needs_decision' for c in components),
        'kits': len(document['kits']), 'items': [{k: v for k, v in p.items() if k != 'entry'} for p in planned]}


def review(db, user, changes):
    from .catalog_code_reservation import writer_lease
    writer_lease(db)
    onec_stock.integration_lock(db, user['tenant_id'])
    if len({c.id for c in changes}) != len(changes):
        raise HTTPException(422, 'Повтор решения')
    for change in changes:
        row = db.scalar(select(Decision).where(Decision.tenant_id == user['tenant_id'], Decision.id == change.id).with_for_update())
        if row is None:
            raise HTTPException(404, 'Решение отсутствует в вашей организации')
        if row.version != change.version:
            raise HTTPException(409, 'Решение изменилось; обновите страницу')
        before = state(row)
        if change.proposal is not None:
            proposal = change.proposal
            if row.kind == 'kit' and proposal.sku_id != row.proposal.get('sku_id'):
                raise HTTPException(422, 'Нельзя заменить сам набор; измените его компоненты')
            if proposal.new_code:
                if row.kind != 'article':
                    raise HTTPException(422, 'Новый товар создаётся для артикула фулфилмента')
                sku = create_product(db, user, proposal.new_code, proposal.new_name, proposal.new_is_component)
                proposal = proposal.model_copy(update={'sku_id': sku.id, 'new_code': None, 'new_name': None})
            row.proposal = proposal.model_dump(mode='json')
        if change.action == 'confirm' and not row.proposal.get('sku_id'):
            raise HTTPException(422, 'Выберите товар или создайте компонент')
        row.status = 'confirmed_human' if change.action == 'confirm' else 'rejected'
        row.decided_by, row.version = user['id'], row.version + 1
        effective(db, user, row)
        record_change(db, user, row, before)
    reapply(db, user)


def listing(db, tenant, *, kind='', status='', confidence=''):
    from .replenishment import context
    all_rows = decisions(db, tenant)
    skus = list(db.scalars(select(SKU).where(SKU.tenant_id == tenant).order_by(SKU.name)))
    products = {s.id: s for s in skus}
    snapshot = onec_stock.latest(db, tenant)
    quantities = {}
    if snapshot:
        for item in onec_stock.snapshot_items(db, tenant, snapshot):
            quantities[item['code']] = quantities.get(item['code'], Decimal(0)) + item['quantity']
    # Only free stock: reservations and unusable lots must never inflate assembly.
    evidence = context(db, {'tenant_id': tenant, 'roles': ['buyer'], 'id': 'fulfillment-view'})
    free = {sid: e['own']['free'] for sid, e in evidence.items()}
    items = []
    for row in all_rows:
        if (kind and row.kind != kind) or (status and row.status != status) or (confidence and row.confidence != confidence):
            continue
        p = row.proposal
        parts = p.get('components', [])
        assembly = min((free.get(c['sku_id'], 0)//c['quantity'] for c in parts), default=0) if row.status in ACCEPTED and parts else None
        sku = products.get(p.get('sku_id'))
        items.append({**{k: getattr(row, k) for k in ('id', 'kind', 'code', 'name', 'status', 'confidence', 'explanation', 'source', 'version', 'decided_by', 'proposal')},
            'quantity': str(quantities[row.code]) if snapshot and row.kind == 'article' and row.code in quantities else None,
            'ready': free.get(sku.id) if sku and snapshot and row.kind == 'kit' else None,
            'can_assemble': assembly if snapshot else None,
            'available': free.get(sku.id, 0) + assembly if sku and snapshot and assembly is not None else None})
    return {'items': items, 'pending': sum(r.status == 'pending' for r in all_rows),
        'products': [{'id': s.id, 'code': s.code, 'name': s.name, 'is_component': s.is_component} for s in skus]}


def history(db, tenant, identity):
    if not db.scalar(select(Decision.id).where(Decision.tenant_id == tenant, Decision.id == identity)):
        raise HTTPException(404, 'Решение отсутствует в вашей организации')
    from ..workspace_models import Employee
    from .audit_v2 import who
    people = {e.subject: e.name for e in db.scalars(select(Employee).where(Employee.tenant_id == tenant, Employee.subject.is_not(None)))}
    return {'items': [{'id': a.id, 'actor': a.actor, 'actor_name': who(a.actor, people)[0], 'at': a.created_at, **a.detail} for a in db.scalars(
        select(Audit).where(Audit.tenant_id == tenant, Audit.action == 'fulfillment.decision',
            Audit.detail['decision_id'].as_string() == identity).order_by(Audit.created_at, Audit.id))]}
