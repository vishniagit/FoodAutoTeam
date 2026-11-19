"""Research API: deliberate promotion only; no outgoing messages or orders."""
from datetime import timedelta
from decimal import Decimal
from typing import Literal
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from ..models import now
from ..workspace_models import Supplier, Employee
from ..supplier_research_models import DISCOVERY_STATUS
from ..discovery_models import DiscoveryPolicy, DiscoverySearch, DiscoveryCandidate, SavedDiscovery, ManufacturerProfile
from ..security import db_session, require, permissions
from ..services import discovery as service
from ..services.discovery_contracts import Strict, Brief, SearchInput, ProfileInput, PolicyInput, public_url
from ..services.operations import owned, claim
from ..services.audit import log

router = APIRouter(prefix='/v2/discovery', tags=['discovery'])


def commit(db):
    try: db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'Запись уже существует или изменяется. Обновите данные.') from None


@router.get('')
def overview(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=100000), user=Depends(require('ideas.read')), db=Depends(db_session)):
    rows = db.scalars(select(DiscoverySearch).where(DiscoverySearch.tenant_id == user['tenant_id'], DiscoverySearch.status != DISCOVERY_STATUS).order_by(DiscoverySearch.created_at.desc(), DiscoverySearch.id).offset(offset).limit(limit + 1)).all()
    saved = db.scalars(select(SavedDiscovery).where(SavedDiscovery.tenant_id == user['tenant_id']).order_by(SavedDiscovery.created_at.desc()).limit(100))
    return {'settings': service.configuration_present(db, user), 'items': [service.search_present(db, row, False) for row in rows[:limit]],
            'has_more': len(rows) > limit, 'saved': [saved_present(row) for row in saved],
            'can_write': 'ideas.write' in permissions(user), 'can_promote': 'suppliers.write' in permissions(user)}


@router.put('/settings')
def settings(body: PolicyInput, user=Depends(require('team.write')), db=Depends(db_session)):
    if body.run_reserve > body.monthly_budget: raise HTTPException(422, 'Резерв запуска превышает месячный бюджет')
    row = service.policy(db, user['tenant_id'])
    values = body.model_dump(exclude={'version'})
    if not row:
        if body.version: raise HTTPException(409, 'Настройки изменились')
        row = DiscoveryPolicy(tenant_id=user['tenant_id'], **values); db.add(row)
    else:
        claim(db, row, body.version)
        for key, value in values.items(): setattr(row, key, value)
    log(db, user, 'discovery.policy_changed', body.model_dump(mode='json', exclude={'version'})); commit(db)
    return service.configuration_present(db, user)


@router.post('/searches', status_code=201)
def create(body: SearchInput, user=Depends(require('ideas.write')), db=Depends(db_session)):
    row = service.enqueue(db, user, body.brief, body.request_key); commit(db)
    return service.search_present(db, row)


@router.get('/searches/{identity}')
def exact(identity: str, user=Depends(require('ideas.read')), db=Depends(db_session)):
    row = service.discovery_search(db, identity, user['tenant_id'])
    result = service.search_present(db, row)
    from ..services import discovery_selection
    candidates = list(db.scalars(select(DiscoveryCandidate).where(DiscoveryCandidate.tenant_id == user['tenant_id'], DiscoveryCandidate.search_id == identity)))
    extra = discovery_selection.summaries(db, user, candidates)
    result['candidates'] = [{**c, **extra.get(c['id'], {})} for c in result['candidates']]
    return result


class Version(Strict):
    version: int = Field(ge=1)


@router.post('/searches/{identity}/cancel')
def cancel(identity: str, body: Version, user=Depends(require('ideas.write')), db=Depends(db_session)):
    row = service.discovery_search(db, identity, user['tenant_id'])
    if row.status not in ('queued', 'running'): raise HTTPException(409, 'Исследование уже завершено')
    prior = row.status; claim(db, row, body.version)
    row.status = 'canceled'; row.lease = None; row.progress = 'Поиск отменён'; row.completed_at = now()
    if prior == 'queued': row.reserved_cost = Decimal(0)
    log(db, user, 'discovery.canceled', {'id': row.id}); commit(db)
    return service.search_present(db, row)


class ManualInput(Strict):
    request_key: str = Field(min_length=8, max_length=100)
    brief: Brief
    name: str = Field(min_length=3, max_length=200)
    url: str = Field(max_length=2000)
    excerpt: str = Field(min_length=10, max_length=1400)


@router.post('/manual', status_code=201)
def manual(body: ManualInput, user=Depends(require('ideas.write')), db=Depends(db_session)):
    try: url = public_url(body.url)
    except ValueError as error: raise HTTPException(422, str(error)) from None
    fingerprint = service.digest(body.model_dump(exclude_none=True))
    previous = db.scalar(select(DiscoverySearch).where(DiscoverySearch.tenant_id == user['tenant_id'], DiscoverySearch.request_key == body.request_key))
    if previous:
        if previous.request_hash != fingerprint: raise HTTPException(409, 'Ключ уже использован для другого источника')
        return service.search_present(db, previous)
    row = DiscoverySearch(tenant_id=user['tenant_id'], creator=user['id'], actor_roles=sorted(user['roles']), request_key=body.request_key, request_hash=fingerprint,
        brief=body.brief.model_dump(exclude_none=True), status='completed', progress='Источник добавлен сотрудником', completed_at=now(),
        sources=[{'url': url, 'title': body.name, 'excerpt': body.excerpt, 'kind': 'manual', 'retrieved_at': now().isoformat()}])
    db.add(row); db.flush()
    service.save_candidates(db, row, [{'name': body.name, 'source_url': url, 'summary': body.excerpt, 'facts': [],
        'unknowns': ['Сведения внесены сотрудником; внешняя проверка не выполнена', 'Минимальная партия', 'Цена', 'Срок производства', 'Возможность СТМ']}])
    log(db, user, 'discovery.manual_source', {'id': row.id}); commit(db)
    return service.search_present(db, row)


class CandidateInput(Version):
    status: Literal['new', 'shortlist', 'rejected']
    notes: str = Field(default='', max_length=4000)


@router.get('/candidates/{identity}')
def candidate_exact(identity: str, user=Depends(require('ideas.read')), db=Depends(db_session)):
    row = service.discovery_candidate(db, identity, user['tenant_id'])
    search = service.discovery_search(db, row.search_id, user['tenant_id'])
    return {'candidate': service.candidate_present(row), 'brief': search.brief}


@router.patch('/candidates/{identity}')
def candidate_update(identity: str, body: CandidateInput, user=Depends(require('ideas.write')), db=Depends(db_session)):
    row = service.discovery_candidate(db, identity, user['tenant_id'])
    if body.status == 'rejected' and len(body.notes.strip()) < 3: raise HTTPException(422, 'Укажите причину исключения')
    claim(db, row, body.version); row.status = body.status; row.notes = body.notes
    from ..services.discovery_selection import sync_tasks
    sync_tasks(db, user, row)
    log(db, user, 'discovery.candidate_decided', {'id': row.id, 'status': row.status}); commit(db)
    return service.candidate_present(row)


class PromoteInput(Version):
    supplier_id: str | None = Field(default=None, max_length=100)
    name: str = Field(min_length=3, max_length=200)
    country: str = Field(min_length=2, max_length=100)
    lead_days: int = Field(ge=1, le=365)
    moq: int = Field(ge=1, le=1000000)
    pack_size: int = Field(ge=1, le=1000000)
    conditions_source: str = Field(min_length=3, max_length=2000)


@router.post('/candidates/{identity}/promote')
def promote(identity: str, body: PromoteInput, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    if 'ideas.read' not in permissions(user): raise HTTPException(403)
    row = service.discovery_candidate(db, identity, user['tenant_id'])
    search = service.discovery_search(db, row.search_id, user['tenant_id'])
    if search.brief.get('mode', 'manufacturers') != 'manufacturers':
        raise HTTPException(422, 'Продуктовую возможность передают в идеи, а не в поставщики')
    if row.supplier_id: return {'supplier_id': row.supplier_id}
    if row.status == 'rejected': raise HTTPException(409, 'Сначала верните кандидата в подборку')
    claim(db, row, body.version)
    if body.supplier_id:
        supplier = owned(db, Supplier, body.supplier_id, user['tenant_id'])
    else:
        # Never silently merge companies by a fuzzy title or by a shared directory domain.
        prior = db.scalar(select(Supplier).where(Supplier.tenant_id == user['tenant_id'], Supplier.name == body.name))
        if prior: raise HTTPException(409, 'Такой поставщик уже есть. Выберите его в форме.')
        supplier = Supplier(tenant_id=user['tenant_id'], name=body.name, country=body.country, language='Русский',
            lead_days=body.lead_days, moq=body.moq, pack_size=body.pack_size)
        db.add(supplier); db.flush()
        db.add(ManufacturerProfile(tenant_id=user['tenant_id'], supplier_id=supplier.id,
            details={'role': 'manufacturer', 'country': body.country, 'website': '', 'discovery_source': row.source_url,
                     'source_note': body.conditions_source, 'verified': False},
            history=[{'at': now().isoformat(), 'actor': user['id'], 'action': 'discovery_import', 'source': row.source_url}]))
    if supplier.status == 'blocked': raise HTTPException(409, 'Поставщик заблокирован')
    row.supplier_id = supplier.id; row.status = 'shortlist'
    log(db, user, 'discovery.promoted', {'id': row.id, 'supplier_id': supplier.id}); commit(db)
    return {'supplier_id': supplier.id}


def saved_present(row):
    return {k: getattr(row, k) for k in ('id', 'title', 'brief', 'weekly', 'next_run_at', 'last_search_id', 'last_error', 'version')}


class SavedInput(Strict):
    request_key: str = Field(min_length=8, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    brief: Brief
    weekly: bool = False


def weekly_allowed(db, user, weekly):
    if weekly and not db.scalar(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id'], Employee.active.is_(True))):
        raise HTTPException(409, 'Для мониторинга свяжите этот вход с активным сотрудником команды')


@router.post('/saved', status_code=201)
def save_search(body: SavedInput, user=Depends(require('ideas.write')), db=Depends(db_session)):
    previous = db.scalar(select(SavedDiscovery).where(SavedDiscovery.tenant_id == user['tenant_id'], SavedDiscovery.request_key == body.request_key))
    if previous:
        if previous.brief != body.brief.model_dump(exclude_none=True) or previous.title != body.title or previous.weekly != body.weekly:
            raise HTTPException(409, 'Ключ уже использован для другой подборки')
        return saved_present(previous)
    weekly_allowed(db, user, body.weekly)
    row = SavedDiscovery(tenant_id=user['tenant_id'], creator=user['id'], creator_roles=sorted(user['roles']), title=body.title, brief=body.brief.model_dump(exclude_none=True), request_key=body.request_key,
                        weekly=body.weekly, next_run_at=now() + timedelta(days=7) if body.weekly else None)
    db.add(row); log(db, user, 'discovery.saved', {'title': row.title}); commit(db)
    return saved_present(row)


class SavedAction(Version):
    weekly: bool


@router.patch('/saved/{identity}')
def saved_action(identity: str, body: SavedAction, user=Depends(require('ideas.write')), db=Depends(db_session)):
    row = owned(db, SavedDiscovery, identity, user['tenant_id'])
    if row.creator != user['id'] and 'team.write' not in permissions(user): raise HTTPException(403)
    employee = db.scalar(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.subject == row.creator, Employee.active.is_(True)))
    if body.weekly and not employee: raise HTTPException(409, 'Владелец поиска не связан с активным сотрудником')
    claim(db, row, body.version); row.weekly = body.weekly
    row.next_run_at = now() + timedelta(days=7) if body.weekly else None
    log(db, user, 'discovery.saved_configured', {'id': row.id, 'weekly': row.weekly})
    commit(db); return saved_present(row)


@router.get('/manufacturers/{supplier_id}')
def profile(supplier_id: str, user=Depends(require('suppliers.read')), db=Depends(db_session)):
    supplier = owned(db, Supplier, supplier_id, user['tenant_id'])
    row = db.scalar(select(ManufacturerProfile).where(ManufacturerProfile.tenant_id == user['tenant_id'], ManufacturerProfile.supplier_id == supplier.id))
    return {'supplier_id': supplier.id, 'supplier_name': supplier.name, 'version': row.version if row else 0,
            'details': row.details if row else {'country': supplier.country}, 'history': row.history if row else []}


@router.put('/manufacturers/{supplier_id}')
def profile_save(supplier_id: str, body: ProfileInput, user=Depends(require('suppliers.write')), db=Depends(db_session)):
    supplier = owned(db, Supplier, supplier_id, user['tenant_id'])
    row = db.scalar(select(ManufacturerProfile).where(ManufacturerProfile.tenant_id == user['tenant_id'], ManufacturerProfile.supplier_id == supplier.id))
    details = body.model_dump(exclude={'version'})
    legal_key = service.digest({'country': body.country.casefold(), 'registration': ''.join(body.legal_id.casefold().split())}) if body.legal_id else None
    if not row:
        if body.version: raise HTTPException(409, 'Профиль изменился')
        row = ManufacturerProfile(tenant_id=user['tenant_id'], supplier_id=supplier.id); db.add(row)
    else: claim(db, row, body.version)
    if row.details and row.details.get('discovery_source'): details['discovery_source'] = row.details['discovery_source']
    row.legal_key = legal_key; row.details = details
    row.history = (row.history or []) + [{'at': now().isoformat(), 'actor': user['id'], 'action': 'profile_updated', 'details': details}]
    log(db, user, 'manufacturer.updated', {'supplier_id': supplier.id}); commit(db)
    return {'version': row.version}
