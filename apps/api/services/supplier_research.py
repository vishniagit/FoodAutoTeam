"""PP1 workflow over the shared AI queue and Discovery identity records."""

import json
import os
import re
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from ..ai_job_models import AIJob, IdeaResearchRun
from ..discovery_models import DiscoveryCandidate as Candidate, DiscoverySearch as Search
from ..models import now
from ..security import permissions
from ..supplier_research_models import (
    DISCOVERY_STATUS, SupplierCandidateEvidence as Evidence, SupplierResearchBrief as Brief,
    SupplierResearchRun as Run, SupplierResearchShortlist as Shortlist, SupplierResearchSource as Source,
)
from ..workspace_models import Idea, Supplier
from . import supplier_research_contracts as s
from .ai_gateway import digest
from .audit import log
from .calculation_center import whole_workspace
from .discovery import utc
from .idea_market_research import day_start, words
from .operations import claim, owned
from .procurement_evidence import supplier_search_hints

ACTIVE = ('queued', 'running')
ELIGIBLE = ('committee', 'approved')
TASK = s.TASK


def can_edit(user):
    return bool({'ideas.write', 'procurement.write'} & permissions(user))


def can_read(user):
    return bool({'ideas.read', 'supplier_research.read'} & permissions(user))


def guard(user, access):
    whole_workspace(user)
    perms = permissions(user)
    if not {'read': can_read(user), 'write': can_edit(user), 'review': 'procurement.write' in perms}[access]:
        raise HTTPException(403, 'Недостаточно прав для поиска поставщиков')


def row(db, model, tenant, identity):
    item = db.scalar(select(model).where(model.tenant_id == tenant, model.id == identity))
    if item is None:
        raise HTTPException(404, 'Объект не найден в вашей организации')
    return item


def lock_tenant(db, tenant):
    if db.bind.dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(7311, hashtext(:tenant))'), {'tenant': tenant})
    elif db.bind.dialect.name == 'sqlite':
        # Reserve the SQLite writer before reading the quotas or revision counters.
        db.execute(text('UPDATE supplier_research_runs SET version = version WHERE 0'))


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Данные изменились. Обновите страницу и повторите действие') from None


def setting(key, default, low, high):
    return max(low, min(high, int(os.getenv('SUPPLIER_RESEARCH_' + key, str(default)))))


def present_brief(brief, user):
    return s.SupplierBrief.model_validate({
        'id': brief.id, 'idea_version': brief.idea_version, 'revision': brief.revision,
        'market_research_ref': brief.market_research_ref, 'created_at': utc(brief.created_at), 'status': brief.status,
        'public_search_brief': brief.public_search_brief,
        'internal_rfq_brief': brief.internal_rfq_brief if 'procurement.write' in permissions(user) else None,
    })


def present_run(run, brief):
    return s.SupplierRun(id=run.id, brief_id=run.brief_id, brief_version=brief.revision, idea_version=brief.idea_version,
                 job_id=run.job_id, status=run.status, phase=run.phase, version=run.version, created_at=utc(run.created_at),
                 started_at=utc(run.started_at) if run.started_at else None,
                 finished_at=utc(run.finished_at) if run.finished_at else None, error=run.error, notes=run.notes,
                 metrics=run.metrics, refresh_reason=run.refresh_reason)


def ref(shortlist):
    return s.SupplierShortlistRef(id=shortlist.id, idea_id=shortlist.idea_id, idea_version=shortlist.idea_version,
                          brief_version=shortlist.brief_version, created_at=utc(shortlist.created_at))


def latest_brief(db, idea):
    return db.scalar(select(Brief).where(Brief.tenant_id == idea.tenant_id, Brief.idea_id == idea.id)
                     .order_by(Brief.revision.desc()).limit(1))


def latest_market(db, idea):
    return db.scalar(select(IdeaResearchRun).where(IdeaResearchRun.tenant_id == idea.tenant_id,
        IdeaResearchRun.idea_id == idea.id, IdeaResearchRun.idea_version == idea.version,
        IdeaResearchRun.status == 'done').order_by(IdeaResearchRun.created_at.desc()).limit(1))


def suggestion(idea, research):
    # A draft is displayed for product review. Only its confirmed public projection
    # may enter the queue. Avoid IR23 financial prose and the unstructured concept.
    risks = (research.report or {}).get('risks', []) if research else []
    documents = any(risk.get('kind') in ('certification', 'labeling') for risk in risks)
    description = f'{idea.title} {idea.concept}'.casefold()

    def first(pattern):
        match = re.search(pattern, description)
        return match.group() if match else ''

    packing = first(r'дой[- ]пак|пакет|саше|коробка|банка|бутылка')
    size = first(r'\b\d+(?:[,.]\d+)?\s?(?:кг|г|мл|л|шт\.?)\b')
    composition = first(r'без (?:добавленного )?сахара|без глютена|без лактозы')
    shelf_life = first(r'(?<=срок годности )\d+\s+(?:дней|месяцев|мес\.?|лет)')
    format_hint = ' · '.join(filter(None, (idea.category, packing, size)))
    return s.SupplierPublicBrief(product=idea.title, format=format_hint[:350], composition=composition, shelf_life=shelf_life,
        requirements='Уточнить перечень документов и требования к маркировке по исследованию рынка.' if documents else '')



def quota(db, user):
    from . import ai_jobs

    tenant = user['tenant_id']
    limit = setting('DAILY_LIMIT', 3, 0, 100)
    active_limit = setting('ACTIVE_LIMIT', 1, 1, 12)
    used = db.scalar(select(func.count()).select_from(Run).where(Run.tenant_id == tenant,
                                                                Run.created_at >= day_start()))
    active = db.scalar(select(func.count()).select_from(Run).join(AIJob, AIJob.id == Run.job_id).where(
        Run.tenant_id == tenant, AIJob.tenant_id == tenant, AIJob.status.in_(ACTIVE)))
    ai_used = db.scalar(select(func.count()).select_from(AIJob).where(
        AIJob.tenant_id == tenant, AIJob.created_at >= now() - timedelta(days=1)))
    config = ai_jobs.route(db, tenant, ai_jobs.spec(TASK))
    remaining = max(0, min(limit - used, ai_jobs.daily_limit() - ai_used))
    reason = None
    if not can_edit(user):
        reason = 'Для запуска нужно право менять идеи или вести закупки.'
    elif not config or not config.enabled or config.provider != 'codex' or config.region != 'foreign':
        reason = 'Администратор включает поиск поставщиков в «Настройки → ИИ».'
    elif not remaining:
        reason = 'Лимит поисков исчерпан. Попробуйте после обновления суточной квоты.'
    elif active >= active_limit:
        reason = 'Дождитесь окончания активного поиска организации.'
    return s.SupplierQuota(daily_limit=limit, remaining=remaining, active_limit=active_limit, active_count=active,
                   can_start=reason is None, reason=reason, expected='обычно 2–5 мин')


def ideas(db, user):
    rows = db.scalars(select(Idea).where(Idea.tenant_id == user['tenant_id'], Idea.status.in_(ELIGIBLE))
                      .order_by(Idea.updated_at.desc(), Idea.id).limit(100))
    return [s.SupplierIdeaOption(id=idea.id, title=idea.title) for idea in rows]


def workspace(db, user, idea_id):
    tenant = user['tenant_id']
    idea = row(db, Idea, tenant, idea_id)
    if 'ideas.read' not in permissions(user) and idea.status not in ELIGIBLE:
        raise HTTPException(404, 'Идея не допущена к поиску поставщиков')
    market = latest_market(db, idea)
    briefs = list(db.scalars(select(Brief).where(Brief.idea_id == idea.id, Brief.tenant_id == tenant)
                             .order_by(Brief.revision.desc()).limit(20)))
    history = db.execute(select(Run, Brief).join(Brief, Brief.id == Run.brief_id)
                         .where(Run.tenant_id == tenant, Brief.tenant_id == tenant, Brief.idea_id == idea.id)
                         .order_by(Run.created_at.desc(), Run.id.desc()).limit(30))
    shortlist = db.scalar(select(Shortlist).where(Shortlist.tenant_id == tenant, Shortlist.idea_id == idea.id,
        Shortlist.idea_version == idea.version).order_by(Shortlist.revision.desc()).limit(1))
    hints = []
    if 'procurement.read' in permissions(user):
        hints.extend(supplier_search_hints(db, user, idea.title + ' ' + (idea.category or '')))
        terms = set(words(idea.title + ' ' + (idea.category or '')))
        suppliers = db.scalars(select(Supplier).where(Supplier.tenant_id == tenant, Supplier.status != 'blocked')
                               .order_by(Supplier.name, Supplier.id).limit(500))
        hints.extend({'name': p.name, 'source': 'Справочник поставщиков · проверить пригодность', 'kind': 'directory'}
                     for p in suppliers if terms & set(words(p.name)))
    return s.SupplierWorkspace(idea_version=idea.version, idea_stage=idea.status, idea_title=idea.title, suggestion=suggestion(idea, market),
                       market_research_ref=market.id if market else None, briefs=[present_brief(b, user) for b in briefs],
                       runs=[present_run(run, brief) for run, brief in history], shortlist_ref=ref(shortlist) if shortlist else None,
                       hints=hints[:15], quota=quota(db, user))


def find_request(db, model, tenant, key, fingerprint):
    old = db.scalar(select(model).where(model.tenant_id == tenant, model.request_key == key))
    if old and old.request_hash != fingerprint:
        raise HTTPException(409, 'Ключ уже использован для другого действия')
    return old


def save_brief(db, user, idea_id, body):
    tenant = user['tenant_id']
    lock_tenant(db, tenant)
    idea = owned(db, Idea, idea_id, tenant)
    fingerprint = digest([idea_id, body.model_dump()])
    if old := find_request(db, Brief, tenant, body.request_key, fingerprint):
        return old
    previous = latest_brief(db, idea)
    if idea.version != body.idea_version or (previous.revision if previous else 0) != body.expected_revision:
        raise HTTPException(409, 'Версия идеи или ТЗ изменилась. Обновите страницу')
    if body.market_research_ref:
        market = row(db, IdeaResearchRun, tenant, body.market_research_ref)
        if market.idea_id != idea.id or market.idea_version != idea.version or market.status != 'done':
            raise HTTPException(409, 'Отчёт рынка относится к другой версии идеи')
    if body.internal_rfq_brief is not None and 'procurement.write' not in permissions(user):
        raise HTTPException(403, 'Внутренние условия заполняет закупщик')
    internal = (body.internal_rfq_brief.model_dump() if body.internal_rfq_brief else
                previous.internal_rfq_brief if previous else s.SupplierInternalBrief().model_dump())
    public = body.public_search_brief.model_dump()
    brief = Brief(tenant_id=tenant, idea_id=idea.id, idea_version=idea.version, revision=body.expected_revision + 1,
                  market_research_ref=body.market_research_ref, public_search_brief=public, internal_rfq_brief=internal,
                  content_hash=digest([public, internal, body.market_research_ref]), created_by=user['id'],
                  request_key=body.request_key, request_hash=fingerprint)
    if previous and previous.status == 'draft':
        previous.status = 'superseded'
    db.add(brief)
    db.flush()
    log(db, user, 'supplier_research.brief_saved', {'brief_id': brief.id, 'idea_id': idea.id, 'revision': brief.revision})
    return brief


def current_idea(db, brief, *, lock=False):
    idea = owned(db, Idea, brief.idea_id, brief.tenant_id) if lock else row(db, Idea, brief.tenant_id, brief.idea_id)
    if brief.idea_version != idea.version or brief.status == 'superseded':
        raise HTTPException(409, 'ТЗ относится к другой редакции идеи или было заменено')
    return idea


def confirm(db, user, identity, body):
    tenant = user['tenant_id']
    lock_tenant(db, tenant)
    brief = row(db, Brief, tenant, identity)
    idea = current_idea(db, brief, lock=True)
    if brief.revision != body.expected_revision or latest_brief(db, idea).id != brief.id:
        raise HTTPException(409, 'Согласовать можно только последнюю редакцию ТЗ')
    if brief.status == 'confirmed':
        return brief
    old = db.scalars(select(Brief).where(Brief.tenant_id == tenant, Brief.idea_id == idea.id,
                                        Brief.status == 'confirmed'))
    for item in old:
        item.status = 'superseded'
    brief.status, brief.confirmed_by = 'confirmed', user['id']
    log(db, user, 'supplier_research.brief_confirmed', {'brief_id': brief.id, 'revision': brief.revision})
    return brief


def start(db, user, identity, body, *, lock=True):
    from . import ai_jobs

    tenant = user['tenant_id']
    if lock:
        lock_tenant(db, tenant)
    brief = row(db, Brief, tenant, identity)
    fingerprint = digest([identity, body.model_dump()])
    if existing := find_request(db, Run, tenant, body.request_key, fingerprint):
        return existing, brief
    idea = current_idea(db, brief, lock=True)
    if brief.revision != body.expected_revision:
        raise HTTPException(409, 'Редакция ТЗ изменилась')
    if brief.status != 'confirmed' or idea.status not in ELIGIBLE:
        raise HTTPException(422, 'Для поиска нужны согласованное ТЗ и идея, допущенная к комитету')
    state = quota(db, user)
    if not state.can_start:
        code = 429 if not state.remaining or state.active_count >= state.active_limit else 409
        headers = None
        if not state.remaining:
            retry = max(1, int((day_start() + timedelta(days=1) - now()).total_seconds()))
            headers = {'Retry-After': str(retry)}
        raise HTTPException(code, state.reason, headers=headers)
    if db.scalar(select(Run.id).join(AIJob, AIJob.id == Run.job_id).where(
        Run.tenant_id == tenant, Run.brief_id == brief.id, AIJob.tenant_id == tenant, AIJob.status.in_(ACTIVE)
    ).limit(1)):
        raise HTTPException(429, 'По этой редакции ТЗ уже идёт поиск')
    job = ai_jobs.enqueue(db, user, TASK, brief.id, 'supplier:' + digest([tenant, body.request_key]),
                          supplier_workflow=True)
    search = Search(tenant_id=tenant, creator=user['id'], actor_roles=[], request_key='supplier:' + job.id,
                    request_hash=brief.content_hash, brief={'mode': DISCOVERY_STATUS}, status=DISCOVERY_STATUS)
    db.add(search)
    db.flush()
    run = Run(tenant_id=tenant, brief_id=brief.id, job_id=job.id, search_id=search.id, request_key=body.request_key,
              request_hash=fingerprint, refresh_reason=body.refresh_reason,
              limits={'openings': setting('MAX_OPENINGS', 24, 1, 24), 'candidates': setting('MAX_CANDIDATES', 12, 1, 12)})
    db.add(run)
    db.flush()
    log(db, user, 'supplier_research.requested', {'run_id': run.id, 'brief_id': brief.id, 'job_id': job.id})
    return run, brief


def action(db, user, identity, body):
    tenant = user['tenant_id']
    lock_tenant(db, tenant)
    found = row(db, Run, tenant, identity)
    job = owned(db, AIJob, found.job_id, tenant)
    run = owned(db, Run, identity, tenant)
    brief = row(db, Brief, tenant, run.brief_id)
    if body.action == 'cancel' and run.status == 'cancelled':
        return run, brief
    if run.version != body.expected_version:
        raise HTTPException(409, 'Состояние поиска изменилось')
    if body.action == 'cancel':
        if run.status not in ACTIVE:
            raise HTTPException(422, 'Поиск уже завершён')
        run.status, run.finished_at, run.phase, run.version = 'cancelled', now(), None, run.version + 1
        if job.status == 'queued':
            job.status, job.finished_at = 'cancelled', now()
        log(db, user, 'supplier_research.cancelled', {'run_id': run.id})
        return run, brief
    if run.status in ACTIVE:
        raise HTTPException(422, 'Дождитесь завершения поиска')
    if body.action == 'refresh' and not body.reason:
        raise HTTPException(422, 'Укажите причину обновления источников')
    return start(db, user, brief.id, s.SupplierStart(request_key=body.request_key, expected_revision=brief.revision,
                                            refresh_reason=body.reason if body.action == 'refresh' else None), lock=False)


def source(db, user, identity):
    guard(user, 'write')
    brief = row(db, Brief, user['tenant_id'], identity)
    idea = current_idea(db, brief)
    if brief.status != 'confirmed' or idea.status not in ELIGIBLE:
        raise HTTPException(409, 'ТЗ или статус идеи изменились со времени запуска')
    return {'brief': brief.public_search_brief}


def prompt(facts):
    return json.dumps(facts, ensure_ascii=False)


def job_run(db, job, lock=False):
    query = select(Run).where(Run.tenant_id == job.tenant_id, Run.job_id == job.id)
    return db.scalar(query.with_for_update() if lock else query)


def mark_running(db, job):
    run = job_run(db, job, lock=True)
    if run and run.status == 'queued':
        run.status, run.started_at, run.version = 'running', now(), run.version + 1


def find_cached(db, run, brief):
    if run.refresh_reason:
        return None
    previous_runs = db.execute(select(Run, Brief).join(Brief, Brief.id == Run.brief_id).where(
        Run.tenant_id == run.tenant_id, Brief.tenant_id == run.tenant_id, Brief.idea_id == brief.idea_id,
        Brief.idea_version == brief.idea_version, Run.id != run.id, Run.finished_at >= now() - timedelta(days=30),
        Run.status.in_(('done', 'partial'))).order_by(Run.finished_at.desc()).limit(30))
    previous = next((p for p, b in previous_runs if b.public_search_brief == brief.public_search_brief), None)
    if previous is None:
        return None
    pages = list(db.scalars(select(Source).where(Source.run_id == previous.id, Source.tenant_id == run.tenant_id,
                                                Source.status == 'opened', Source.retrieved_at >= now() - timedelta(days=30)).order_by(Source.created_at, Source.id)
                           .limit(run.limits['openings'])))
    if not pages:
        return None
    share = 14_000 // len(pages)
    # The gateway hashes its input and persists billing metadata only.
    return {'pages': [s.SupplierPage(key=f's{i}', requested_url=p.requested_url, url=p.url, title=p.title, status=p.status,
        kind=p.kind, retrieved_at=p.retrieved_at.isoformat(), text=' '.join(p.fragments)[:share],
        content_hash=p.content_hash).model_dump() for i, p in enumerate(pages, 1)]}


def persist_result(db, job, run, result):
    pages = {}
    for page in result.pages:
        source_row = Source(tenant_id=job.tenant_id, run_id=run.id, url=page.url, requested_url=page.requested_url,
            title=page.title, status=page.status, kind=page.kind, retrieved_at=datetime.fromisoformat(page.retrieved_at),
            content_hash=page.content_hash, fragments=[page.text] if page.text else [])
        db.add(source_row)
        pages[page.key] = source_row
    db.flush()
    for item in result.candidates:
        name = next(field for field in item.fields if field.key == 'name' and field.source_key in pages)
        candidate = Candidate(tenant_id=job.tenant_id, search_id=run.search_id, name=item.name,
                              identity_key=digest(item.model_dump()), source_url=pages[name.source_key].url, status='new')
        db.add(candidate)
        db.flush()
        for field in item.fields:
            page = pages.get(field.source_key)
            db.add(Evidence(tenant_id=job.tenant_id, candidate_id=candidate.id, field=field.key,
                source_id=page.id if page else None, value=field.value, excerpt=field.excerpt, confidence=field.confidence,
                status=field.status, what_to_check=field.what_to_check))
    # Search results that did not pass the reader still serve as plainly marked leads.
    run.leads = [lead.model_dump() for lead in result.leads]
    run.notes, run.status = result.notes, result.status
    run.metrics = {'calls': result.calls, 'openings': result.openings, 'duration_ms': result.duration_ms}


def transition(db, job, run, result=None):
    if run is None:
        return
    if run.status == 'cancelled':
        job.status, job.error = 'cancelled', None
        return
    run.finished_at, run.phase, run.version = now(), None, run.version + 1
    if result is not None:
        persist_result(db, job, run, result)
        job.status, job.result, job.error = 'done', {'run_id': run.id, 'status': run.status}, None
    else:
        run.status, run.error = 'failed', job.error


async def run_job(sessions, providers, job_id):
    from . import ai_jobs
    from .ai_gateway import Gateway, GatewayRequest
    from .report_summary import fresh_user

    with sessions() as db:
        job = db.get(AIJob, job_id)
        run = job_run(db, job)
        if not run or run.status == 'cancelled':
            job.status, job.finished_at, job.lease_until = 'cancelled', now(), None
            db.commit()
            return
        tenant, actor_id, roles, brief_id = job.tenant_id, job.requested_by, job.roles, job.subject_id
        actor = {'id': actor_id, 'tenant_id': tenant, 'roles': roles, 'demo': False}
        try:
            identity = fresh_user(db, actor)
            facts = source(db, identity, brief_id)
            facts['limits'] = run.limits
            cached = find_cached(db, run, row(db, Brief, tenant, brief_id))
            if cached and len(prompt({**facts, 'cached': cached})) <= 20_000:
                facts['cached'] = cached
            request = GatewayRequest(task_code=TASK, data_class='public', operation='extract', prompt_version='supplier_deep_research.v1',
                input_text=prompt(facts), estimated_cost=ai_jobs.ESTIMATE, idempotency_key=f'job:{job_id}:1')
        except HTTPException as error:
            request, failure = None, str(error.detail)
    def progress(phase):
        with sessions() as db:
            current = owned(db, Run, run.id, tenant)
            if current.status != 'running':
                return False
            if current.phase != phase:
                current.phase = phase
                log(db, actor, 'supplier_research.phase', {'run_id': current.id, 'phase': phase})
                db.commit()
            return True

    outcome = None
    if request is not None:
        token = s.REPORT_PHASE.set(progress)
        try:
            outcome = await Gateway(sessions, providers).invoke(identity, request, s.SupplierResearchResult)
            failure = ('Шлюз не получил проверяемый ответ от Codex' if not outcome.output else None)
        except (HTTPException, PermissionError):
            failure = 'Бюджет ИИ исчерпан или маршрут недоступен'
        finally:
            s.REPORT_PHASE.reset(token)
    with sessions() as db:
        job = owned(db, AIJob, job_id, tenant)
        run = job_run(db, job, lock=True)
        if job.status != 'running' or run.status not in ('running', 'cancelled'):
            return
        if not failure and run.status != 'cancelled':
            try:
                current_idea(db, row(db, Brief, tenant, brief_id), lock=True)
                source(db, fresh_user(db, actor), brief_id)
            except HTTPException as error:
                failure = str(error.detail)
        job.call_id = outcome.call.get('id') if outcome else None
        job.status, job.error, job.finished_at, job.lease_until = 'failed', failure, now(), None
        transition(db, job, run, outcome.output if not failure and outcome else None)
        ai_jobs.report_audit(db, job)
        db.commit()


def present_source(source):
    return s.SupplierSource.model_validate(source, from_attributes=True).model_copy(
        update={'retrieved_at': utc(source.retrieved_at)})


def candidate_present(candidate, evidence, sources):
    return s.SupplierCandidate(id=candidate.id, name=candidate.name, version=candidate.version, status=candidate.status,
        comment=candidate.notes, checked_by=(candidate.facts or [{}])[0].get('checked_by'),
        checked_at=(candidate.facts or [{}])[0].get('checked_at'),
        evidence=[s.SupplierEvidence(id=e.id, field=e.field, value=e.value, excerpt=e.excerpt, status=e.status,
                             confidence=e.confidence, what_to_check=e.what_to_check,
                             source=sources.get(e.source_id)) for e in evidence])


def candidates(db, user, run):
    tenant = user['tenant_id']
    people = list(db.scalars(select(Candidate).where(Candidate.tenant_id == tenant, Candidate.search_id == run.search_id)
                             .order_by(Candidate.created_at, Candidate.id)))
    source_rows = db.scalars(select(Source).where(Source.tenant_id == tenant, Source.run_id == run.id)
                             .order_by(Source.created_at, Source.id))
    sources = {source.id: present_source(source) for source in source_rows}
    evidence = {c.id: [] for c in people}
    for e in db.scalars(select(Evidence).where(Evidence.tenant_id == tenant, Evidence.candidate_id.in_(evidence))
                        .order_by(Evidence.created_at, Evidence.id)):
        evidence[e.candidate_id].append(e)
    return s.SupplierCandidates(items=[candidate_present(c, evidence[c.id], sources) for c in people],
                        sources=list(sources.values()), leads=run.leads)


def review(db, user, identity, body):
    tenant = user['tenant_id']
    lock_tenant(db, tenant)
    candidate = owned(db, Candidate, identity, tenant)
    run = db.scalar(select(Run).where(Run.tenant_id == tenant, Run.search_id == candidate.search_id))
    if not run:
        raise HTTPException(404, 'Кандидат не относится к исследованию поставщиков')
    metadata = (candidate.facts or [{}])[0]
    fingerprint = digest([user['id'], body.model_dump()])
    if metadata.get('request_key') == body.request_key:
        if metadata.get('request_hash') != fingerprint:
            raise HTTPException(409, 'Ключ уже использован для другой проверки')
    else:
        current_idea(db, row(db, Brief, tenant, run.brief_id), lock=True)
        claim(db, candidate, body.expected_version)
        candidate.status, candidate.notes = body.status, body.comment
        candidate.facts = [{'checked_by': user['id'], 'checked_at': now().isoformat(),
                            'request_key': body.request_key, 'request_hash': fingerprint}]
        log(db, user, 'supplier_research.candidate_reviewed', {'candidate_id': candidate.id, 'version': candidate.version,
                                                              'status': body.status, 'comment': body.comment})
        db.flush()
    return next(c for c in candidates(db, user, run).items if c.id == identity)


def publish(db, user, body):
    tenant = user['tenant_id']
    lock_tenant(db, tenant)
    fingerprint = digest(body.model_dump())
    if old := find_request(db, Shortlist, tenant, body.request_key, fingerprint):
        return old
    run = row(db, Run, tenant, body.run_id)
    brief = row(db, Brief, tenant, run.brief_id)
    idea = current_idea(db, brief, lock=True)
    if run.version != body.expected_version or brief.status != 'confirmed':
        raise HTTPException(409, 'Версия поиска или ТЗ изменилась')
    if run.status not in ('done', 'partial'):
        raise HTTPException(422, 'Список публикуется после завершения поиска')
    items = {c.id: c for c in candidates(db, user, run).items}
    entries = []
    for selection in body.entries:
        candidate = items.pop(selection.candidate_id, None)
        if candidate is None:
            raise HTTPException(422, 'Кандидат повторяется или отсутствует в выбранном поиске')
        if candidate.version != selection.candidate_version:
            raise HTTPException(409, 'Проверка кандидата изменилась. Обновите страницу')
        if candidate.status != 'verified':
            raise HTTPException(422, 'Для публикации списка проверьте каждого выбранного кандидата')
        cutoff = (now() - timedelta(days=30)).replace(tzinfo=None)
        if any(e.source and e.source.retrieved_at.replace(tzinfo=None) < cutoff for e in candidate.evidence):
            raise HTTPException(409, 'Источники устарели. Обновите поиск перед публикацией')
        entries.append(s.SupplierShortlistEntry(candidate_id=candidate.id, candidate_version=candidate.version, name=candidate.name,
                                        rationale=candidate.comment, evidence=candidate.evidence).model_dump(mode='json'))
    last = db.scalar(select(func.max(Shortlist.revision)).where(Shortlist.tenant_id == tenant, Shortlist.idea_id == idea.id)) or 0
    shortlist = Shortlist(tenant_id=tenant, idea_id=idea.id, idea_version=idea.version, brief_id=brief.id,
                          brief_version=brief.revision, run_id=run.id, revision=last + 1, created_by=user['id'],
                          request_key=body.request_key, request_hash=fingerprint, entries=entries)
    db.add(shortlist)
    db.flush()
    log(db, user, 'supplier_research.shortlist_published', {'shortlist_ref': ref(shortlist).model_dump(mode='json'),
        'selected': [entry['candidate_id'] for entry in entries], 'excluded': [
            {'id': c.id, 'status': c.status, 'comment': c.comment} for c in items.values()]})
    return shortlist


def present_shortlist(shortlist):
    return s.SupplierShortlist(shortlist_ref=ref(shortlist), revision=shortlist.revision, run_id=shortlist.run_id,
                       entries=shortlist.entries)
