"""P20 purchasing workspace: adapters around the core, with unchanged role gates."""
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...models import Approval, SKU
from ...workspace_models import Supplier, Receipt, PurchaseOrder
from ...security import actor, db_session, permissions, require
from ...services import platform_procurement as service, purchase_orders_v2, procurement_conditions, supplier_directory
from ...services.operations import owned
from ...domains import supply as core, approvals as approval_api, contracts as contract_api, workspace_v2 as planning_api
from ...domains import receipt_evidence as evidence_api, attachments as attachment_api, discovery as discovery_api
from ...services.discovery_contracts import ProfileInput
from .ops_common import private_response, whole_assortment
from . import procurement_schemas as s

router = APIRouter(prefix='/supply/procurement', tags=['platform-procurement'],
    dependencies=[Depends(private_response), Depends(whole_assortment)])


def encoded(value):
    return jsonable_encoder(value)


@router.get('/workspace', response_model=s.Data)
@router.get('/options', response_model=s.Data)
def workspace(user=Depends(require('procurement.read')), db=Depends(db_session)):
    data = purchase_orders_v2.listing(db, user)
    rights = permissions(user)
    data['can'].update(supplier_read='suppliers.read' in rights, supplier_write='suppliers.write' in rights,
                       approvals_create='approvals.create' in rights)
    # The batch contract checks both source versions, retaining the old screen's CAS.
    if data['can']['create']:
        sku_versions = dict(db.execute(select(SKU.id, SKU.version).where(SKU.tenant_id == user['tenant_id'])).all())
        supplier_versions = dict(db.execute(select(Supplier.id, Supplier.version).where(Supplier.tenant_id == user['tenant_id'])).all())
        for item in data.get('products', []): item['version'] = sku_versions[item['id']]
        for item in data.get('suppliers', []): item['version'] = supplier_versions[item['id']]
    return encoded(data)


@router.get('/suppliers', response_model=s.Data)
def suppliers(user=Depends(require('suppliers.read')), db=Depends(db_session)):
    rows = list(db.scalars(select(Supplier).where(Supplier.tenant_id == user['tenant_id']).order_by(Supplier.name).limit(500)))
    return encoded({'items': [{**item, **service.profile(db, user, item['id'])}
        for item in supplier_directory.present(db, user, rows)], 'can_write': 'suppliers.write' in permissions(user), 'limit': 500})


@router.post('/suppliers', response_model=s.Data, status_code=201)
def create_supplier(body: s.SupplierCreate, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    return encoded(service.save_supplier(db, user, body))


@router.get('/suppliers/{identity}', response_model=s.Data)
def supplier(identity: str, user=Depends(require('suppliers.read')), db=Depends(db_session)):
    return encoded(service.supplier_detail(db, user, identity))


@router.put('/suppliers/{identity}', response_model=s.Data)
def edit_supplier(identity: str, body: s.SupplierEdit, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    return encoded(service.save_supplier(db, user, body, identity))


@router.patch('/suppliers/{identity}', response_model=s.Data)
@router.patch('/suppliers/{identity}/status', response_model=s.Data)
def supplier_status(identity: str, body: core.SupplierStatus, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    return encoded(core.supplier_status(identity, body, user, db))


@router.get('/suppliers/{identity}/profile', response_model=s.Data)
def supplier_profile(identity: str, user=Depends(require('suppliers.read')), db=Depends(db_session)):
    return encoded(discovery_api.profile(identity, user, db))


@router.put('/suppliers/{identity}/profile', response_model=s.Data)
def save_profile(identity: str, body: ProfileInput, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    return encoded(discovery_api.profile_save(identity, body, user, db))


@router.post('/supplier-quotes', response_model=s.Data, status_code=201)
def create_quote(body: core.QuoteInput, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    return encoded(core.quote_create(body, user, db))


@router.get('/suppliers/{identity}/rfq', response_model=s.Data)
def supplier_rfq(identity: str, sku_id: str = Query(min_length=1, max_length=100),
                 user=Depends(require('suppliers.read')), db=Depends(db_session)):
    return encoded(core.rfq(identity, sku_id, user, db))


@router.get('/order-conditions', response_model=s.Data)
def conditions(sku_id: str = Query(min_length=1, max_length=100), supplier_id: str = Query(min_length=1, max_length=100),
               user=Depends(require('procurement.read')), db=Depends(db_session)):
    value = procurement_conditions.Context(db, user['tenant_id']).resolve(sku_id, supplier_id)
    open_orders = [{'id': o.id, 'quantity': o.quantity, 'status': o.status, 'expected_on': str(o.expected_on)} for o in db.scalars(select(PurchaseOrder).where(PurchaseOrder.tenant_id == user['tenant_id'], PurchaseOrder.sku_id == sku_id, PurchaseOrder.status.in_(['draft', 'approved', 'in_transit'])))]
    return encoded({**value, 'open_orders': open_orders})


@router.post('/orders', response_model=s.Data, status_code=201)
def create_order(body: core.OrderInput, user=Depends(require('procurement.order.write')), db=Depends(db_session)):
    return encoded(core.order_create(body, user, db))


@router.post('/orders/preview', response_model=s.Data)
def preview_orders(body: planning_api.OrderBatch, user=Depends(require('procurement.order.write')), db=Depends(db_session)):
    return encoded(planning_api.order_preview(body, user, db))


@router.post('/orders/batch', response_model=s.Data, status_code=201)
def batch_orders(body: planning_api.OrderBatch, user=Depends(require('procurement.order.write')), db=Depends(db_session)):
    return encoded(planning_api.create_orders(body, user, db))


@router.get('/orders/{identity}', response_model=s.Data)
def order(identity: str, user=Depends(require('procurement.read')), db=Depends(db_session)):
    return encoded(service.order_detail(db, user, identity))


@router.patch('/orders/{identity}', response_model=s.Data)
def order_action(identity: str, body: core.OrderAction, user=Depends(require('procurement.write')), db=Depends(db_session)):
    return encoded(core.order_action(identity, body, user, db))


@router.post('/orders/{identity}/receipt', response_model=s.Data, status_code=201)
def receive(identity: str, body: core.ReceiptInput, user=Depends(require('procurement.write')), db=Depends(db_session)):
    return encoded(core.receive(identity, body, user, db))


@router.get('/receipts', response_model=s.Data)
def receipts(user=Depends(require('procurement.read')), db=Depends(db_session)):
    return encoded(service.receipt_listing(db, user))


@router.post('/orders/{identity}/export', response_model=s.ProcurementExport)
def export_order(identity: str, user=Depends(require('procurement.read')), db=Depends(db_session)):
    return service.order_export(db, user, identity).json()


@router.get('/orders/{identity}/print', response_class=Response)
def print_order(identity: str, user=Depends(require('procurement.read')), db=Depends(db_session)):
    return Response(service.order_print(db, user, identity), media_type='text/html',
        headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                 'Content-Security-Policy': "default-src 'none'; sandbox"})


@router.get('/orders/{identity}/approvals', response_model=s.Data)
def order_approvals(identity: str, user=Depends(require('procurement.read')), db=Depends(db_session)):
    owned(db, core.PurchaseOrder, identity, user['tenant_id'])
    records = db.scalars(select(Approval).where(Approval.tenant_id == user['tenant_id'],
        Approval.object_type == 'purchase_order', Approval.object_id == identity).order_by(Approval.created_at.desc()).limit(100)).all()
    return encoded({'items': [approval_api.approval_dict(row, user, db) for row in records if approval_api.is_visible(row, user, db)],
                    'templates': approval_api.templates(user, db), 'can_create': 'approvals.create' in permissions(user)})


@router.post('/orders/{identity}/approvals', response_model=s.Data, status_code=201,
             dependencies=[Depends(require('procurement.read'))])
def request_approval(identity: str, body: approval_api.NewApproval, user=Depends(require('approvals.create')), db=Depends(db_session)):
    if 'procurement.read' not in permissions(user): raise HTTPException(403, 'Недостаточно прав')
    if body.object_type != 'purchase_order' or body.object_id != identity:
        raise HTTPException(422, 'Согласование должно относиться к выбранному заказу')
    return encoded(approval_api.create_approval(body, user, db))


@router.post('/approvals/{identity}/decision', response_model=s.Data)
def approval_decision(identity: str, body: approval_api.DecisionInput, user=Depends(require('approvals.decide')), db=Depends(db_session)):
    row = db.scalar(select(Approval).where(Approval.id == identity, Approval.tenant_id == user['tenant_id'], Approval.object_type == 'purchase_order'))
    if row is None: raise HTTPException(404, 'Согласование заказа не найдено')
    return encoded(approval_api.decide(identity, body, user, db))


@router.post('/contracts', response_model=s.Data, status_code=201)
def create_contract(body: contract_api.ContractInput, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    return encoded(contract_api.create(body, user, db))


@router.put('/contracts/{identity}', response_model=s.Data)
def edit_contract(identity: str, body: contract_api.ContractEdit, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    return encoded(contract_api.edit(identity, body, user, db))


@router.post('/contracts/{identity}/decision', response_model=s.Data)
def contract_decision(identity: str, body: contract_api.Decision, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    return encoded(contract_api.decide(identity, body, user, db))


@router.get('/receipts/{identity}/evidence', response_model=s.Data)
def receipt_evidence(identity: str, response: Response, user=Depends(require('procurement.read')), db=Depends(db_session)):
    return encoded(evidence_api.read(identity, response, user, db))


@router.post('/receipts/{identity}/evidence', response_model=s.Data, status_code=201)
def record_evidence(identity: str, body: evidence_api.Record, response: Response,
                    user=Depends(require('procurement.write')), db=Depends(db_session)):
    return encoded(evidence_api.record(identity, body, response, user, db))


@router.get('/receipts/{identity}/photos/{attachment_id}/download', response_class=Response)
def download_photo(identity: str, attachment_id: str, user=Depends(require('procurement.read')), db=Depends(db_session)):
    return evidence_api.download(identity, attachment_id, user, db)


@router.get('/receipts/{identity}/attachments', response_model=s.Data)
def receipt_attachments(identity: str, response: Response, user=Depends(require('procurement.read')), db=Depends(db_session)):
    return encoded(service.receipt_documents(db, user, identity))


@router.post('/receipts/{identity}/attachments', response_model=s.Data, status_code=201)
def upload_receipt_attachment(identity: str, body: attachment_api.Upload, response: Response,
                              user=Depends(require('procurement.write')), db=Depends(db_session)):
    return encoded(service.upload_receipt_document(db, user, identity, body, response))


@router.get('/attachments/{identity}/download', response_class=Response)
def download_attachment(identity: str, user=Depends(actor), db=Depends(db_session)):
    from ...attachment_models import Attachment
    row = db.scalar(select(Attachment).where(Attachment.id == identity, Attachment.tenant_id == user['tenant_id']))
    if row is not None and row.object_type == 'receipt':
        if 'procurement.read' not in permissions(user): raise HTTPException(403, 'Недостаточно прав')
        return evidence_api.download(row.object_id, identity, user, db)
    # Contracts retain the existing mechanism's parent-specific read rights.
    return attachment_api.download(identity, False, user, db)
