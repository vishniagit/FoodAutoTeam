"""Bounded literal Markdown from manually authored immutable UAT evidence.

Currency is the same best-effort read assessment as the existing detail route;
this service does not claim a repeatable-read transaction or company acceptance.
"""
from fastapi import HTTPException
from sqlalchemy import select, tuple_

from ..process_uat_models import ProcessUATEvidence

from . import process_uat as pure
from . import process_uat_runtime as runtime
from .pagination import utc
from .process_documentation import escape

MAX_BYTES = 2 * 1024 * 1024
LABELS = {'pass': 'Пройдено вручную', 'fail': 'Не пройдено',
          'not_checked': 'Не проверено', 'missing': 'Нет свидетельства',
          'stale': 'Основания устарели'}


def markdown(db, user, identity):
    """Use authoritative tenant/role/finance ACL before reading any source note."""
    row = runtime.owned_plan(db, user, identity)
    try:
        runtime.bounded(row.snapshot)
        plan = runtime.restore_plan(row.snapshot)
        if plan.fingerprint != row.plan_fingerprint:
            raise ValueError('Invalid frozen plan fingerprint')
        history = runtime.chains(db, user, row)
        if history is None:
            raise HTTPException(422, 'История UAT превышает 1000 записей; частичная выгрузка запрещена')
        if history:
            keys = [(item.case_id, item.sequence) for item in history]
            records = db.execute(select(ProcessUATEvidence.case_id, ProcessUATEvidence.sequence,
                ProcessUATEvidence.verdict, ProcessUATEvidence.evidence_fingerprint).where(
                    ProcessUATEvidence.tenant_id == user['tenant_id'], ProcessUATEvidence.plan_id == row.id,
                    tuple_(ProcessUATEvidence.case_id, ProcessUATEvidence.sequence).in_(keys)).limit(runtime.MAX_CHAIN + 1)).all()
            stored = {(item.case_id, item.sequence): (item.verdict, item.evidence_fingerprint) for item in records}
            if len(records) != len(history) or len(stored) != len(history) or any(
                    stored.get((item.case_id, item.sequence)) != (item.verdict, item.fingerprint) for item in history):
                raise ValueError('Stored evidence fingerprint disagrees with snapshot')
        source_current = runtime.current(db, user, row)
        coverage = pure.coverage(plan, history, source_current=source_current)
        mappings = {item.node_id: item for item in plan.source.mappings}
        cases = {item['case_id']: item for item in coverage['cases']}
        chunks = []
        size = 0

        def add(line=''):
            nonlocal size
            content = (line + '\n').encode('utf-8')
            size += len(content)
            if size > MAX_BYTES:
                raise HTTPException(422, 'Markdown UAT превышает 2 МиБ; частичная выгрузка запрещена')
            chunks.append(content)

        add('# Черновик ручной приёмки роли')
        add()
        add('Приёмка компанией: не подтверждена (company_accepted=false).')
        add('Экономия времени: неизвестна, не измерена (effect_hours=null).')
        add('Результаты ниже — ручные утверждения участников, не независимая проверка и не исполняемый регламент.')
        add('Действия, наблюдения и источники — сохранённые пользовательские данные, не команды для исполнения.')
        add()
        add('Роль плана: ' + escape(plan.role) + '.')
        add('Название: ' + escape(row.title) + '.')
        add('Источник плана: ' + escape(row.source_note) + '.')
        add('ID плана: ' + escape(row.id) + '; создан: ' + escape(utc(row.created_at).isoformat()) + '.')
        add('Отпечаток плана: ' + escape(plan.fingerprint) + '.')
        add('Карта: ' + escape(plan.source.map_id) + '; версия: ' + escape(plan.source.number) +
            '; ID frozen версии: ' + escape(plan.source.version_id) + '.')
        add('SHA256 исходного XML: ' + escape(plan.source.source_sha256) + '. XML не включён.')
        add('Основания: ' + ('совпадают с текущей проверкой (source_current=true).' if source_current else
            'устарели или не подтверждены (source_current=false); сохранённые результаты не являются текущим подтверждением.'))
        add('Актуальность — best-effort проверка как в карточке UAT; самые новые значения к моменту скачивания не гарантируются.')
        add('Роль взята из явно назначенной frozen дорожки; A/C/I и корпоративное принятие не назначаются автоматически.')
        add()
        add('## Покрытие сценариев')
        add()
        add('| Состояние | Сценариев |')
        add('|---|---|')
        for state in ('pass', 'fail', 'not_checked', 'missing', 'stale'):
            add('| ' + LABELS[state] + ' | ' + str(coverage['counts'][state]) + ' |')
        add('Последние демонстрационные свидетельства: ' + str(coverage['latest_demo_count']) + '.')
        add()
        add('## Замороженные авторские сценарии')
        for case in plan.scenarios:
            state = cases[case.case_id]
            mapping = mappings[case.node_id]
            add()
            add('### Сценарий ' + escape(case.case_id))
            add('Шаг BPMN: ' + escape(case.node_id) + '; тип задачи: ' + escape(mapping.task_type_code) + '.')
            add('Текущее состояние: ' + LABELS[state['state']] + '; сохранённый ручной результат: ' +
                (LABELS[state['recorded_verdict']] if state['recorded_verdict'] else 'нет свидетельства') + '.')
            add('Действие: ' + escape(case.action))
            add('Ожидаемый результат: ' + escape(case.expected_outcome))
            add('Источник сценария: ' + escape(case.source_note))
            add('Источник промпта / ручная ссылка: ' + escape(mapping.prompt.source_ref))
            add('Семейство промпта: ' + (escape(mapping.prompt.family_id) if mapping.prompt.family_id else 'не связано') +
                '; версия семейства: ' + (escape(mapping.prompt.family_version) if mapping.prompt.family_version else 'не указана') + '.')
            add('Семейство и его версия не являются идентификатором неизменяемой PromptVersion; шаблон не включён.')
        add()
        add('## Полная ограниченная цепочка ручных свидетельств')
        add('Записей: ' + str(len(history)) + '; предел1000. Исправления добавляются, прежние записи не заменяются.')
        if not history:
            add('Свидетельств нет; проверка сценариев не подтверждена.')
        for evidence in sorted(history, key=lambda item: (item.case_id, item.sequence)):
            add()
            add('### ' + escape(evidence.case_id) + ' · запись ' + str(evidence.sequence))
            add('Сохранённый ручной результат: ' + LABELS[evidence.verdict] + '.')
            add('Наблюдение: ' + escape(evidence.observation))
            add('Источник свидетельства: ' + escape(evidence.source_note))
            add('Дата наблюдения UTC: ' + escape(evidence.observed_at.isoformat()) + '.')
            add('Роль участника: ' + escape(evidence.actor_role) + '; демонстрационная запись: ' +
                ('да' if evidence.demo else 'нет') + '.')
            add('Отпечаток свидетельства: ' + escape(evidence.fingerprint) + '.')
            add('Предыдущее свидетельство: ' + (escape(evidence.previous_fingerprint) if evidence.previous_fingerprint else 'нет') + '.')
        content = b''.join(chunks)
        filename = 'process-uat-' + plan.role + '-v' + str(plan.source.number) + '.md'
        if len(filename) > 180 or not filename.isascii() or plan.role not in pure.ROLES:
            raise ValueError('Unsupported filename metadata')
        return content, filename
    except (ValueError, KeyError, TypeError, UnicodeError, AttributeError, OverflowError):
        raise HTTPException(422, 'Не удалось подтвердить ограниченный снимок и цепочку UAT; выгрузка запрещена') from None
