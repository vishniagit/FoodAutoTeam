"""Shared lock for cash, accruals and dated costs, serialized with month closing."""
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select

from ..pnl_models import PnlMonth


def assert_month_open(db, tenant, *periods, through_future=False):
    from .cash_ledger import ledger_lock
    ledger_lock(db, tenant)
    months = {date.fromisoformat(str(value)[:10]).replace(day=1) for value in periods if value}
    if not months:
        return
    query = select(PnlMonth.month).where(PnlMonth.tenant_id == tenant, PnlMonth.status == 'closed')
    query = query.where(PnlMonth.month >= min(months)) if through_future else query.where(PnlMonth.month.in_(months))
    closed = db.scalar(query.order_by(PnlMonth.month).limit(1).with_for_update())
    if closed:
        raise HTTPException(409, f'Месяц {closed:%Y-%m} закрыт. Руководителю нужно открыть корректировку P&L с причиной')


def assert_entry_open(db, tenant, row):
    from .cash_splits import parts
    assert_month_open(db, tenant, row.period, row.day, *(p['period'] for p in parts(row)))


def assert_request_open(db, tenant, allocations):
    assert_month_open(db, tenant, *((item['month'] if isinstance(item, dict) else item.month) + '-01' for item in allocations))
