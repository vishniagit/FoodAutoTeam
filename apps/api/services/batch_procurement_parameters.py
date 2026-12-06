"""Preview and atomically save partial changes using the purchasing sources."""
from collections import defaultdict
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..models import SKU
from ..supplier_sku_models import SKUProcurementParameter as Parameter
from ..security import permissions
from ..workspace_models import Supplier
from . import procurement_conditions as conditions, sku_procurement_parameters as storage
from .audit import log
from .supplier_selection import registration_numbers

MAX_ITEMS = 1000
PATCH_FIELDS = ('supplier_id', 'lead_days', 'moq', 'pack_units')
LABELS = {'supplier_id': 'Поставщик', 'lead_days': 'Срок поставки, дней',
          'moq': 'Минимальная партия', 'pack_units': 'Кратность'}


def missing_products(db, user, day=None):
    skus = list(db.scalars(storage.products(db, user).where(SKU.is_component.is_(False)).order_by(SKU.name, SKU.id)))
    if not skus:
        return []
    source = conditions.Context(db, user['tenant_id'], day)
    return [sku for sku in skus if not primary_basis(source, sku.id)]


def primary_basis(source, identity):
    supplier = source.primary(identity)
    basis = source.resolve(identity, supplier) if supplier else None
    return basis if basis and basis['ready'] else None


def defaults(supplier):
    if supplier and supplier.lead_days is not None and 0 <= supplier.lead_days <= 730 and all(
        value is not None and 1 <= value <= 10_000_000 for value in (supplier.moq, supplier.pack_size)
    ):
        return {'lead_days': supplier.lead_days, 'moq': supplier.moq, 'pack_units': supplier.pack_size}
    return {}


def physical_values(row):
    data = {field: getattr(row, field, None) for field in storage.FIELDS}
    production, delivery = data['production_days'], data['delivery_days']
    return {**data, 'lead_days': production + delivery if production is not None and delivery is not None else None}


class Workspace:
    def __init__(self, db, user, *, lock=False, identities=None):
        self.db, self.user = db, user
        tenant = user['tenant_id']
        query = storage.products(db, user)
        if lock:
            conditions.lock_writes(db)
            if identities is not None:
                query = query.where(SKU.id.in_(identities))
            query = query.with_for_update()
        ordered = query.order_by(SKU.id).limit(MAX_ITEMS + 1)
        self.products = {sku.id: sku for sku in db.scalars(ordered)}
        if len(self.products) > MAX_ITEMS:
            raise HTTPException(422, 'За один раз можно обработать до 1000 товаров')
        query = select(Supplier).where(Supplier.tenant_id == tenant).order_by(Supplier.id)
        if lock:
            query = query.with_for_update(read=True)
        suppliers = list(db.scalars(query))
        self.supplier_names = {s.id: s.name for s in suppliers}
        self.suppliers = {s.id: s for s in suppliers if s.status != 'blocked'}
        self.source = conditions.Context(db, tenant)
        # Context loads only the fields used for order calculations.
        self.rows = {row.sku_id: row for row in db.scalars(select(Parameter).where(
            Parameter.tenant_id == tenant, Parameter.sku_id.in_(self.products)))}

    def status(self, sku):
        row = self.rows.get(sku.id)
        primary = self.source.primary(sku.id)
        supplier_id = primary or (row.supplier_id if row else None)
        supplier = self.suppliers.get(supplier_id)
        basis = self.source.resolve(sku.id, supplier.id) if supplier else None
        ready = bool(primary and basis and basis['ready'])
        reason = None if ready else (
            basis['reason'] if basis and basis['reason'] else
            'Проверьте основного поставщика в разделе «Условия по товарам»' if supplier else
            'Укажите действующего поставщика и условия, чтобы рассчитать количество к заказу'
        )
        return row, supplier, basis, ready, reason

    def listing(self):
        items = []
        for sku in sorted(self.products.values(), key=lambda s: (s.name, s.id)):
            row, supplier, basis, ready, reason = self.status(sku)
            saved = storage.present(row) if row else {}
            items.append(dict(sku_id=sku.id, code=sku.code, name=sku.name, ean=sku.ean, category=sku.category,
                version=row.version if row else 0, supplier_id=supplier.id if supplier else None,
                supplier_name=supplier.name if supplier else None, lead_days=basis['lead_days'] if basis else None,
                moq=basis['moq'] if basis else None, pack_units=basis['pack_size'] if basis else None,
                missing=not ready and not sku.is_component, reason=reason, effective_on=saved.get('effective_on'), saved=saved))
        rights = permissions(self.user)
        return dict(items=items, today=self.source.day, can_write='suppliers.write' in rights,
            can_bulk_write='procurement.write' in rights,
            suppliers=[dict(id=s.id, name=s.name, has_defaults=bool(defaults(s)))
                       for s in sorted(self.suppliers.values(), key=lambda s: (s.name, s.id))])

    def plan(self, sku, patch, origin):
        row, supplier, basis, _, _ = self.status(sku)
        before = physical_values(row)
        current = {'supplier_id': supplier.id if supplier else before['supplier_id'],
                   **{key: basis[key if key != 'pack_units' else 'pack_size'] if basis else None
                      for key in PATCH_FIELDS[1:]}}
        after = {key: before[key] for key in storage.FIELDS}
        effective_patch = {key: value for key, value in patch.items() if value != before[key]}
        after.update({key: value for key, value in effective_patch.items() if key != 'lead_days'})
        if 'lead_days' in effective_patch:
            total = effective_patch['lead_days']
            anchor = before['production_days']
            if anchor is None and before['delivery_days'] is not None:
                anchor = total - before['delivery_days']
            production = min(365, total, max(total - 365, anchor or 0))
            after.update(production_days=production, delivery_days=total - production)
        changes = [dict(field=key, before=self.display(key, before[key] if before[key] is not None else current[key]),
                        after=self.display(key, value)) for key, value in effective_patch.items()]
        if changes and after['supplier_id'] is None and supplier:
            after['supplier_id'] = supplier.id
        if changes and not (after['source_ref'] or '').strip():
            after.update(source_ref=origin, effective_on=after['effective_on'] or self.source.day)
        target = self.suppliers.get(after['supplier_id'])
        target_basis = self.source.resolve(sku.id, target.id) if target else None
        binding = next((s for s in target_basis['sources'] if s['kind'] == 'supplier_sku'), None) if target_basis else None
        warning = None
        primary = self.source.primary(sku.id)
        different_primary = (primary and target and primary != target.id and (sku.id, primary) in self.source.bindings)
        new_terms = {'lead_days': self.total(after), 'moq': after['moq'], 'pack_size': after['pack_units']}
        conflicting_terms = binding and (binding['state'] != 'current' or any(
            binding['values'][key] is not None and value is not None and binding['values'][key] != value
            for key, value in new_terms.items()))
        if changes and (different_primary or conflicting_terms):
            warning = 'После сохранения проверьте отдельные условия по товару: они могут мешать расчёту заказа'
        if changes and after['effective_on'] > self.source.day:
            warning = 'Параметры вступят в силу с указанной в карточке даты'
        token = conditions.digest(dict(sku=sku.version, code=sku.code, barcode=sku.ean,
            version=row.version if row else 0, before=before, patch=patch, after=after, origin=origin,
            basis=basis, target=target_basis, changes=changes, warning=warning,
            supplier_defaults=defaults(target) if origin == 'Условия поставщика' else None))
        return Plan(sku, row, after, changes, warning, token)

    def display(self, field, value):
        if field != 'supplier_id' or value is None:
            return value
        return self.supplier_names.get(value, 'Поставщик недоступен')

    @staticmethod
    def total(values):
        production, delivery = values['production_days'], values['delivery_days']
        return production + delivery if production is not None and delivery is not None else None

    def edits(self, intent):
        if intent.mode == 'selected':
            patch = intent.patch.model_dump(exclude_none=True)
            edits = [(self.products.get(item.sku_id), item) for item in intent.items]
            stale = [sku.code if sku else None for sku, item in edits if sku is None or self.version(sku.id) != item.version]
            if stale:
                conflict(stale)
            if 'supplier_id' in patch and patch['supplier_id'] not in self.suppliers:
                raise HTTPException(422, 'Поставщик недоступен. Выберите действующего поставщика')
            return [self.plan(sku, patch, 'Массовая правка параметров закупки') for sku, _ in edits]

        terms = defaults(self.suppliers.get(intent.supplier_id))
        if not terms:
            raise HTTPException(422, 'Заполните срок поставки, минимальную партию и кратность в карточке поставщика')
        plans = []
        for sku in self.products.values():
            row, supplier, basis, ready, _ = self.status(sku)
            if sku.is_component or ready or not supplier or supplier.id != intent.supplier_id:
                continue
            saved = physical_values(row)
            patch = {}
            for key, value in terms.items():
                source_key = key if key != 'pack_units' else 'pack_size'
                if saved[key] is not None or basis[source_key] is not None or source_key in basis['conflicts']:
                    continue
                if key == 'lead_days' and any(part is not None and not 0 <= value - part <= 365
                                              for part in (saved['production_days'], saved['delivery_days'])):
                    continue
                patch[key] = value
            if patch:
                patch['supplier_id'] = supplier.id
                plans.append(self.plan(sku, patch, 'Условия поставщика'))
        return plans

    def version(self, identity):
        row = self.rows.get(identity)
        return row.version if row else 0

    def supplier_lookup(self):
        matches = defaultdict(set)
        for supplier in self.suppliers.values():
            matches[supplier.name.strip().casefold()].add(supplier.id)
        for identity, registration in registration_numbers(self.db, self.user['tenant_id'], self.suppliers).items():
            if len(registration) in (10, 12) and registration.isascii() and registration.isdigit():
                matches[registration].add(identity)
        return matches


@dataclass
class Plan:
    sku: SKU
    row: Parameter | None
    after: dict
    changes: list
    warning: str | None
    fingerprint: str

    def display(self):
        return dict(sku_id=self.sku.id, code=self.sku.code, name=self.sku.name,
                    changes=self.changes, warning=self.warning)

    def expected(self):
        return dict(sku_id=self.sku.id, code=self.sku.code, fingerprint=self.fingerprint)


def preview(plans):
    changed = [plan for plan in plans if plan.changes]
    return dict(changed=len(changed), rows=[plan.display() for plan in changed], expected=[plan.expected() for plan in plans],
                overwritten=sum(any(change['before'] is not None and change['before'] != change['after'] for change in p.changes)
                                for p in changed))


def conflict(codes):
    products = list(dict.fromkeys(code for code in codes if code))
    message = 'Параметры изменились. Обновите список и повторите предпросмотр.'
    if not products or None in codes:
        message += ' Один или несколько товаров больше недоступны.'
    raise HTTPException(409, {'message': message, 'products': products})


def check_preview(plans, expected):
    previous = {row.sku_id: row for row in expected}
    if len(previous) != len(expected):
        raise HTTPException(422, 'Товар повторяется в предпросмотре')
    stale = []
    for plan in plans:
        row = previous.pop(plan.sku.id, None)
        if row is None or row.fingerprint != plan.fingerprint:
            stale.append(plan.sku.code)
    stale.extend(row.code for row in previous.values())
    if stale:
        conflict(stale)


def persist(db, user, plans, origin):
    items = []
    try:
        for plan in sorted(plans, key=lambda p: p.sku.id):
            if plan.changes:
                saved = storage.store(db, user, plan.sku.id, plan.row, plan.row.version if plan.row else 0, plan.after)
                items.append(saved)
        if items:
            log(db, user, 'procurement.parameters_changed', dict(items=items, source=origin,
                changes=[plan.display() for plan in plans if plan.changes]))
        db.commit()
    except (HTTPException, IntegrityError):
        db.rollback()
        conflict([plan.sku.code for plan in plans if plan.changes])
    return dict(changed=len(items), items=items)
