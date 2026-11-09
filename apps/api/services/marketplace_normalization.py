"""Preview and guarded replay of saved YM realization facts. Never fetches a provider."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, update, text
from ..connectors.http import ResponseError
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from ..pnl_validation_models import MarketplaceNormalizationRun
from .marketplace_work import digest
from .yandex_market import SALES_NORMALIZER_VERSION, sales_records


def lock_source(db, tenant):
    """Shared with YM captures; the preview scope cannot change while applying."""
    if db.get_bind().dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key,0))'), {'key': 'ym-realization:' + tenant})
    elif db.get_bind().dialect.name == 'sqlite':
        connection = db.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql('BEGIN IMMEDIATE')


def _money(value):
    if value is None:
        return None
    amount = Decimal(value).quantize(Decimal('.01'))
    return '0.00' if amount == 0 else str(amount)


def _projection(fact):
    records = list(sales_records([fact.raw], fact.day, fact.day))
    if len(records) != 1:
        raise ValueError('fact_not_replayable')
    source_id, record, _ = records[0]
    if source_id != fact.source_id:
        raise ValueError('fact_identity_changed')
    sign = -1 if record['kind'] == 'return' else 1
    return {'external_sku': record['sku'], 'day': record['day'], 'category': record['kind'],
            'amount': _money(record['amount'] * sign), 'quantity': record['quantity'] * sign}


def _saved(fact):
    return {'external_sku': fact.external_sku, 'day': str(fact.day), 'category': fact.category,
            'amount': _money(fact.amount), 'quantity': fact.quantity}


def preview(db, tenant, since, until):
    rows = db.scalars(select(Fact).join(Account, (Account.id == Fact.account_id) & (Account.tenant_id == Fact.tenant_id))
        .where(Fact.tenant_id == tenant, Account.provider == 'ym', Fact.kind == 'sales', Fact.day >= since, Fact.day <= until)
        .order_by(Fact.day, Fact.id))
    changes, errors, checked, legacy, basis = [], [], 0, 0, []
    deltas = defaultdict(lambda: Decimal(0))
    for fact in rows:
        checked += 1
        legacy += fact.normalizer_version != SALES_NORMALIZER_VERSION
        basis.append([fact.id, fact.revision, fact.payload_hash, digest(fact.raw), fact.normalizer_version, _saved(fact)])
        # Integrity of the stored vendor evidence is checked before interpreting it.
        if digest(fact.raw) != fact.payload_hash:
            errors.append({'id': fact.id, 'code': 'raw_hash_mismatch'})
            continue
        try:
            expected, old = _projection(fact), _saved(fact)
        except (ValueError, ResponseError, TypeError, KeyError):
            errors.append({'id': fact.id, 'code': 'replay_failed'})
            continue
        mismatch = expected != old
        if mismatch or fact.normalizer_version != SALES_NORMALIZER_VERSION:
            changes.append({'id': fact.id, 'revision': fact.revision, 'raw_hash': fact.payload_hash,
                'raw_fingerprint': digest(fact.raw), 'normalizer_before': fact.normalizer_version,
                'before': old, 'after': expected, 'mismatch': mismatch})
            if mismatch:
                deltas[str(fact.day)[:7]] += Decimal(expected['amount']) - Decimal(old['amount'] or 0)
    summary = {'revision': SALES_NORMALIZER_VERSION, 'checked_rows': checked, 'legacy_rows': legacy,
        'stale_rows': sum(change['mismatch'] for change in changes), 'delta': str(sum(deltas.values(), Decimal(0)).quantize(Decimal('.01'))),
        'months': {month: str(value.quantize(Decimal('.01'))) for month, value in sorted(deltas.items())}, 'errors': errors}
    payload = {'since': str(since), 'until': str(until), 'summary': summary, 'changes': changes, 'basis_hash': digest(basis)}
    return {**payload, 'preview_hash': digest(payload)}


def status(db, tenant, since, until):
    return preview(db, tenant, since, until)['summary']


def apply(db, user, since, until, preview_hash):
    """Caller commits atomically. Any concurrent capture invalidates the whole preview."""
    lock_source(db, user['tenant_id'])
    previous = db.scalar(select(MarketplaceNormalizationRun).where(
        MarketplaceNormalizationRun.tenant_id == user['tenant_id'], MarketplaceNormalizationRun.preview_hash == preview_hash))
    if previous:
        return {'id': previous.id, 'summary': previous.summary, 'replayed': True}
    result = preview(db, user['tenant_id'], since, until)
    if result['preview_hash'] != preview_hash:
        raise HTTPException(409, 'Факты изменились после предпросмотра; выполните проверку повторно')
    if result['summary']['errors']:
        raise HTTPException(422, 'Не удалось проверить исходники всех строк; пересчёт не применён')
    for change in result['changes']:
        expected = {**change['after'], 'day': date.fromisoformat(change['after']['day']), 'amount': Decimal(change['after']['amount'])}
        changed = db.execute(update(Fact).where(Fact.id == change['id'], Fact.tenant_id == user['tenant_id'],
            Fact.revision == change['revision'], Fact.payload_hash == change['raw_hash'],
            Fact.normalizer_version == change['normalizer_before'], Fact.amount == (Decimal(change['before']['amount']) if change['before']['amount'] is not None else None),
            Fact.quantity == change['before']['quantity'], Fact.category == change['before']['category'],
            Fact.day == date.fromisoformat(change['before']['day']), Fact.external_sku == change['before']['external_sku'])
            .values(**expected, normalizer_version=SALES_NORMALIZER_VERSION,
                    revision=Fact.revision + int(change['mismatch'])), execution_options={'synchronize_session': False})
        if changed.rowcount != 1:
            raise HTTPException(409, 'Параллельная загрузка изменила факты; пересчёт отменён')
    run = MarketplaceNormalizationRun(tenant_id=user['tenant_id'], preview_hash=preview_hash, normalizer=SALES_NORMALIZER_VERSION,
        actor=user['id'], changes=result['changes'], summary=result['summary'])
    db.add(run)
    db.flush()
    return {'id': run.id, 'summary': run.summary, 'replayed': False}
