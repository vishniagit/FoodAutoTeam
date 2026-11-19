"""One separation-of-duties rule for approval and P7 decision writers."""
from fastapi import HTTPException
from sqlalchemy import select
from ..approval_policy_models import ApprovalPolicy
from .audit import log

DEFAULT_KINDS = ('price_change', 'expense_request', 'purchase_order')


def forbidden(db, tenant, kind):
    if kind == 'launch_budget_overage':
        return True
    query = select(ApprovalPolicy).where(ApprovalPolicy.tenant_id == tenant, ApprovalPolicy.object_type == kind)
    if 'projection-request' not in db.info:  # read-only projections («Мой день») may not lock
        query = query.with_for_update()
    row = db.scalar(query.execution_options(populate_existing=True))
    return row.forbid_self_decision if row else kind in DEFAULT_KINDS


def check(db, user, kind, author, reason='', identity=None):
    if author != user['id']:
        return
    if forbidden(db, user['tenant_id'], kind):
        raise HTTPException(403, 'Автор не может принять решение. Нужен другой согласующий')
    if not reason.strip():
        raise HTTPException(422, 'Укажите причину решения по собственному объекту')
    log(db, user, 'decision.self_exception', {'object_type': kind, 'id': identity, 'reason': reason.strip()})
