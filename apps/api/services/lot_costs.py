from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from fastapi import HTTPException
from sqlalchemy import select
from ..models import SKU
from ..workspace_models import PurchaseOrder, Receipt, Supplier

CENT = Decimal('0.01')
MAX_MONEY = Decimal('9999999999999999.99')


def lot_basis(db, tenant, receipt_id, lock=False):
    # Match receiving/writeoff lock order: purchase order then receipt when needed.
    initial = db.scalar(select(Receipt).where(Receipt.tenant_id == tenant, Receipt.id == receipt_id))
    if not initial: raise HTTPException(404, 'Партия не найдена')
    order_query = select(PurchaseOrder).where(PurchaseOrder.tenant_id == tenant, PurchaseOrder.id == initial.order_id)
    receipt_query = select(Receipt).where(Receipt.tenant_id == tenant, Receipt.id == receipt_id)
    if lock:
        order_query = order_query.with_for_update().execution_options(populate_existing=True)
        receipt_query = receipt_query.with_for_update().execution_options(populate_existing=True)
    order = db.scalar(order_query)
    receipt = db.scalar(receipt_query)
    if not order or receipt.order_id != order.id: raise HTTPException(404, 'Заказ партии не найден')
    sku = db.scalar(select(SKU).where(SKU.tenant_id == tenant, SKU.id == order.sku_id))
    supplier = db.scalar(select(Supplier).where(Supplier.tenant_id == tenant, Supplier.id == order.supplier_id))
    if not sku or not supplier: raise HTTPException(404, 'Товар или поставщик партии не найден')
    if receipt.received <= 0 or receipt.defective < 0 or receipt.defective > receipt.received or order.unit_cost < 0:
        raise HTTPException(422, 'Некорректная база партии: нужно положительное количество и допустимый брак/цена')
    return receipt, order, {'receipt_id': receipt.id, 'receipt_version': receipt.version, 'lot': receipt.lot,
        'order_id': order.id, 'order_version': order.version, 'sku_id': sku.id, 'sku_code': sku.code,
        'sku_name': sku.name, 'supplier_id': supplier.id, 'supplier_name': supplier.name,
        'received': receipt.received, 'defective': receipt.defective, 'unit_purchase_cost': str(order.unit_cost),
        'currency': 'RUB', 'allocation_basis': 'good_units'}


def calculate(basis, charges):
    quantity = basis['received'] - basis.get('defective', 0)
    if quantity <= 0: raise HTTPException(422, 'Нельзя распределить стоимость на нулевое количество')
    unit_purchase = Decimal(basis['unit_purchase_cost'])
    amounts = [Decimal(c['amount']) for c in charges]
    if not unit_purchase.is_finite() or unit_purchase < 0 or any(not a.is_finite() or a < 0 for a in amounts):
        raise HTTPException(422, 'Суммы должны быть конечными и неотрицательными')
    purchase_cost = unit_purchase * basis['received']
    extra = sum(amounts, Decimal(0))
    total = (purchase_cost + extra).quantize(CENT, rounding=ROUND_HALF_UP)
    if total < 0 or total > MAX_MONEY: raise HTTPException(422, 'Итоговая стоимость вне допустимого денежного диапазона')
    rounded_unit = (total / quantity).quantize(CENT, rounding=ROUND_HALF_UP)
    floor_unit = (total / quantity).quantize(CENT, rounding=ROUND_DOWN)
    units_plus_cent = int((total - floor_unit * quantity) / CENT)
    return {'purchase_cost': str(purchase_cost.quantize(CENT)), 'additional_cost': str(extra.quantize(CENT)),
        'total_cost': str(total), 'unit_cost': str((total/quantity).quantize(Decimal('.000001'),rounding=ROUND_HALF_UP)), 'unit_cost_rounded': str(rounded_unit),
        'rounding_residual': str(total - rounded_unit * quantity),
        'allocation': {'unit_cost_floor': str(floor_unit), 'units_at_floor': quantity - units_plus_cent,
            'unit_cost_plus_cent': str(floor_unit + CENT), 'units_at_plus_cent': units_plus_cent},
        'quantity': quantity, 'basis': 'good_units', 'currency': 'RUB'}


def assert_versions(basis, receipt_version, order_version):
    if basis['receipt_version'] != receipt_version or basis['order_version'] != order_version:
        raise HTTPException(409, 'Партия или заказ изменились; обновите базу себестоимости')


def basis_current(db, tenant, row):
    try:
        _, _, current = lot_basis(db, tenant, row.receipt_id)
        keys = ('receipt_id','receipt_version','order_id','order_version','sku_id','supplier_id','received','defective','unit_purchase_cost')
        return all(current[k] == row.basis[k] for k in keys)
    except (HTTPException, KeyError): return False
