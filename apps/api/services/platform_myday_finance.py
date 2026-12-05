"""Finance counters over the ledger, source previews and P&L books."""
from datetime import timedelta
from urllib.parse import urlencode

from sqlalchemy import and_, func, select

from ..finance_source_models import FinancialLinkedSource as Source, FinancialSourceRun as Run
from ..opex_models import OpexEntry
from ..pnl_models import PnlMonth
from ..security import effective_roles
from . import cash_ledger, costs_v2, expense_suggestions, money_v2, pnl_management


def due_month(db, user, day):
    """The latest elapsed Moscow month is due once there is accounting activity."""
    last = day.replace(day=1) - timedelta(days=1)
    first = last.replace(day=1)
    tenant = user['tenant_id']
    status = db.scalar(select(PnlMonth.status).where(PnlMonth.tenant_id == tenant, PnlMonth.month == first))
    if status == 'closed':
        return None
    if status:
        return first.strftime('%Y-%m')
    cash = cash_ledger.visible_query(db, user).where(
        func.coalesce(OpexEntry.period, OpexEntry.day).between(first, last), OpexEntry.planned.is_(False))
    if db.scalar(select(cash.exists())) or money_v2.has_accounting_activity(db, tenant, first, last):
        return first.strftime('%Y-%m')
    return None


def source_review(db, user):
    """Count stored rows from the same previews that «Импорт и источники» opens."""
    tenant = user['tenant_id']
    runs = db.execute(select(Run.id, Run.summary).join(Source, and_(
        Run.id == Source.latest_run_id, Run.source_id == Source.id, Run.tenant_id == Source.tenant_id,
    )).where(Source.tenant_id == tenant, func.coalesce(Source.configuration['profile'].as_string(),
                                                      'team_finance_v1') == 'team_finance_v1')).all()
    counts = {
        identity: (summary.get('invalid') or 0) + (summary.get('conflicts') or 0)
        for identity, summary in runs
    }
    active = [identity for identity, count in counts.items() if count]
    params = {'tab': 'expenses', 'expenseTab': 'imports'}
    if len(active) == 1:
        params['run'] = active[0]
    return sum(counts.values()), '/finance?' + urlencode(params)


def pending_inputs(db, user, day):
    period = func.coalesce(OpexEntry.period, OpexEntry.day)
    expenses = cash_ledger.visible_query(db, user).where(
        OpexEntry.direction == 'out', OpexEntry.planned.is_(False), expense_suggestions.needs_review(),
    ).with_only_columns(func.count(OpexEntry.id), func.max(period))
    total, last = db.execute(expenses).one()
    if total:
        yield 'expense_review', total, f'/finance?tab=expenses&expenseTab=review&months={last:%Y-%m}'
    if cash_ledger.can_payroll(db, user):
        total, href = source_review(db, user)
        yield 'source_review', total, href
    if costs_v2.can_edit(user):
        yield 'missing_costs', costs_v2.missing_count(db, user), '/finance?tab=costs'
    if 'head' in effective_roles(user) and pnl_management.can_transition(user):
        month = due_month(db, user, day)
        if month:
            yield 'month_close', 1, f'/finance?tab=close&months={month}'
