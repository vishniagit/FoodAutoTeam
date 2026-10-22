"""Exact period totals shared by the journal and the finance overview."""
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import func, select
from ..opex_models import OpexEntry

CENT = Decimal('.01')


def money(value):
    return format(Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP), '.2f')


def period_filter(tenant, since, until):
    return (OpexEntry.tenant_id == tenant, OpexEntry.deleted_at.is_(None),
            OpexEntry.kind == 'opex', OpexEntry.direction == 'out',
            OpexEntry.planned.is_(False), OpexEntry.review.is_(False),
            OpexEntry.day >= since, OpexEntry.day <= until)


def totals(db, tenant, since, until):
    count, total = db.execute(select(func.count(OpexEntry.id), func.sum(OpexEntry.amount))
                              .where(*period_filter(tenant, since, until))).one()
    return int(count), Decimal(money(total))


def entry_dict(row):
    return {**{key: getattr(row, key) for key in ('id', 'category', 'note', 'version', 'created_by')},
            'day': row.day.isoformat(), 'amount': money(row.amount),
            **{key: getattr(row, key).isoformat() if getattr(row, key) else None
               for key in ('created_at', 'updated_at', 'deleted_at')}}
