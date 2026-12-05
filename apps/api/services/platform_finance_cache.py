"""Finance-specific watermarks; snapshot/auth/prefs audit does not evict money reads."""
from .platform_ops_cache import cached
from sqlalchemy import func, select
from ..models import SKU
from ..calculation_models import ProductCostVersion
from ..opex_models import CashAccount
from ..payout_reconciliation_models import ExpectedPayout, BankReceipt, PayoutReconciliationEvent

AUDIT_PREFIXES = ('cash.', 'cash_ledger.', 'opex.', 'pnl.', 'finance.', 'payout.', 'payout_',
                  'expense.', 'expense_request.', 'marketplace.', 'wb_finance.',
                  'calculation.', 'product_cost.', 'catalog.', 'lot_cost.', 'order_payment.')


def finance_cached(db, user, name, compute, *filters):
    # Import/cost updates also invalidate reads if their writer bypasses audit.
    models=(SKU,ProductCostVersion)
    if 'payout' in name:models+=(ExpectedPayout,BankReceipt,PayoutReconciliationEvent)
    if name == 'platform-payouts': models += (CashAccount,)
    mark = tuple(db.execute(select(*(
        select(func.max(model.updated_at if hasattr(model, 'updated_at') else model.created_at))
        .where(model.tenant_id == user['tenant_id']).scalar_subquery()
        for model in models))).one())
    return cached(db, user, name, compute, mark, *filters, audit_prefixes=AUDIT_PREFIXES)
