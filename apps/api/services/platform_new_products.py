"""Local projections for product discovery and launch. Never fetch remote data."""
from ..security import effective_roles
from uuid import UUID
from sqlalchemy import select, func, literal, union_all, case, and_
from fastapi import HTTPException
from ..models import SKU, Audit
from ..workspace_models import Employee, Idea, Supplier, Quote
from ..committee_models import CommitteeCase
from ..supplier_research_models import DISCOVERY_STATUS
from ..discovery_models import DevelopmentDossier, DiscoveryIdeaLink, DiscoveryCandidate, DiscoverySearch
from ..sku_launch_models import SKULaunchRequest
from ..sample_models import SupplierSample
from ..rfq_models import RFQRequest
from ..security import permissions
from . import development, growth_reads
from .operations import owned
from .search import contains_text

STAGES = [('draft', 'Идея'), ('committee', 'Ждёт решения'), ('approved', 'Одобрена'), *development.STAGES, ('rejected', 'Отклонена')]
EMPTY = 'нет данных: команда ещё не добавила идеи и досье разработки'


def authorize(user, right='ideas.read'):
    from .calculation_center import whole_workspace
    whole_workspace(user)
    if right not in permissions(user): raise HTTPException(403, 'Недостаточно прав')


def item(row, kind):
    return {'id': row.id, 'kind': kind, 'title': row.title, 'stage': row.status if kind == 'idea' else row.stage,
            'version': row.version, 'owner': None if kind == 'idea' else row.owner,
            'due_on': None if kind == 'idea' else row.due_on, 'sku_id': None if kind == 'idea' else row.sku_id,
            'updated_at': row.updated_at, 'committee_managed': kind == 'idea' and row.committee_managed}


def names_for_subjects(db, tenant, subjects):
    identities = {subject for subject in subjects if subject}
    if not identities:
        return {}
    rows = db.execute(select(Employee.subject, Employee.id, Employee.name).where(
        Employee.tenant_id == tenant, (Employee.subject.in_(identities) | Employee.id.in_(identities))))
    return {identity: name for subject, employee, name in rows for identity in (subject, employee) if identity}


def owner_name(owner, names):
    if not owner:
        return None
    if owner in names:
        return names[owner]
    # Dossiers can also carry a manually entered name.
    if ':' in owner:
        return None
    try:
        UUID(owner)
    except ValueError:
        return owner
    return None


def listing(db, user, q='', stage=None, limit=50, offset=0):
    authorize(user)
    if stage and stage not in dict(STAGES): raise HTTPException(422, 'Неизвестный этап')
    queries = []
    for model, kind, status in [(Idea, 'idea', Idea.status), (DevelopmentDossier, 'dossier', DevelopmentDossier.stage)]:
        if kind == 'dossier' and 'development.read' not in permissions(user): continue
        query = select(model.id, literal(kind).label('kind'), model.title, status.label('stage'), model.version,
                       (CommitteeCase.owner_id if kind == 'idea' else model.owner).label('owner'),
                       (literal(None) if kind == 'idea' else model.due_on).label('due_on'),
                       (literal(None) if kind == 'idea' else model.sku_id).label('sku_id'), model.updated_at,
                       (model.committee_managed if kind == 'idea' else literal(False)).label('committee_managed')).where(model.tenant_id == user['tenant_id'])
        if kind == 'idea':
            query = query.outerjoin(CommitteeCase, (CommitteeCase.tenant_id == Idea.tenant_id) &
                                    (CommitteeCase.idea_id == Idea.id))
        if q: query = query.where(contains_text(db, [model.title], q))
        queries.append(query)
    base = union_all(*queries).subquery()
    counts = dict(db.execute(select(base.c.stage, func.count()).group_by(base.c.stage)).all())
    query = select(base)
    if stage: query = query.where(base.c.stage == stage)
    total = counts.get(stage, 0) if stage else sum(counts.values())
    rows = db.execute(query.order_by(base.c.updated_at.desc(), base.c.kind, base.c.id).offset(offset).limit(limit)).mappings().all()
    names = names_for_subjects(db, user['tenant_id'], (r['owner'] for r in rows))
    return {'items': [dict(r, owner=owner_name(r['owner'], names)) for r in rows], 'total': total, 'has_more': offset + len(rows) < total,
            'stages': [{'key': k, 'label': v, 'count': counts.get(k, 0)} for k, v in STAGES],
            'reason': None if total else EMPTY if not q and not stage else 'нет данных: измените поиск или этап'}


def readiness(db, user, sku_id, dossier=None):
    """Adapt the core readiness, prices and production-basis checks without inferring readiness from absence."""
    if not sku_id: return []
    owned(db, SKU, sku_id, user['tenant_id'])
    from . import readiness_v2
    core = next((r for r in readiness_v2.listing(db, user)['items'] if r['sku_id'] == sku_id), None)
    labels = {'specs': 'Спецификация', 'documents': 'Документы', 'primary': 'Поставщик', 'reserve': 'Резервный поставщик', 'lots': 'Поставка'}
    checks = [{'key': c['key'], 'label': labels[c['key']], 'ok': c['ok'], 'reason': c['note'],
               'href': '/supply' if c['key'] in ('primary', 'reserve', 'lots') else '/products/' + sku_id}
              for c in (core or {}).get('checks', [])]
    if not core: checks.append({'key': 'specs', 'label': 'Спецификация', 'ok': None, 'reason': 'нет данных: спецификация не загружена'})
    # Core lot completeness says only "no bad lots"; absence of supply is not readiness.
    for check in checks:
        if check['key'] == 'lots':
            from ..workspace_models import PurchaseOrder, Receipt
            received = db.scalar(select(Receipt.id).join(PurchaseOrder, PurchaseOrder.id == Receipt.order_id).where(
                PurchaseOrder.tenant_id == user['tenant_id'], PurchaseOrder.sku_id == sku_id, Receipt.tenant_id == user['tenant_id'], Receipt.remaining > 0).limit(1))
            if not received: check.update(ok=None, reason='нет данных: годная поставка не подтверждена')
    if 'content.read' in permissions(user):
        checks.append({'key': 'content', 'label': 'Контент / карточки', 'ok': core['content_ready'] if core else None,
                       'reason': 'Внутреннее согласование карточек; публикация проверяется в фабрике', 'href': '/factory?sku=' + sku_id})
    if 'sales.read' in permissions(user):
        from . import prices_v2
        price_rows = [r for r in prices_v2.overview(db, user, 'all')['items'] if r['sku_id'] == sku_id]
        known = [r for r in price_rows if r.get('current_price') is not None]
        checks.append({'key': 'prices', 'label': 'Цены', 'ok': True if price_rows and len(known) == len(price_rows) else None,
                       'reason': 'Загруженные цены площадок; проверьте дату источника' if known else 'нет данных: цены площадок не загружены', 'href': '/sales'})
    if dossier:
        basis = development.present(db, user, dossier)['production_basis'].get('packaging')
        checks.append({'key': 'packaging', 'label': 'Упаковка', 'ok': bool(basis and basis['state'] == 'current'),
                       'reason': basis['reason'] if basis else 'нет данных: упаковка не подтверждена'})
    else: checks.append({'key': 'packaging', 'label': 'Упаковка', 'ok': None, 'reason': 'нет данных: свяжите досье разработки'})
    return checks


def detail(db, user, kind, identity):
    authorize(user)
    perms = permissions(user)
    if kind == 'dossier':
        authorize(user, 'development.read')
        row = owned(db, DevelopmentDossier, identity, user['tenant_id'])
        data = development.present(db, user, row)
        actions = (['advance'] if data['can_advance'] and row.stage != 'launched' else []) + (['reconsider'] if 'ideas.write' in perms else [])
        history = [{k: v for k, v in h.items() if k != 'snapshot'} for h in data['history']]
        # Do not leak snapshots containing finance or hidden supplier details.
        data = {k: v for k, v in data.items() if k != 'history'}
        sku_id = row.sku_id
        owner = row.owner
        source = 'Досье разработки с документами и условиями перехода между этапами'
        if row.candidate_id:
            candidate = owned(db, DiscoveryCandidate, row.candidate_id, user['tenant_id'])
            source = candidate.source_url or source
        launches = []
    elif kind == 'idea':
        row = owned(db, Idea, identity, user['tenant_id'])
        owner = db.scalar(select(CommitteeCase.owner_id).where(CommitteeCase.tenant_id == user['tenant_id'], CommitteeCase.idea_id == row.id))
        data = growth_reads.exact(db, user, 'ideas', identity)
        data.update(category=row.category or None, audience=row.audience or None)  # IR23 research inputs
        from ..ai_job_models import AIJob
        personal_job = db.scalar(select(AIJob).where(AIJob.tenant_id == user['tenant_id'],
            AIJob.task_code == 'idea_research', AIJob.subject_id == identity + ':' + str(row.version),
            AIJob.requested_by == user['id']).order_by(AIJob.created_at.desc(), AIJob.id).limit(1))
        # Only the same actor/current idea version is linked. The jobs endpoint
        # rechecks the full TaskSpec source before exposing the result.
        data['research_job_id'] = personal_job.id if personal_job else None
        actions = ['submit'] if row.status == 'draft' and 'ideas.write' in perms else ['approve', 'reject'] if row.status == 'committee' and 'ideas.write' in perms and effective_roles(user) & {'head', 'admin'} else []
        if row.committee_managed:
            actions = []
        history = []
        for event in db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action == 'idea.decision', Audit.detail['id'].as_string() == identity).order_by(Audit.created_at.desc()).limit(100)):
            if event.detail.get('id') == identity:
                history.append({'at': event.created_at.isoformat(), 'actor': event.actor, **event.detail})
        link = db.scalar(select(DiscoveryIdeaLink).where(DiscoveryIdeaLink.tenant_id == user['tenant_id'], DiscoveryIdeaLink.idea_id == identity))
        source = 'Ручная идея команды; рыночные источники не подключены'
        if link:
            candidate = owned(db, DiscoveryCandidate, link.candidate_id, user['tenant_id'])
            source = candidate.source_url
            data['research_evidence'] = link.snapshot
        launches = [ {k: getattr(r, k) for k in ('id', 'idea_id', 'internal_code', 'status', 'version', 'sku_id')}
                    for r in db.scalars(select(SKULaunchRequest).where(SKULaunchRequest.tenant_id == user['tenant_id'], SKULaunchRequest.idea_id == identity).order_by(SKULaunchRequest.created_at.desc()).limit(50))] if 'catalog.read' in perms else []
        sku_id = next((r['sku_id'] for r in launches if r['sku_id']), None)
    else: raise HTTPException(404, 'Карточка не найдена')
    samples, suppliers, rfqs, quotes = [], [], [], []
    if sku_id:
        if 'samples.read' in perms:
            from ..domains.samples import serialize
            samples = [serialize(db, r, user) for r in db.scalars(select(SupplierSample).where(SupplierSample.tenant_id == user['tenant_id'], SupplierSample.sku_id == sku_id).order_by(SupplierSample.created_at.desc()).limit(50))]
        if 'suppliers.read' in perms:
            from ..domains.rfq import presentation
            rfqs = [presentation(r) for r in db.scalars(select(RFQRequest).where(RFQRequest.tenant_id == user['tenant_id'], RFQRequest.sku_id == sku_id).order_by(RFQRequest.created_at.desc()).limit(50))]
            quotes = [{k: getattr(r, k) for k in ('id', 'supplier_id', 'quantity', 'unit_price', 'currency', 'source')} for r in db.scalars(select(Quote).where(Quote.tenant_id == user['tenant_id'], Quote.sku_id == sku_id).order_by(Quote.created_at.desc()).limit(50))]
            ids = {r['supplier_id'] for r in [*samples, *quotes, *rfqs]}
            if kind == 'dossier' and row.supplier_id: ids.add(row.supplier_id)
            suppliers = [{k: getattr(s, k) for k in ('id', 'name', 'status', 'country', 'version')} for s in db.scalars(select(Supplier).where(Supplier.tenant_id == user['tenant_id'], Supplier.id.in_(ids)))]
    names = names_for_subjects(db, user['tenant_id'], [owner, *(entry.get('actor') for entry in history)])
    for entry in history:
        entry['actor'] = owner_name(entry.get('actor'), names)
    return {'item': {**item(row, kind), 'sku_id': sku_id, 'owner': owner_name(owner, names)}, 'data': data, 'source': source,
            'actions': actions, 'history': history, 'samples': samples, 'suppliers': suppliers, 'rfqs': rfqs, 'quotes': quotes,
            'launches': launches, 'checks': readiness(db, user, sku_id, row if kind == 'dossier' else None),
            'related_reason': 'нет данных: сначала свяжите SKU' if not sku_id else 'Списки ограничены 50 последними записями; доступ зависит от вашей роли'}


def research(db, user, limit=50, offset=0):
    authorize(user)
    from ..domains import radar
    from ..radar_models import RadarConfig
    config = radar.config_dict(db.scalar(select(RadarConfig).where(RadarConfig.tenant_id == user['tenant_id'])))
    ideas = list(db.scalars(select(Idea).where(Idea.tenant_id == user['tenant_id']).order_by(Idea.updated_at.desc(), Idea.id).offset(offset).limit(limit+1)))
    candidates = list(db.scalars(select(DiscoveryCandidate).where(DiscoveryCandidate.tenant_id == user['tenant_id'],
        DiscoveryCandidate.search_id.in_(select(DiscoverySearch.id).where(
            DiscoverySearch.tenant_id == user['tenant_id'], DiscoverySearch.status != DISCOVERY_STATUS))).order_by(DiscoveryCandidate.created_at.desc(), DiscoveryCandidate.id).offset(offset).limit(limit+1)))
    searches = list(db.scalars(select(DiscoverySearch).where(DiscoverySearch.tenant_id == user['tenant_id'], DiscoverySearch.status != DISCOVERY_STATUS).order_by(DiscoverySearch.created_at.desc(), DiscoverySearch.id).offset(offset).limit(limit+1)))
    from .discovery import candidate_present, search_present
    competitors = []
    if 'sales.read' in permissions(user):
        from ..competition_models import CompetitionWatch, CompetitionObservation
        from ..marketplace_work_models import MarketplaceOffer
        from .competition import watch_data, observation_data
        watches = db.scalars(select(CompetitionWatch).where(CompetitionWatch.tenant_id == user['tenant_id']).order_by(CompetitionWatch.created_at.desc(), CompetitionWatch.id).offset(offset).limit(limit+1)).all()
        offers = {r.id: r for r in db.scalars(select(MarketplaceOffer).where(MarketplaceOffer.tenant_id == user['tenant_id'], MarketplaceOffer.id.in_([w.offer_id for w in watches[:limit]])))}
        skus = {r.id: r for r in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_([r.sku_id for r in offers.values() if r.sku_id])))}
        ranked = select(CompetitionObservation.id, func.row_number().over(partition_by=CompetitionObservation.watch_id,
            order_by=(CompetitionObservation.observed_at.desc(), CompetitionObservation.created_at.desc(), CompetitionObservation.id.desc())).label('rank')).where(
                CompetitionObservation.tenant_id == user['tenant_id'], CompetitionObservation.watch_id.in_([w.id for w in watches[:limit]])).subquery()
        histories = {}
        for r in db.scalars(select(CompetitionObservation).join(ranked, ranked.c.id == CompetitionObservation.id).where(ranked.c.rank <= 30).order_by(ranked.c.rank)):
            histories.setdefault(r.watch_id, []).append(r)
        for w in watches[:limit]:
            history = histories.get(w.id, [])
            latest = history[0] if history else None
            offer = offers.get(w.offer_id)
            sku = skus.get(offer.sku_id) if offer else None
            competitors.append({**watch_data(w, latest), 'name': offer.name if offer else None,
                'category': sku.category if sku else None,
                'history': [observation_data(r) for r in reversed(history)],
                'price_change': str(latest.price - history[1].price) if len(history) > 1 else None})
    else: watches = []
    assortments = []
    if 'catalog.read' in permissions(user):
        marketplace_prices = {}
        if 'sales.read' in permissions(user):
            from ..marketplace_work_models import MarketplaceFact, MarketplaceOffer
            latest_prices = select(MarketplaceFact.account_id, MarketplaceFact.external_sku, MarketplaceFact.amount,
                func.row_number().over(partition_by=(MarketplaceFact.account_id, MarketplaceFact.external_sku),
                    order_by=(MarketplaceFact.updated_at.desc(), MarketplaceFact.id)).label('rank')).where(
                        MarketplaceFact.tenant_id == user['tenant_id'], MarketplaceFact.kind == 'prices').subquery()
            prices = select(SKU.category, func.min(latest_prices.c.amount), func.max(latest_prices.c.amount)).join(
                MarketplaceOffer, and_(MarketplaceOffer.sku_id == SKU.id, MarketplaceOffer.tenant_id == user['tenant_id'])).join(
                latest_prices, and_(latest_prices.c.account_id == MarketplaceOffer.account_id,
                    latest_prices.c.external_sku == MarketplaceOffer.external_sku)).where(SKU.tenant_id == user['tenant_id'],
                        SKU.status != 'archived', latest_prices.c.rank == 1, latest_prices.c.amount > 0).group_by(SKU.category)
            marketplace_prices = {category: (low, high) for category, low, high in db.execute(prices)}
        # Imported catalog zeros are unset prices, never a free product offer.
        known_price = case((SKU.price > 0, SKU.price), else_=None)
        for category, count, low, high in db.execute(select(SKU.category, func.count(), func.min(known_price), func.max(known_price)).where(
                SKU.tenant_id == user['tenant_id'], SKU.status != 'archived').group_by(SKU.category).order_by(SKU.category).offset(offset).limit(limit+1)):
            market_price = marketplace_prices.get(category)
            if market_price: low, high = market_price
            assortments.append({'category': category or 'Без категории', 'count': count,
                'price_min': str(low) if low is not None else None, 'price_max': str(high) if high is not None else None,
                'source': 'Свой ассортимент · сохранённые цены площадок' if market_price else 'Свой ассортимент · цены из каталога, не продажи площадок'})
    return {'assortments': assortments[:limit], 'candidates': [candidate_present(r) for r in candidates[:limit]],
            'searches': [search_present(db, r, False) for r in searches[:limit]],
            'radar': [radar.assess(r, config['factors']) for r in ideas[:limit]], 'competitors': competitors,
            'source': 'Сохранённые исследования, ручной радар и наблюдения конкурентов. Новые внешние запросы не выполняются.',
            'reason': None if ideas or candidates or searches or competitors or assortments else 'нет данных: исследования и наблюдения не сохранены',
            'has_more': any(len(r) > limit for r in (ideas, candidates, searches, watches, assortments))}


def pending(db, user):
    if not effective_roles(user) & {'head', 'admin'} or 'ideas.read' not in permissions(user): return None
    from .calculation_center import whole_workspace
    try: whole_workspace(user)
    except HTTPException: return None
    ideas = db.scalar(select(func.count()).select_from(Idea).where(Idea.tenant_id == user['tenant_id'], Idea.status == 'committee'))
    dossiers = db.scalar(select(func.count()).select_from(DevelopmentDossier).where(DevelopmentDossier.tenant_id == user['tenant_id'], DevelopmentDossier.stage == 'approval')) if 'development.read' in permissions(user) else 0
    return {'count': ideas+dossiers, 'href': '/new-products', 'reason': None if ideas+dossiers else 'Нет идей и досье, ожидающих решения'}


def workbench(db, user, resource, limit=50, offset=0):
    authorize(user)
    from . import readiness_v2
    from ..domains.samples import serialize
    from ..domains.rfq import presentation
    from ..domains.catalog import product_dict
    models = {'samples': (SupplierSample, 'samples.read'), 'rfqs': (RFQRequest, 'suppliers.read'),
              'quotes': (Quote, 'suppliers.read'), 'suppliers': (Supplier, 'suppliers.read'), 'readiness': (SKU, 'catalog.read')}
    model, right = models[resource]
    authorize(user, right)
    query = select(model).where(model.tenant_id == user['tenant_id']).order_by(model.created_at.desc(), model.id).offset(offset).limit(limit+1)
    records = list(db.scalars(query))
    ids = {r.sku_id for r in records[:limit] if hasattr(r, 'sku_id')}
    products = {r.id: r for r in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(ids)))}
    items = []
    ready = {r['sku_id']: r for r in readiness_v2.listing(db, user)['items']} if resource == 'readiness' else {}
    for row in records[:limit]:
        if resource == 'samples': data = serialize(db, row, user)
        elif resource == 'rfqs': data = presentation(row)
        elif resource == 'quotes': data = {k: getattr(row, k) for k in ('id', 'supplier_id', 'sku_id', 'quantity', 'unit_price', 'currency', 'source')}
        elif resource == 'suppliers': data = {k: getattr(row, k) for k in ('id', 'name', 'status', 'country', 'version', 'lead_days', 'moq')}
        else: data = {**product_dict(row, user), 'readiness': ready.get(row.id), 'sku_id': row.id}
        product = products.get(data.get('sku_id'))
        if product: data['sku_name'] = product.name
        items.append(data)
    return {'data': {'items': items, 'has_more': len(records)>limit,
                     'reason': None if records else 'нет данных: записи не добавлены командой',
                     'source': 'Данные обновляются при изменении документов и записей по товару.'}}
