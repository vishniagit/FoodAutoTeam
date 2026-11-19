from ..security import effective_roles
from datetime import date, datetime
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from ..models import SKU
from ..workspace_models import Idea, DesignProject, ContentCard, PurchaseOrder
from ..contract_models import SupplierContract
from ..packaging_models import PackagingLabel
from ..change_models import PriceChange, AdvertisingChange
from ..expense_models import ExpenseRequest
from ..committee_launch_models import LaunchOverage
from ..security import permissions

SPECS = {
    'launch_budget_overage': (LaunchOverage, 'committee', 'Перерасход запуска',
                              ('plan_id', 'estimate_version', 'fingerprint', 'amount', 'details')),
    'expense_request':(ExpenseRequest,'finance','Расход',('title','counterparty','amount','currency','pnl_code','allocations','payment_schedule','source_note','documents','is_payroll','correction_of','terms_version')),
    'price_change': (PriceChange,'sales','Цена',('title','sku_id','system','before','after','source_snapshot','limits_snapshot','baseline_amount','amount','change_pct','source_note','status','rollback_of')),
    'advertising_change': (AdvertisingChange,'sales','Рекламный бюджет',('title','sku_id','system','campaign','before','after','source_snapshot','limits_snapshot','baseline_amount','amount','change_pct','source_note','status','rollback_of')),
    'packaging_label': (PackagingLabel, 'design', 'Упаковка', ('sku_id','title','width_mm','height_mm','source_snapshot','svg','status')),
    'sku': (SKU, 'catalog', 'Товар', ('code','name','category','brand','ean','channels','price','cost')),
    'idea': (Idea, 'ideas', 'Идея', ('title','concept','price','cost','fees_pct','min_margin_pct','components','status','reason')),
    'design_project': (DesignProject, 'design', 'Дизайн', ('sku_id','preset_id','source_asset_id','result_asset_id','title','brief','settings','status')),
    'content_card': (ContentCard, 'content', 'Контент', ('sku_id','channel','title','description','facts','status')),
    'contract': (SupplierContract, 'suppliers', 'Договор', ('supplier_id','reference','title','terms','source_text','deviations','status','reason','signed_reference','signed_on')),
    'purchase_order': (PurchaseOrder, 'procurement', 'Заказ поставщику', ('supplier_id','sku_id','quantity','unit_cost','expected_on','status','note','conditions_basis')),
}

def can_read(kind, user):
    return kind == 'proposal' or kind in SPECS and SPECS[kind][1] + '.read' in permissions(user)

def can_create(kind, user):
    if kind == 'launch_budget_overage':
        return False  # Requests are opened from the versioned launch budget only.
    permission = 'procurement.order.write' if kind == 'purchase_order' else SPECS[kind][1] + '.write'
    return permission in permissions(user)

def object_row(db, kind, identity, tenant, lock=False):
    spec = SPECS.get(kind)
    if not spec: return None
    query = select(spec[0]).where(spec[0].tenant_id == tenant, spec[0].id == identity)
    if lock: query = query.with_for_update().execution_options(populate_existing=True)
    return db.scalar(query)

def snapshot(kind, row):
    def value(v):
        if isinstance(v, (Decimal,date,datetime)): return str(v)
        return v
    return {key:value(getattr(row,key)) for key in SPECS[kind][3]}

def current(db, approval, row=None):
    if approval.object_type == 'proposal': return True
    row = row or object_row(db,approval.object_type,approval.object_id,approval.tenant_id)
    if not row: return False
    if approval.object_type == 'launch_budget_overage':
        from .committee_launch import overage_current
        if not overage_current(db, row): return False
    if approval.object_type in {'price_change','advertising_change'}:
        from .change_reviews import current as change_current
        if not change_current(db,row):return False
    if approval.object_type == 'packaging_label':
        from .packaging import current as source_current
        if not source_current(db,row):return False
    # SKU activation changes status without changing its product data/version.
    return object_version(approval.object_type,row) == approval.object_version and snapshot(approval.object_type,row) == approval.snapshot


def object_version(kind,row):return row.terms_version if kind=='expense_request' else row.version

def visible_snapshot(approval, user, db=None):
    if approval.object_type=='expense_request':
        from .expense_requests import can_read_approval
        if not can_read_approval(db,user,approval):return {'restricted':True}
    result = dict(approval.snapshot)
    if approval.object_type == 'price_change':
        from .change_reviews import visible_price_sources
        result = visible_price_sources(result,user)
    if approval.object_type == 'sku' and not permissions(user) & {'finance.read','catalog.write'}: result.pop('cost',None)
    if approval.object_type == 'purchase_order' and 'finance.read' not in permissions(user) and 'buyer' not in effective_roles(user): result.pop('unit_cost',None)
    return result

def check_create(db, kind, identity, version, user):
    if not can_create(kind,user): raise HTTPException(403,'Нет права создавать согласование этого объекта')
    row=object_row(db,kind,identity,user['tenant_id'],lock=True)
    if not row: raise HTTPException(404,'Объект не найден')
    if object_version(kind,row) != version: raise HTTPException(409,'Объект изменился. Обновите карточку')
    if kind=='expense_request' and row.is_payroll:
        from .cash_ledger import payroll_required
        payroll_required(db,user)
    if kind in {'price_change','advertising_change'}:
        from .change_reviews import require_current
        require_current(db,row)
    if kind == 'packaging_label':
        from .packaging import source
        current_source=source(db,user['tenant_id'],row.sku_id,lock=True)
        if row.source_snapshot!=current_source:raise HTTPException(409,'Источник макета изменился. Пересоберите макет')
        if not current_source['food']['technical_complete']:raise HTTPException(422,'Заполните и подтвердите технические сведения перед согласованием упаковки')
    if kind == 'content_card':
        from .content_quality import require_ready
        require_ready(db,user['tenant_id'],row)
    if getattr(row,'status',None) in {'archived','cancelled','signed'}: raise HTTPException(422,'Завершённый объект нельзя отправить на согласование')
    return row
