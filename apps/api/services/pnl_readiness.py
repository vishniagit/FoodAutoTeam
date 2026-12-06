"""Separate calculation coverage, human decisions, reconciliation and closing.

A successful internal sum check does not prove that a bank statement or an
accountant's final report agrees with the portal. Reading this view never
confirms an amount or creates a monthly form.
"""
from datetime import date, timedelta
from sqlalchemy import func, select
from ..opex_models import CashImport, OpexEntry
from .cash_ledger import workbook_imports


def bank_cutoff(db, tenant, as_of):
    latest = db.scalar(workbook_imports(tenant).where(CashImport.applied.is_(True))
                       .order_by(CashImport.created_at.desc(), CashImport.id.desc()).limit(1))
    days = []
    if latest:
        for item in latest.snapshot.get('operations', []):
            if item.get('planned') or not item.get('paid_on'):
                continue
            try:
                day = date.fromisoformat(item['paid_on'])
            except (TypeError, ValueError):
                continue
            if day <= as_of:
                days.append(day)
    ledger_day = db.scalar(select(func.max(OpexEntry.day)).where(OpexEntry.tenant_id == tenant,
        OpexEntry.deleted_at.is_(None), OpexEntry.planned.is_(False), OpexEntry.day <= as_of))
    return {'last_imported_at': str(latest.created_at) if latest else None,
            'statement_last_operation_on': str(max(days)) if days else None,
            'ledger_last_operation_on': str(ledger_day) if ledger_day else None,
            # No existing field certifies that a bank supplied *every* operation
            # through a given day. A dated row cannot serve as that certificate.
            'verified_through': None}


def build(db, user, result, auto=None):
    """JSON-safe readiness for a live report or a historical frozen snapshot."""
    as_of = date.fromisoformat(result['as_of'])
    start, end = date.fromisoformat(result['since']), date.fromisoformat(result['until'])
    period_state = 'future' if start > as_of else 'open' if end >= as_of else 'ended'
    expected = min(end, as_of - timedelta(days=1))
    expected = expected if expected >= start else None
    rows = result['rows']
    calculated = sum(bool(row['complete']) for row in rows)
    manual = [row for row in rows if row.get('custom') or row['manual']['mode'] != 'auto']
    verified = sum(bool(row.get('custom', {}).get('verified', row['manual']['verified']))
                   and not row.get('manual_stale') for row in manual)
    saved = bool(result.get('id') or result.get('version'))
    frozen = result['status'] == 'closed'
    coverage = (auto or {}).get('source_coverage', [])
    normalization = (auto or {}).get('normalization')
    stale = bool(normalization and (normalization.get('stale_rows') or normalization.get('errors')))

    source_state = 'complete' if coverage and all(item['state'] == 'complete' for item in coverage) else (
        'current_partial' if coverage and period_state == 'open' and all(item['state'] in ('complete', 'current_partial') for item in coverage)
        else 'delayed' if coverage else 'missing')
    if frozen and auto is None:
        source_state = 'snapshot'
    if stale:
        source_state = 'stale_normalization'
    source_labels = {'complete': 'Период источников загружен', 'current_partial': 'Текущий месяц: загрузка по графику',
        'delayed': 'В загрузках есть пропуски', 'missing': 'Источники не подключены',
        'snapshot': 'Основание закрытого среза', 'stale_normalization': 'Нужен пересчёт сохранённых исходников'}
    source_description = ('Полнота загрузок площадок; себестоимость, расходы и документы проверяются отдельно.'
        if not stale else 'Часть сохранённых строк отличается от текущих правил разбора. Внутренняя сверка сумм этого не обнаруживает.')

    review_state = 'unsaved' if not saved else 'needs_review' if calculated < len(rows) or verified < len(manual) else 'ready'
    review_label = 'Форма ещё не сохранена' if not saved else 'Есть непроверенные данные' if review_state == 'needs_review' else 'Проверки заполнения пройдены'
    internal = (auto or {}).get('revenue_reconciled')
    internal_state = 'failed' if stale or internal is False else 'passed' if internal is True else 'not_recorded'
    reconciliation = {'state': 'failed_internal' if internal_state == 'failed' else 'pending_external',
        'label': 'Ошибка внутренней сверки' if internal_state == 'failed' else 'Внешняя сверка ожидается',
        'description': 'Контроль сумм внутри портала не заменяет сверку с итоговым документом бухгалтера и банковскими расчётами.',
        'internal': {'state': internal_state, 'label': {'failed': 'Не сошлось или устарело основание',
            'passed': 'Внутренние суммы сходятся', 'not_recorded': 'Проверка не записана в срезе'}[internal_state]},
        'external': {'state': 'not_provided', 'label': 'Итоговый внешний документ не предоставлен'}}
    closure_state = 'closed' if frozen else 'ready' if result['can_close'] else 'blocked'
    actions = []
    if stale:
        actions.append({'key': 'normalization', 'title': 'Проверить пересчёт исходников площадок', 'href': '/finance/pnl/readiness?month=' + result['month'] + '#pnl-normalization'})
    if source_state in ('missing', 'delayed'):
        actions.append({'key': 'sources', 'title': 'Проверить загрузки площадок', 'href': '/tools/marketplace-sources'})
    if not frozen:
        for blocker in result['blockers']:
            if blocker['key'] == 'calendar' or any(action['key'] == blocker['key'] for action in actions):
                continue
            actions.append({'key': blocker['key'], 'title': blocker['title'],
                            'href': blocker.get('href') or '/finance/pnl/manual?month=' + result['month'] + '#pnl-settings'})
        if not saved:
            actions.append({'key': 'save', 'title': 'Проверить и сохранить форму месяца', 'href': '/finance/pnl/manual?month=' + result['month']})
    conclusion = ('Месяц закрыт; суммы зафиксированы. Статус внешней сверки указан отдельно.' if frozen else
        'Предварительный отчёт текущего месяца.' if period_state == 'open' else
        'Расчёт готов к закрытию; внешняя сверка ещё ожидается.' if result['can_close'] else
        'Предварительный расчёт: заполнение месяца не завершено.')
    return {'version': 1, 'conclusion': conclusion,
        'period': {'state': period_state, 'as_of': str(as_of), 'expected_through': str(expected) if expected else None},
        'sources': {'state': source_state, 'label': source_labels[source_state], 'description': source_description,
            'items': coverage, 'normalization': normalization},
        'review': {'state': review_state, 'label': review_label, 'saved': saved,
            'calculated_rows': calculated, 'total_rows': len(rows), 'manual_rows': len(manual), 'verified_manual_rows': verified,
            'description': f'Расчёт полон по {calculated} из {len(rows)} статей. Ручной ввод проверен: {verified} из {len(manual)}. Автозаполнение не означает ручного подтверждения.'},
        'reconciliation': reconciliation,
        'closure': {'state': closure_state, 'label': {'closed': 'Закрыт', 'ready': 'Готов к закрытию', 'blocked': 'Не готов к закрытию'}[closure_state],
            'description': 'Закрытие фиксирует управленческий срез и не означает внешней бухгалтерской сверки.',
            'can_close': result['can_close'], 'blockers_count': len(result['blockers'])},
        'bank': bank_cutoff(db, user['tenant_id'], as_of) if not frozen else {
            'last_imported_at': None, 'statement_last_operation_on': None, 'ledger_last_operation_on': None, 'verified_through': None},
        'actions': actions}
