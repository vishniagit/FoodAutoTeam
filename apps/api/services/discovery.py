"""Durable, bounded research queue and weekly saved searches."""
import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from ..models import Notification, now
from ..supplier_research_models import DISCOVERY_STATUS
from ..discovery_models import DiscoveryPolicy, DiscoverySearch, DiscoveryCandidate, SavedDiscovery
from ..workspace_models import Employee
from ..security import permissions
from . import ai_global
from .audit import log
from .discovery_contracts import Brief
from .discovery_provider import ProviderError, configuration, kind as provider_kind, provider as default_provider
from .operations import owned

ERRORS = {'provider_not_configured': 'Настройте ключ, организацию и тарифы поискового провайдера.',
    'global_off': ai_global.OFF,
    'search_paused': 'ИИ-поиск выключен администратором.', 'actor_access_changed': 'Права инициатора изменились; нужен новый запуск с актуальным доступом.',
    'provider_access': 'Провайдер отклонил доступ. Проверьте права ключа.', 'provider_rate_limit': 'Достигнут лимит провайдера. Сохранённые результаты доступны.',
    'provider_unavailable': 'Поисковый провайдер временно недоступен.', 'run_budget_too_small': 'Резерв запуска меньше оценки стоимости запроса.',
    'invalid_extraction': 'Ответ ИИ не прошёл проверку. Доступны исходные результаты поиска.', 'worker_interrupted': 'Исполнитель прерван. Повторный платный запрос автоматически не выполняется.',
    'invalid_search_response': 'Поиск вернул некорректный ответ.', 'search_error': 'Поисковый источник вернул ошибку.',
    'invalid_provider_response': 'Провайдер вернул некорректный ответ.', 'provider_response_too_large': 'Ответ источника превышает допустимый размер.'}


def digest(value): return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def utc(value): return value.replace(tzinfo=now().tzinfo) if value.tzinfo is None else value


def policy(db, tenant): return db.scalar(select(DiscoveryPolicy).where(DiscoveryPolicy.tenant_id == tenant))


def usage(db, tenant):
    start = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    row = db.execute(select(func.count(), func.coalesce(func.sum(DiscoverySearch.reserved_cost), 0)).where(
        DiscoverySearch.tenant_id == tenant, DiscoverySearch.created_at >= start, DiscoverySearch.reserved_cost > 0)).one()
    return {'runs': row[0], 'reserved': str(row[1]), 'month': start.strftime('%Y-%m')}


def configuration_present(db, user):
    row = policy(db, user['tenant_id'])
    ready, _ = configuration(user['tenant_id'])
    return {'configured': ready, 'enabled': bool(row and row.enabled), 'version': row.version if row else 0,
        'monthly_runs': row.monthly_runs if row else 100, 'monthly_budget': str(row.monthly_budget) if row else '1000',
        'run_reserve': str(row.run_reserve) if row else '10', 'usage': usage(db, user['tenant_id']),
        'can_configure': 'team.write' in permissions(user), 'cost_basis': 'configured_tariff_estimate_not_provider_invoice'}


def enqueue(db, user, brief, key):
    ai_global.require_enabled(db, user['tenant_id'])
    payload = brief.model_dump(exclude_none=True) if isinstance(brief, Brief) else Brief.model_validate(brief).model_dump(exclude_none=True)
    if payload.get('basis_id'):
        from .discovery_selection import basis
        basis(db, user, payload['basis_id'])
    fingerprint = digest(payload)
    previous = db.scalar(select(DiscoverySearch).where(DiscoverySearch.tenant_id == user['tenant_id'], DiscoverySearch.request_key == key))
    if previous:
        if previous.request_hash != fingerprint: raise HTTPException(409, 'Ключ уже использован для другого брифа')
        return previous
    row = policy(db, user['tenant_id'])
    if not row or not row.enabled or not configuration(user['tenant_id'])[0]: raise HTTPException(409, 'Сначала настройте и включите ИИ-поиск')
    # A write lock also serializes admission on SQLite; PostgreSQL locks the same row.
    db.execute(update(DiscoveryPolicy).where(DiscoveryPolicy.id == row.id).values(version=DiscoveryPolicy.version))
    db.refresh(row)
    if not row.enabled: raise HTTPException(409, 'ИИ-поиск выключен')
    # A concurrent first submission may have committed while this request waited for the policy lock.
    previous = db.scalar(select(DiscoverySearch).where(DiscoverySearch.tenant_id == user['tenant_id'], DiscoverySearch.request_key == key))
    if previous:
        if previous.request_hash != fingerprint: raise HTTPException(409, 'Ключ уже использован для другого брифа')
        return previous
    current = usage(db, user['tenant_id'])
    if current['runs'] >= row.monthly_runs or Decimal(current['reserved']) + row.run_reserve > row.monthly_budget:
        raise HTTPException(409, 'Месячный лимит исследований исчерпан')
    result = DiscoverySearch(tenant_id=user['tenant_id'], creator=user['id'], actor_roles=sorted(user['roles']), request_key=key, request_hash=fingerprint,
                             brief=payload, reserved_cost=row.run_reserve)
    db.add(result); db.flush()
    log(db, user, 'discovery.queued', {'id': result.id})
    return result


def discovery_search(db, identity, tenant):
    from .operations import owned
    search = owned(db, DiscoverySearch, identity, tenant)
    if search.status == DISCOVERY_STATUS:
        raise HTTPException(404, 'Поиск не найден')
    return search


def discovery_candidate(db, identity, tenant):
    from .operations import owned
    candidate = owned(db, DiscoveryCandidate, identity, tenant)
    discovery_search(db, candidate.search_id, tenant)
    return candidate


def candidate_present(row):
    return {k: getattr(row, k) for k in ('id', 'search_id', 'name', 'source_url', 'summary', 'facts', 'unknowns', 'notes', 'status', 'supplier_id', 'version')}


def search_present(db, row, include_candidates=True):
    candidates = list(db.scalars(select(DiscoveryCandidate).where(DiscoveryCandidate.tenant_id == row.tenant_id,
        DiscoveryCandidate.search_id == row.id).order_by(DiscoveryCandidate.created_at, DiscoveryCandidate.id))) if include_candidates else []
    previous = db.scalar(select(DiscoverySearch).where(DiscoverySearch.tenant_id == row.tenant_id,
        DiscoverySearch.request_hash == row.request_hash, DiscoverySearch.created_at < row.created_at,
        DiscoverySearch.status.in_(['completed', 'partial'])).order_by(DiscoverySearch.created_at.desc()).limit(1)) if include_candidates else None
    old_sources = {s['url'] for s in previous.sources} if previous else set()
    old_candidates = {c.identity_key: c for c in db.scalars(select(DiscoveryCandidate).where(DiscoveryCandidate.tenant_id == row.tenant_id,
        DiscoveryCandidate.search_id == previous.id))} if previous else {}
    def changes(candidate):
        prior = old_candidates.get(candidate.identity_key)
        if not prior: return []
        fields = ('facts', 'unknowns', 'summary')
        return [field for field in fields if getattr(prior, field) != getattr(candidate, field)]
    return {**{k: getattr(row, k) for k in ('id', 'brief', 'status', 'progress', 'version', 'created_at', 'sources')},
        'error': ERRORS.get(row.error_code, 'Исследование завершилось с ошибкой.') if row.error_code else None,
        'reserved_cost': str(row.reserved_cost), 'estimated_cost': str(row.estimated_cost) if row.estimated_cost is not None else None,
        'candidates': [{**candidate_present(c), 'new_source': c.source_url not in old_sources, 'changed_fields': changes(c)} for c in candidates]}


def fallback(sources):
    return [{'name': s['title'][:200] or s['url'], 'source_url': s['url'], 'summary': s['excerpt'][:2000], 'facts': [],
             'unknowns': ['Производитель и соответствие брифу требуют проверки', 'Минимальная партия', 'Цена', 'Срок производства', 'Возможность СТМ']} for s in sources]


def save_candidates(db, row, values):
    # A directory can contain several manufacturers; a shared host is not a company identity.
    from urllib.parse import urlsplit
    seen = set()
    for value in values:
        host = (urlsplit(value['source_url']).hostname or '').removeprefix('www.')
        identity = digest({'host': host, 'name': ' '.join(value['name'].casefold().split())})
        if identity in seen: continue
        seen.add(identity)
        db.add(DiscoveryCandidate(tenant_id=row.tenant_id, search_id=row.id, identity_key=identity, **value))


def worker_tick(engine):
    """The main worker skips Codex research: minute-long runs belong to the AI runner."""
    return {'processed': 0, 'failed': 0, 'scheduled': 0, 'runner': 'ai'} if provider_kind() == 'codex' else tick(engine)


def tick(engine, provider_factory=default_provider):
    result = {'processed': 0, 'failed': 0, 'scheduled': 0}
    instant = now()
    with Session(engine) as db:
        # Never repeat a call after an uncertain worker crash.
        db.execute(update(DiscoverySearch).where(DiscoverySearch.status == 'running', DiscoverySearch.started_at < instant - timedelta(minutes=5)).values(
            status='failed', error_code='worker_interrupted', progress='Исполнитель прерван', lease=None, version=DiscoverySearch.version + 1))
        db.commit()
    schedule_saved(engine, result)
    with Session(engine) as db:
        row = db.scalar(select(DiscoverySearch).where(DiscoverySearch.status == 'queued').order_by(DiscoverySearch.created_at).limit(1))
        if not row: return result
        token = str(uuid4()); identity = row.id; tenant = row.tenant_id
        changed = db.execute(update(DiscoverySearch).where(DiscoverySearch.id == identity, DiscoverySearch.status == 'queued').values(
            status='running', lease=token, started_at=instant, progress='Ищем источники', version=DiscoverySearch.version + 1)).rowcount
        brief, reserve, roles, creator = row.brief, row.reserved_cost, row.actor_roles, row.creator
        db.commit()
        if not changed: return result
    sources, candidates, code, provider = [], [], '', None
    try:
        with Session(engine) as db:
            if not ai_global.is_enabled(db, tenant): raise ProviderError('global_off')
            current = policy(db, tenant)
            if not current or not current.enabled: raise ProviderError('search_paused')
            from .access_policy_runtime import resolve
            context = resolve(db, {'id': creator, 'tenant_id': tenant, 'roles': roles})
            employee = db.scalar(select(Employee).where(Employee.tenant_id == tenant, Employee.subject == creator))
            if context.blocked or context.brands.mode != 'all' or context.categories.mode != 'all' or 'ideas.write' not in context.permissions or (employee and (not employee.active or not set(roles) <= set(employee.roles))):
                raise ProviderError('actor_access_changed')
        provider = provider_factory(tenant, reserve)
        sources = provider.search(brief)
        for source in sources: source['retrieved_at'] = now().isoformat()
        with Session(engine) as db:
            changed = db.execute(update(DiscoverySearch).where(DiscoverySearch.id == identity, DiscoverySearch.lease == token,
                DiscoverySearch.status == 'running').values(sources=sources, progress='Проверяем сведения и сравниваем кандидатов')).rowcount
            db.commit()
            if not changed: return result
            if not ai_global.is_enabled(db, tenant): raise ProviderError('global_off')
        candidates = provider.extract(brief, sources) if sources else []
        if sources and not candidates: code = 'invalid_extraction'
    except Exception as error:
        code = error.code if isinstance(error, ProviderError) else 'provider_unavailable'
    finally:
        if provider: provider.close()
    with Session(engine) as db:
        row = db.get(DiscoverySearch, identity)
        if row.lease != token or row.status != 'running': return result
        row.sources = sources; row.error_code = code; row.lease = None; row.completed_at = now(); row.version += 1
        row.estimated_cost = min(Decimal('1000000'), provider.estimated_cost) if provider else None
        row.status = 'partial' if code and sources else 'failed' if code else 'completed'
        row.progress = 'Нужна проверка источников' if row.status == 'partial' else 'Поиск завершён' if not code else 'Поиск остановлен'
        save_candidates(db, row, candidates or fallback(sources))
        role = next((role for role in ('product_manager', 'analyst', 'head', 'admin') if role in roles), 'product_manager')
        db.add(Notification(tenant_id=tenant, role=role, title='Исследование: ' + brief['query'][:150], kind='discovery.completed', object_ref=identity))
        db.commit()
    result['processed'] = 1; result['failed'] = int(bool(code))
    return result


def schedule_saved(engine, result):
    from .access_policy_runtime import resolve
    from .access_scope_guard import bind_effective_actor
    with Session(engine) as db:
        rows = list(db.scalars(select(SavedDiscovery).where(SavedDiscovery.weekly.is_(True), SavedDiscovery.next_run_at <= now()).limit(5)))
        for saved in rows:
            # Fresh internal employee roles and access policy are mandatory.
            employee = db.scalar(select(Employee).where(Employee.tenant_id == saved.tenant_id, Employee.subject == saved.creator, Employee.active.is_(True)))
            if not employee:
                saved.last_error = 'Владелец поиска не связан с активным сотрудником'
                saved.next_run_at = now() + timedelta(days=1); saved.version += 1; db.commit(); continue
            # Persisted opt-in authority is only narrowed by the current employee record.
            roles = sorted(set(saved.creator_roles) & set(employee.roles))
            if not roles:
                saved.last_error = 'Роль владельца изменилась; сохраните поиск заново'
                saved.next_run_at = now() + timedelta(days=1); saved.version += 1; db.commit(); continue
            actor = {'id': employee.subject, 'tenant_id': saved.tenant_id, 'roles': roles, 'demo': False}
            try:
                context = resolve(db, actor)
                if context.blocked or context.brands.mode != 'all' or context.categories.mode != 'all': raise HTTPException(403, 'Текущая область доступа не разрешает мониторинг')
                actor = bind_effective_actor(actor, context)
                if 'ideas.write' not in permissions(actor): raise HTTPException(403, 'Нет права запускать исследования')
                key = 'weekly:' + saved.id + ':' + saved.next_run_at.isoformat()
                search = enqueue(db, actor, saved.brief, key)
                saved.last_search_id = search.id; saved.next_run_at = now() + timedelta(days=7); saved.version += 1; saved.last_error = ''
                result['scheduled'] += 1
            except HTTPException as error:
                db.rollback()
                saved.last_error = str(error.detail)[:300]; saved.next_run_at = now() + timedelta(days=1); saved.version += 1
                db.commit(); continue
            db.commit()


def manufacturer_legal_key(country, legal_id):
    if not legal_id.strip():
        return None
    return digest({'country': country.strip().casefold(), 'registration': ''.join(legal_id.casefold().split())})


def create_manufacturer(db, user, candidate, *, name, country, lead_days, moq, pack_size,
                        conditions_source, legal_id='', website='', confirmed=False):
    """Create the directory records without committing the caller's operation."""
    from ..discovery_models import ManufacturerProfile
    from ..workspace_models import Supplier
    prior = db.scalar(select(Supplier.id).where(Supplier.tenant_id == user['tenant_id'], Supplier.name == name))
    if prior:
        raise HTTPException(409, 'Такой поставщик уже есть. Выберите его в форме.')
    supplier = Supplier(tenant_id=user['tenant_id'], name=name, country=country, language='Русский',
                        lead_days=lead_days, moq=moq, pack_size=pack_size)
    db.add(supplier)
    db.flush()
    db.add(ManufacturerProfile(tenant_id=user['tenant_id'], supplier_id=supplier.id,
        legal_key=manufacturer_legal_key(country, legal_id),
        details={'role': 'manufacturer', 'country': country, 'website': website, 'legal_id': legal_id,
                 'legal_name': name if confirmed else '', 'discovery_source': candidate.source_url,
                 'source_note': conditions_source, 'verified': confirmed},
        history=[{'at': now().isoformat(), 'actor': user['id'], 'action': 'discovery_import',
                  'source': candidate.source_url}]))
    return supplier
