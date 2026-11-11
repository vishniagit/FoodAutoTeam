"""Concurrent terms capture uses the same SKU lock as both source writers."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from apps.api.main import seed
from apps.api.models import SKU
from apps.api.workspace_models import Supplier, PurchaseOrder
from apps.api.supplier_sku_models import SKUProcurementParameter
from apps.api.services.procurement_conditions import Context, locked, approval_state
from apps.api.services.marketplace_reports import today
from procurement_fixtures import register
from test_postgres import postgres  # noqa: F401


def test_source_writers_wait_for_capture_and_changed_basis_cannot_approve(postgres):
    with Session(postgres) as db:
        seed(db)
        sku = db.scalar(select(SKU).where(SKU.tenant_id == 'demo'))
        supplier = Supplier(tenant_id='demo', name='Synthetic locked conditions', country='RU', language='ru', lead_days=999, moq=999, pack_size=999)
        db.add(supplier); db.flush()
        register(db,'demo',sku.id,supplier.id,lead=4,moq=100,pack=12)
        db.flush()
        basis = Context(db,'demo').resolve(sku.id,supplier.id)
        row = PurchaseOrder(tenant_id='demo',sku_id=sku.id,supplier_id=supplier.id,quantity=108,unit_cost=7,
            expected_on=today()+timedelta(days=5),conditions_basis=basis)
        db.add(row);db.commit()
        identity, product, vendor = row.id, sku.id, supplier.id
    def source_writer():
        try:
            with postgres.begin() as connection:
                connection.execute(text("SET LOCAL lock_timeout = '150ms'"))
                # Both registered parameter and pair writers serialize on SKU.
                connection.execute(text('UPDATE skus SET version=version WHERE id=:id'), {'id': product})
        except DBAPIError as error:
            return getattr(error.orig,'sqlstate',None) == '55P03'
        return False
    with Session(postgres) as capture:
        assert locked(capture,'demo',product,vendor)['ready']
        with ThreadPoolExecutor(max_workers=1) as pool:assert pool.submit(source_writer).result(timeout=5)
        capture.rollback()
    with Session(postgres) as db:
        db.execute(select(SKU).where(SKU.id == product).with_for_update())
        parameter = db.scalar(select(SKUProcurementParameter).where(SKUProcurementParameter.sku_id == product))
        parameter.version += 1; parameter.moq = 200
        db.commit()
    with Session(postgres) as db:
        order = db.get(PurchaseOrder,identity)
        current = locked(db,'demo',product,vendor)
        assert current['fingerprint'] != order.conditions_basis['fingerprint']
        assert 'изменились' in approval_state(order,current)
        assert order.status == 'draft' and order.quantity == 108
