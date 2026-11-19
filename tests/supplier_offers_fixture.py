"""Synthetic PP1 shortlist and IR23 input shared by PP2's local checks."""
from uuid import uuid4

from apps.api.ai_job_models import AIJob, IdeaResearchRun
from apps.api.discovery_models import DiscoveryCandidate, DiscoverySearch
from apps.api.services.idea_market_research import MarketReport, totals
from apps.api.supplier_research_models import SupplierResearchBrief, SupplierResearchRun, SupplierResearchShortlist
from apps.api.workspace_models import Idea

PACKING = 'Дой-пак 300 г'
DELIVERY = 'Склад Владимир'
FACTORIES = ('Ягодная фабрика', 'Мармеладная мануфактура')


def seed(db, tenant, prefix):
    identity = lambda suffix: f'{prefix}-{suffix}'
    idea = Idea(id=identity('idea'), tenant_id=tenant, title='Пектиновый мармелад',
                concept='Пилот серии дой-пак 300 г', category='Мармелад', status='committee',
                price=300, cost=110, fees_pct=25, min_margin_pct=30, components={})
    inputs = MarketReport.model_validate({
        'summary': 'Оценка тестовой серии по цене реализации и производственным статьям.',
        'market': {'summary': 'Тестовый рынок мармелада.'},
        'recommendation': {'price_rub': 300, 'reason': 'Расчётная цена пилотной серии'},
        'economics': {'lines': [
            dict(kind=kind, label=label, basis='our_data', **amount)
            for kind, label, amount in (
                ('raw', 'Сырьё', {'amount_rub': 80}),
                ('production', 'Производство', {'amount_rub': 20}),
                ('packaging', 'Упаковка', {'amount_rub': 10}),
                ('logistics', 'Логистика', {'amount_rub': 8}),
                ('fulfillment', 'Фулфилмент', {'amount_rub': 5}),
                ('ads', 'Реклама', {'amount_rub': 7}),
                ('commission', 'Комиссия', {'percent_of_price': 25}),
            )
        ]},
        'verdict': {'decision': 'check', 'reason': 'Проверить производственные условия у поставщика.'},
    }).model_dump(mode='json')
    inputs['totals'] = totals(inputs)
    report = IdeaResearchRun(id=identity('ir23'), tenant_id=tenant, idea_id=idea.id, idea_version=1,
        job_id=identity('ir23-job'), requested_by='fixture', status='done', finance=True, report=inputs)
    db.add_all([idea, report])
    db.flush()
    brief = SupplierResearchBrief(id=identity('brief'), tenant_id=tenant, idea_id=idea.id, idea_version=1,
        revision=1, market_research_ref=report.id, created_by='fixture', confirmed_by='fixture', status='confirmed',
        public_search_brief={'product': idea.title, 'format': PACKING}, internal_rfq_brief={
            'delivery': DELIVERY, 'documents': 'Декларация соответствия', 'notes': 'Секретный бюджет 149 999 ₽',
        }, content_hash='a'*64, request_key=str(uuid4()), request_hash='b'*64)
    search = DiscoverySearch(id=identity('search'), tenant_id=tenant, creator='fixture', request_key=str(uuid4()),
                             request_hash='b'*64, brief={}, status='supplier_research')
    job = AIJob(id=identity('job'), tenant_id=tenant, requested_by='fixture', roles=['buyer'],
                task_code='supplier_deep_research', subject_type='supplier_research_brief', subject_id=brief.id,
                idempotency_key=str(uuid4()), status='done')
    db.add_all([brief, search, job])
    db.flush()
    run = SupplierResearchRun(id=identity('run'), tenant_id=tenant, brief_id=brief.id, search_id=search.id,
                              job_id=job.id, request_key=str(uuid4()), request_hash='b'*64, status='done', limits={})
    db.add(run)
    db.flush()
    entries = []
    for n, name in enumerate(FACTORIES, 1):
        candidate = DiscoveryCandidate(id=identity(f'candidate-{n}'), tenant_id=tenant, search_id=search.id,
            identity_key=str(n), name=name, source_url='https://fixture.invalid/', status='verified')
        db.add(candidate)
        entries.append({'candidate_id': candidate.id, 'candidate_version': 1, 'name': name,
                        'rationale': 'Проверенный кандидат', 'evidence': []})
    snapshot = SupplierResearchShortlist(id=identity('shortlist'), tenant_id=tenant, idea_id=idea.id,
        idea_version=1, brief_id=brief.id, brief_version=1, run_id=run.id, revision=1,
        created_by='fixture', request_key=str(uuid4()), request_hash='b'*64, entries=entries)
    db.add(snapshot)
    db.flush()
