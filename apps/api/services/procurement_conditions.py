"""One dated, SKU-specific source of purchasing constraints.

Supplier defaults are hints until a person records them for the SKU. Missing
values remain missing; two contradictory current statements require review.
This module never changes a source or the status of an existing order.
"""
from datetime import date
from hashlib import sha256
import json
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import load_only
from ..models import SKU
from ..workspace_models import Supplier
from ..supplier_sku_models import SupplierSKUCondition as Binding, SKUProcurementParameter as Parameter
from . import supplier_sku_conditions as conditions
from .marketplace_reports import today

FIELDS = ('lead_days', 'moq', 'pack_size')
LABELS = {'lead_days': 'срок поставки', 'moq': 'минимальный заказ', 'pack_size': 'кратность упаковки'}


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str).encode()).hexdigest()


def binding_state(db, tenant, binding, sku, supplier, day, lock=False):
    if not supplier or supplier.status == 'blocked': return 'blocked'
    if binding.state != 'active': return 'suspended'
    if binding.effective_on > day: return 'future'
    if binding.sku_version != sku.version or binding.supplier_version != supplier.version: return 'stale'
    if not binding.source_ref.strip(): return 'unconfirmed'
    try:
        if lock and binding.reference_kind:
            conditions.reference(db, {'tenant_id': tenant}, binding.reference_kind, binding.reference_id, binding.supplier_id, binding.sku_id, lock=True)
        conditions.latest(db, {'tenant_id': tenant}, binding)
        if not conditions.current(db, {'tenant_id': tenant}, binding): return 'stale'
    except HTTPException as error:
        if lock and error.status_code == 409: raise
        return 'invalid'
    return 'current'


def merge(sku, supplier, sources, day):
    """Pure source merge, also used to test exclusions and conflicting statements."""
    values, conflicts, field_sources = {}, [], {}
    for field in FIELDS:
        assertions = [(s['kind'], s['values'].get(field)) for s in sources if s['state'] == 'current' and s['values'].get(field) is not None]
        choices = {value for _, value in assertions}
        if len(choices) > 1: conflicts.append(field)
        values[field] = next(iter(choices)) if len(choices) == 1 else None
        field_sources[field] = [kind for kind, _ in assertions]
    missing = [field for field in FIELDS if values[field] is None and field not in conflicts]
    source_issues = [s['state'] for s in sources if s['state'] != 'current']
    state = 'blocked' if supplier.status == 'blocked' or sku.status in ('paused', 'archived') else 'conflict' if conflicts else 'review' if source_issues else 'incomplete' if missing else 'ready'
    if state == 'blocked': reason = 'Поставщик заблокирован или товар в архиве'
    elif conflicts: reason = 'Сверьте противоречащие условия: ' + ', '.join(LABELS[f] for f in conflicts)
    elif source_issues: reason = 'Обновите основания условий: есть устаревший, будущий, приостановленный или неподтверждённый источник'
    elif missing: reason = 'Подтвердите условия товара: ' + ', '.join(LABELS[f] for f in missing)
    else: reason = None
    basis = {'sku_id': sku.id, 'supplier_id': supplier.id, 'sku_version': sku.version, 'supplier_version': supplier.version,
             **values, 'state': state, 'missing': missing, 'conflicts': conflicts, 'source_issues': source_issues, 'sources': sources, 'field_sources': field_sources}
    return {**basis, 'fingerprint': digest(basis), 'as_of': str(day), 'ready': state == 'ready', 'reason': reason,
            'settings_href': '/supply/parameters?sku=' + sku.id,
            'assignment_href': '/supply/sourcing?sku=' + sku.id,
            'external_verified': False}


class Context:
    """Request-local source view; no process-global cache can outlive a write."""
    def __init__(self, db, tenant, day=None, lock=False):
        self.db, self.tenant, self.day, self.lock = db, tenant, day or today(), lock
        self.skus = {s.id: s for s in db.scalars(select(SKU).options(load_only(SKU.id,SKU.version,SKU.status,raiseload=True)).where(SKU.tenant_id == tenant))}
        self.suppliers = {s.id: s for s in db.scalars(select(Supplier).options(load_only(Supplier.id,Supplier.version,Supplier.status,raiseload=True)).where(Supplier.tenant_id == tenant))}
        self.bindings = {(b.sku_id, b.supplier_id): b for b in db.scalars(select(Binding).where(Binding.tenant_id == tenant))}
        self.parameters = {p.sku_id: p for p in db.scalars(select(Parameter).options(load_only(*(getattr(Parameter,key) for key in ('id','sku_id','supplier_id','version','production_days','delivery_days','moq','pack_units','safety_days','shelf_life_days','source_ref','effective_on')),raiseload=True)).where(Parameter.tenant_id == tenant))}
        self._states, self._resolved = {}, {}

    def binding_state(self, binding):
        if binding.id not in self._states:
            sku = self.skus.get(binding.sku_id)
            self._states[binding.id] = binding_state(self.db, self.tenant, binding, sku, self.suppliers.get(binding.supplier_id), self.day, self.lock) if sku else 'missing'
        return self._states[binding.id]

    def resolve(self, sku_id, supplier_id):
        pair = (sku_id, supplier_id)
        if pair in self._resolved: return self._resolved[pair]
        sku, supplier = self.skus.get(sku_id), self.suppliers.get(supplier_id)
        if not sku or not supplier: raise HTTPException(404, 'Товар или поставщик недоступен')
        sources = []
        binding = self.bindings.get(pair)
        if binding:
            sources.append({'kind': 'supplier_sku', 'id': binding.id, 'version': binding.version, 'state': self.binding_state(binding),
                'effective_on': str(binding.effective_on), 'source_ref': binding.source_ref, 'head_hash': binding.head_hash,
                'values': {'lead_days': binding.lead_days, 'moq': binding.moq, 'pack_size': binding.pack_units}})
        parameter = self.parameters.get(sku_id)
        if parameter and parameter.supplier_id == supplier_id:
            sources.append({'kind': 'sku_parameters', 'id': parameter.id, 'version': parameter.version,
                'state': 'future' if parameter.effective_on > self.day else 'current' if parameter.source_ref.strip() else 'unconfirmed',
                'effective_on': str(parameter.effective_on), 'source_ref': parameter.source_ref,
                'values': {'lead_days': parameter.production_days + parameter.delivery_days if parameter.production_days is not None and parameter.delivery_days is not None else None,
                           'moq': parameter.moq, 'pack_size': parameter.pack_units}})
        result = merge(sku, supplier, sources, self.day)
        self._resolved[pair] = result
        return result

    def primary(self, sku_id):
        candidates = {b.supplier_id for b in self.bindings.values() if b.sku_id == sku_id and b.assignment == 'primary' and self.binding_state(b) == 'current'}
        parameter = self.parameters.get(sku_id)
        if parameter and parameter.supplier_id in self.suppliers and parameter.effective_on <= self.day and parameter.source_ref.strip() and self.suppliers[parameter.supplier_id].status != 'blocked':
            candidates.add(parameter.supplier_id)
        if len(candidates) != 1: return None
        identity = next(iter(candidates))
        # Disagreement between explicit sources must not silently choose a primary.
        if self.resolve(sku_id, identity)['state'] in {'conflict', 'blocked', 'review'}: return None
        return identity


def lock_writes(db):
    if db.get_bind().dialect.name == 'sqlite':
        from .catalog_code_reservation import writer_lease
        writer_lease(db)


def locked(db, tenant, sku_id, supplier_id, day=None):
    """Serialize with both source writers before capturing or accepting terms."""
    lock_writes(db)
    sku = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.id == sku_id).with_for_update().execution_options(populate_existing=True))
    if sku is None: raise HTTPException(404, 'Товар недоступен')
    supplier = conditions.source_lock(db, select(Supplier).where(Supplier.tenant_id == tenant, Supplier.id == supplier_id).execution_options(populate_existing=True)).scalar_one_or_none()
    if supplier is None: raise HTTPException(404, 'Поставщик недоступен')
    view = Context(db, tenant, day, lock=True)
    return view.resolve(sku_id, supplier_id)


def validate_quantity(basis, quantity, require_complete=False):
    if basis['state'] == 'blocked': raise HTTPException(422, basis['reason'])
    if require_complete and not basis['ready']: raise HTTPException(422, basis['reason'])
    moq, pack = basis['moq'], basis['pack_size']
    if moq is not None and quantity < moq or pack is not None and quantity % pack:
        raise HTTPException(422, 'Количество не соответствует подтверждённым MOQ или кратности упаковки товара')


def check_expected(basis, expected):
    if expected is not None and expected != basis['fingerprint']:
        raise HTTPException(409, 'Условия закупки изменились; обновите основания, сохранив введённые значения')


def approval_state(order, current):
    saved = order.conditions_basis or {}
    trial = bool(saved.get('pp3_trial_sample_id'))
    if current['state'] == 'blocked' or (not trial and not current['ready']):
        return current['reason']
    if saved.get('fingerprint') != current['fingerprint']:
        return 'Основания закупки изменились или не подтверждены; проверьте и обновите основания заказа'
    if trial:
        return None  # trial quantity is checked against the sample request
    try: validate_quantity(current, order.quantity, require_complete=True)
    except HTTPException as error: return error.detail
    return None
