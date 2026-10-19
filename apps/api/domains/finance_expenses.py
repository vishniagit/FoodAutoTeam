"""Own expenses of the brand for the «Расходы» screen.

Marketplace deductions come from /v2/finance/overview; this read model adds
what the owner loads by hand: ledger lines by article for the period, the
loaded reports and the saved allocation rules. Amounts keep the ledger sign
(expenses negative) and nothing is guessed: an article the ledger does not know
is returned as is and counted as unallocated.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select
from ..finance_mapping_models import FinanceMappingPolicy as Policy
from ..security import db_session, require
from ..services import workspace_v2 as read
from ..workspace_models import FinanceLine, ImportBatch
from .finance import ARTICLES

router = APIRouter(prefix='/v2/finance/expenses', tags=['workspace-v2'])
LABELS = {**ARTICLES, 'cost': 'Себестоимость'}
# Articles that are money spent, in the order the screen shows them; revenue lines are not expenses.
EXPENSE_ARTICLES = ('commission', 'logistics', 'storage', 'ads', 'penalty', 'cost', 'other', 'compensation', 'returns')
IMPORT_LIMIT = 50


def stream_scope(stream):
    """'finance:WB:main' -> ('WB', 'main'); the demo bootstrap stream has no account."""
    parts = stream.split(':', 2)
    return (parts[1] if len(parts) > 1 else '', parts[2] if len(parts) > 2 else '')


@router.get('')
def expenses(since: date | None = None, until: date | None = None, user=Depends(require('finance.read')), db=Depends(db_session)):
    tenant = user['tenant_id']
    start, end = read.period(since, until)
    sums, unknown = defaultdict(lambda: Decimal(0)), defaultdict(lambda: Decimal(0))
    for article, amount in db.execute(select(FinanceLine.article, func.sum(FinanceLine.amount)).where(
            FinanceLine.tenant_id == tenant, FinanceLine.day >= start, FinanceLine.day <= end, FinanceLine.article != 'revenue').group_by(FinanceLine.article)):
        (sums if article in LABELS else unknown)[article] += Decimal(str(amount or 0))
    articles = [{'key': key, 'label': LABELS[key], 'amount': str(sums[key])} for key in EXPENSE_ARTICLES if key in sums]
    articles += [{'key': key, 'label': key, 'amount': str(value), 'unknown': True} for key, value in sorted(unknown.items())]
    total = sum((Decimal(a['amount']) for a in articles), Decimal(0))

    # Gross movements must be counted before netting articles: a reversal may
    # cancel a debit in the same article without making the debit disappear.
    period_filter = (FinanceLine.tenant_id == tenant, FinanceLine.day >= start,
                     FinanceLine.day <= end, FinanceLine.article != 'revenue')
    debits, credits, count, period_unmatched = db.execute(select(
        func.coalesce(func.sum(case((FinanceLine.amount < 0, -FinanceLine.amount), else_=0)), 0),
        func.coalesce(func.sum(case((FinanceLine.amount > 0, FinanceLine.amount), else_=0)), 0),
        func.count(FinanceLine.id),
        func.coalesce(func.sum(case((FinanceLine.article.not_in(list(LABELS)), 1), else_=0)), 0),
    ).where(*period_filter)).one()

    unmatched = {batch: count for batch, count in db.execute(select(FinanceLine.batch_id, func.count(FinanceLine.id)).where(
        FinanceLine.tenant_id == tenant, FinanceLine.article.not_in(list(LABELS))).group_by(FinanceLine.batch_id))}
    imports = []
    for batch in db.scalars(select(ImportBatch).where(ImportBatch.tenant_id == tenant, ImportBatch.stream.like('finance:%')).order_by(ImportBatch.updated_at.desc(), ImportBatch.id).limit(IMPORT_LIMIT)):
        channel, account = stream_scope(batch.stream)
        imports.append({'id': batch.id, 'source': batch.source_key, 'channel': channel, 'account': account, 'revision': batch.revision,
                        'rows': batch.row_count, 'unmatched': unmatched.get(batch.id, 0), 'updated_at': batch.updated_at})
    policies = [{'id': p.id, 'channel': p.channel, 'account': p.account, 'version': p.version, 'rules': len(p.rules or []), 'note': p.source_note, 'updated_at': p.updated_at}
                for p in db.scalars(select(Policy).where(Policy.tenant_id == tenant).order_by(Policy.updated_at.desc(), Policy.id).limit(IMPORT_LIMIT))]
    return {'since': str(start), 'until': str(end), 'total': str(total), 'articles': articles,
            'summary': {'debits': str(debits), 'credits': str(credits), 'net_expense': str(Decimal(str(debits)) - Decimal(str(credits))),
                        'operations': count, 'unmatched': int(period_unmatched)},
            'unmatched': sum(unmatched.values()), 'imports': imports, 'policies': policies}
