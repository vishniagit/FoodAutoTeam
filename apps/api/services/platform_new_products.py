"""Local projections for product discovery and launch. Never fetch remote data."""
from sqlalchemy import select, func, literal, union_all
from fastapi import HTTPException
from ..models import SKU, Audit
from ..workspace_models import Idea, Supplier, Quote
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
            'updated_at': row.updated_at}


def listing(db, user, q='', stage=None, limit=50, offset=0):
    authorize(user)
    if stage and stage not in dict(STAGES): raise HTTPException(422, 'Неизвестный этап')
    queries = []
    for model, kind, status in [(Idea, 'idea', Idea.status), (DevelopmentDossier, 'dossier', DevelopmentDossier.stage)]:
        if kind == 'dossier' and 'development.read' not in permissions(user): continue
        query = select(model.id, literal(kind).label('kind'), model.title, status.label('stage'), model.version,
                       (literal(None) if kind == 'idea' else model.owner).label('owner'),
                       (literal(None) if kind == 'idea' else model.due_on).label('due_on'),
                       (literal(None) if kind == 'idea' else model.sku_id).label('sku_id'), model.updated_at).where(model.tenant_id == user['tenant_id'])
        if q: query = query.where(contains_text(db, [model.title], q))
        queries.append(query)
    base = union_all(*queries).subquery()
    counts = dict(db.execute(select(base.c.stage, func.count()).group_by(base.c.stage)).all())
    query = select(base)
    if stage: query = query.where(base.c.stage == stage)
    total = counts.get(stage, 0) if stage else sum(counts.values())
    rows = db.execute(query.order_by(base.c.updated_at.desc(), base.c.kind, base.c.id).offset(offset).limit(limit)).mappings().all()
    return {'items': [dict(r) for r in rows], 'total': total, 'has_more': offset + len(rows) < total,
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
        source = 'Досье разработки; основания и ограничения переходов проверяет ядро'
        if row.candidate_id:
            candidate = owned(db, DiscoveryCandidate, row.candidate_id, user['tenant_id'])
            source = candidate.source_url or source
        launches = []
    elif kind == 'idea':
        row = owned(db, Idea, identity, user['tenant_id'])
        data = growth_reads.exact(db, user, 'ideas', identity)
        actions = ['submit'] if row.status == 'draft' and 'ideas.write' in perms else ['approve', 'reject'] if row.status == 'committee' and 'ideas.write' in perms and set(user['roles']) & {'head', 'admin'} else []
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
    return {'item': {**item(row, kind), 'sku_id': sku_id}, 'data': data, 'source': source,
            'actions': actions, 'history': history, 'samples': samples, 'suppliers': suppliers, 'rfqs': rfqs, 'quotes': quotes,
            'launches': launches, 'checks': readiness(db, user, sku_id, row if kind == 'dossier' else None),
            'related_reason': 'нет данных: сначала свяжите SKU' if not sku_id else 'Списки ограничены 50 последними записями; доступ зависит от прав ядра'}


def research(db, user, limit=50, offset=0):
    authorize(user)
    from ..domains import radar
    from ..radar_models import RadarConfig
    config = radar.config_dict(db.scalar(select(RadarConfig).where(RadarConfig.tenant_id == user['tenant_id'])))
    ideas = list(db.scalars(select(Idea).where(Idea.tenant_id == user['tenant_id']).order_by(Idea.updated_at.desc(), Idea.id).offset(offset).limit(limit+1)))
    candidates = list(db.scalars(select(DiscoveryCandidate).where(DiscoveryCandidate.tenant_id == user['tenant_id']).order_by(DiscoveryCandidate.created_at.desc(), DiscoveryCandidate.id).offset(offset).limit(limit+1)))
    searches = list(db.scalars(select(DiscoverySearch).where(DiscoverySearch.tenant_id == user['tenant_id']).order_by(DiscoverySearch.created_at.desc(), DiscoverySearch.id).offset(offset).limit(limit+1)))
    from .discovery import candidate_present, search_present
    competitors = []
    if 'sales.read' in permissions(user):
        from ..competition_models import CompetitionWatch, CompetitionObservation
        from .competition import watch_data
        watches = db.scalars(select(CompetitionWatch).where(CompetitionWatch.tenant_id == user['tenant_id']).order_by(CompetitionWatch.created_at.desc(), CompetitionWatch.id).offset(offset).limit(limit+1)).all()
        for w in watches[:limit]:
            latest = db.scalar(select(CompetitionObservation).where(CompetitionObservation.tenant_id == user['tenant_id'], CompetitionObservation.watch_id == w.id).order_by(CompetitionObservation.observed_at.desc(), CompetitionObservation.id).limit(1))
            competitors.append(watch_data(w, latest))
    else: watches = []
    return {'candidates': [candidate_present(r) for r in candidates[:limit]],
            'searches': [search_present(db, r, False) for r in searches[:limit]],
            'radar': [radar.assess(r, config['factors']) for r in ideas[:limit]], 'competitors': competitors,
            'source': 'Сохранённые исследования, ручной радар и наблюдения конкурентов. Новые внешние запросы не выполняются.',
            'reason': None if ideas or candidates or searches or competitors else 'нет данных: исследования и наблюдения не сохранены',
            'has_more': any(len(r) > limit for r in (ideas, candidates, searches, watches))}


def pending(db, user):
    if not set(user['roles']) & {'head', 'admin'} or 'ideas.read' not in permissions(user): return None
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
                     'source': 'Сохранённые записи ядра; актуальность зависит от даты источника'}}
