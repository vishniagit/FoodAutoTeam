"""Evidence-backed selection before an idea becomes a SKU. No external writes."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal, ROUND_CEILING
from types import SimpleNamespace
from sqlalchemy import select, func
from fastapi import HTTPException
from ..models import SKU, Task, now
from ..workspace_models import Idea, Review
from ..discovery_models import DiscoveryCandidate as Candidate, DiscoverySearch as Search, DiscoveryAssessment as Assessment, DiscoveryIdeaLink as IdeaLink
from ..calculation_models import CalculationRecord
from ..discovery_selection_schemas import AssessmentInputs
from ..calculation_schemas import LaunchInput
from ..security import permissions
from . import calculation_math as math
from .discovery import digest
from .operations import owned, claim, exception_task, resolve_task
from .audit import log
from .task_transitions import change_status

MONEY_FIELDS = ('price', 'cost', 'fees_pct', 'ads_pct', 'logistics', 'fulfillment', 'returns_unit', 'tax_unit', 'other_per_unit')
LAUNCH_FIELDS = ('batch_units', 'moq', 'pack_units', 'monthly_units', 'setup_cost', 'freight', 'working_capital')
LABELS = {'price': 'Цена', 'cost': 'Себестоимость', 'fees_pct': 'Комиссия', 'ads_pct': 'Реклама', 'logistics': 'Логистика площадки',
          'fulfillment': 'Фулфилмент', 'returns_unit': 'Резерв возвратов', 'tax_unit': 'Налоги с единицы', 'other_per_unit': 'Прочие прямые расходы',
          'batch_units': 'Размер партии', 'moq': 'MOQ', 'pack_units': 'Кратность заказа', 'monthly_units': 'План продаж в месяц',
          'setup_cost': 'Подготовка запуска', 'freight': 'Доставка первой партии', 'working_capital': 'Дополнительный оборотный капитал'}


def money_access(user):
    if not permissions(user) & {'finance.read', 'suppliers.write'}:
        raise HTTPException(403, 'Для экономики кандидата нужен доступ к финансам')


def basis(db, user, identity):
    record = owned(db, CalculationRecord, identity, user['tenant_id'])
    if record.kind != 'discovery_brief': raise HTTPException(422, 'Источник не является брифом исследования')
    if 'catalog.read' not in permissions(user): raise HTTPException(403, 'В основании есть данные каталога')
    if record.snapshot.get('financial') and 'finance.read' not in permissions(user):
        raise HTTPException(403, 'В основании есть фактические финансовые данные')
    if record.snapshot.get('reviews_available') and 'reviews.read' not in permissions(user):
        raise HTTPException(403, 'В основании есть данные отзывов')
    return record


def candidate_data(row):
    return {'name': row.name, 'source_url': row.source_url, 'summary': row.summary, 'facts': row.facts, 'unknowns': row.unknowns}


def search_evidence(db, row):
    """Compare content, not retrieval timestamps. Never merge companies fuzzily."""
    original = owned(db, Search, row.search_id, row.tenant_id)
    latest = db.scalar(select(Search).where(Search.tenant_id == row.tenant_id, Search.request_hash == original.request_hash,
        Search.status.in_(['completed', 'partial'])).order_by(Search.created_at.desc(), Search.id.desc()).limit(1)) or original
    observed = db.scalar(select(Candidate).where(Candidate.tenant_id == row.tenant_id, Candidate.search_id == latest.id,
        Candidate.identity_key == row.identity_key)) if latest.id != original.id else row
    source_rows = [{k: s.get(k) for k in ('url', 'title', 'excerpt', 'kind')} for s in latest.sources]
    data = {'candidate': candidate_data(observed or row), 'sources': source_rows,
            'missing_in_latest': observed is None, 'search_status': latest.status}
    return {'search_id': latest.id, 'candidate_id': observed.id if observed else None, 'data': data}


def source_snapshot(db, user, row, inputs):
    entries = [search_evidence(db, row)]
    for identity in sorted(inputs.manufacturer_ids):
        manufacturer = owned(db, Candidate, identity, user['tenant_id'])
        search = owned(db, Search, manufacturer.search_id, user['tenant_id'])
        if search.brief.get('mode', 'manufacturers') != 'manufacturers':
            raise HTTPException(422, 'В качестве производителя выберите кандидата поиска производителей')
        entries.append(search_evidence(db, manufacturer))
    analog = basis(db, user, inputs.analog_basis_id).snapshot if inputs.analog_basis_id else None
    return {'entries': entries, 'analog': analog}, digest({'entries': [e['data'] for e in entries], 'analog': analog})


def calculate(inputs):
    missing = [key for key in (*MONEY_FIELDS, *LAUNCH_FIELDS) if getattr(inputs, key) is None]
    result = {'state': 'preliminary' if missing or not inputs.source_checked or not inputs.demand_evidence else 'scenario', 'currency': 'RUB',
              'unit': inputs.unit, 'missing': [{'key': k, 'label': LABELS[k]} for k in missing], 'warnings': [],
              'contribution': None, 'margin_pct': None, 'break_even_price': None, 'break_even_units': None,
              'investment': None, 'monthly_contribution': None, 'payback_months': None, 'sell_through_months': None,
              'breakdown': [], 'basis': 'manual_assumptions_not_actual_profit'}
    if not inputs.source_checked: result['warnings'].append('Источники и условия ещё не проверены сотрудником')
    if not inputs.demand_evidence: result['warnings'].append('Основание плана продаж не указано')
    if inputs.shelf_life_days is None: result['warnings'].append('Срок годности не указан; риск распродажи партии до истечения срока не проверен')
    if inputs.price is not None and inputs.cost is not None and inputs.fees_pct is not None:
        simple = inputs.price - inputs.cost - inputs.price * inputs.fees_pct / 100
        result['preliminary_contribution'] = math.amount(simple)
    else: result['preliminary_contribution'] = None
    if all(getattr(inputs, k) is not None for k in MONEY_FIELDS):
        # The pure formula is shared; channel-specific rates remain explicit inputs.
        body = SimpleNamespace(price=inputs.price, fees_pct=inputs.fees_pct, ads_pct=inputs.ads_pct,
            logistics=inputs.logistics, fulfillment=inputs.fulfillment,
            other_per_unit=inputs.other_per_unit + inputs.returns_unit + inputs.tax_unit,
            units=inputs.monthly_units or 0, overhead=0, target_margin_pct=0)
        value = math.economics(body, inputs.cost)
        result.update(contribution=value['profit'], margin_pct=value['margin_pct'], break_even_price=value['break_even_price'], breakdown=value['breakdown'])
        if Decimal(value['profit']) <= 0: result['warnings'].append('Вклад с единицы неположительный; окупаемость не рассчитана')
        if all(getattr(inputs, k) is not None for k in LAUNCH_FIELDS):
            launch = math.launch(LaunchInput(as_of=now().date(), batch_units=inputs.batch_units, moq=inputs.moq,
                monthly_units=inputs.monthly_units, contribution_per_unit=value['profit'], setup_cost=inputs.setup_cost,
                freight=inputs.freight, working_capital=inputs.working_capital, source_ref=inputs.source_ref), inputs.cost)
            result.update({k: launch[k] for k in ('investment', 'monthly_contribution', 'payback_months', 'sell_through_months')})
            result['warnings'].extend(launch['reasons'])
            if inputs.batch_units % inputs.pack_units: result['warnings'].append('Размер партии не кратен упаковке заказа')
            if Decimal(value['profit']) > 0:
                result['break_even_units'] = int(((inputs.setup_cost + inputs.freight) / Decimal(value['profit'])).to_integral_value(rounding=ROUND_CEILING))
            if inputs.shelf_life_days and launch['sell_through_months'] and Decimal(launch['sell_through_months']) * 30 > inputs.shelf_life_days:
                result['warnings'].append('Плановая распродажа партии дольше указанного срока годности')
    # Investment is useful even before the channel expenses are known.
    if inputs.cost is not None and all(getattr(inputs, k) is not None for k in ('batch_units', 'setup_cost', 'freight', 'working_capital')):
        result['investment'] = math.amount(inputs.cost * inputs.batch_units + inputs.setup_cost + inputs.freight + inputs.working_capital)
    return result


def preview(db, user, row, inputs):
    money_access(user)
    evidence, source_hash = source_snapshot(db, user, row, inputs)
    snapshot = {'algorithm': 'discovery-selection-v1', 'candidate_id': row.id, 'inputs': inputs.model_dump(mode='json'),
                'sources': evidence, 'source_hash': source_hash, 'result': calculate(inputs)}
    return {**snapshot, 'preview_hash': digest(snapshot)}


def latest_assessment(db, tenant, candidate_id):
    return db.scalar(select(Assessment).where(Assessment.tenant_id == tenant, Assessment.candidate_id == candidate_id)
                     .order_by(Assessment.revision.desc()).limit(1))


def present(db, user, record):
    row = owned(db, Candidate, record.candidate_id, user['tenant_id'])
    inputs = AssessmentInputs(**record.snapshot['inputs'])
    _, current_hash = source_snapshot(db, user, row, inputs)
    return {'id': record.id, 'revision': record.revision, 'created_at': record.created_at.isoformat(),
            'snapshot': record.snapshot, 'has_new_data': current_hash != record.source_hash}


def save(db, user, row, body):
    money_access(user)
    fingerprint = digest({'candidate_id': row.id, 'actor': user['id'], 'body': body.model_dump(mode='json')})
    prior = db.scalar(select(Assessment).where(Assessment.tenant_id == user['tenant_id'], Assessment.request_key == body.request_key))
    if prior:
        if prior.request_hash != fingerprint: raise HTTPException(409, 'Ключ уже использован для другого расчёта')
        return {**present(db, user, prior), 'version': row.version, 'unchanged': True}
    claim(db, row, body.version)
    value = preview(db, user, row, body.inputs)
    if value['preview_hash'] != body.preview_hash: raise HTTPException(409, 'Источники изменились; пересчитайте перед сохранением')
    last = latest_assessment(db, user['tenant_id'], row.id)
    record = Assessment(tenant_id=user['tenant_id'], candidate_id=row.id, revision=last.revision + 1 if last else 1,
        request_key=body.request_key, request_hash=fingerprint, source_hash=value['source_hash'], snapshot=value, created_by=user['id'])
    db.add(record); db.flush()
    if row.status == 'shortlist': sync_tasks(db, user, row, record)
    log(db, user, 'discovery.assessment_saved', {'candidate_id': row.id, 'assessment_id': record.id, 'revision': record.revision})
    return {**present(db, user, record), 'version': row.version, 'unchanged': False}


def sync_tasks(db, user, row, record=None):
    """Only a deliberate shortlist/assessment save changes internal tasks."""
    if 'ideas.write' not in permissions(user): return []
    record = record or latest_assessment(db, row.tenant_id, row.id)
    inputs = AssessmentInputs(**record.snapshot['inputs']) if record and permissions(user) & {'finance.read', 'suppliers.write'} else None
    conditions = {'source': ('Проверить источник', not inputs or not inputs.source_checked),
                  'quote': ('Получить КП и условия', not inputs or inputs.cost is None or inputs.moq is None),
                  'unit': ('Уточнить комплектацию и кратность', not inputs or inputs.pack_units is None)}
    ids = []
    for key, (label, active) in conditions.items():
        source = 'discovery_check_' + key
        if row.status == 'shortlist' and active:
            # The coordinator can read research; the buyer role has no ideas.read.
            task = exception_task(db, row.tenant_id, source, row.id, label + ': ' + row.name, 'product_manager')
            db.flush(); ids.append(task.id)
        elif row.status != 'shortlist':
            for task in db.scalars(select(Task).where(Task.tenant_id == row.tenant_id, Task.source == source,
                Task.object_ref == row.id, Task.status.not_in(['done', 'cancelled'])).with_for_update()):
                change_status(db, task, task.version, 'cancelled', mode='domain_condition', source_kind='discovery.not_shortlisted')
        elif inputs is not None:
            resolve_task(db, row.tenant_id, source, row.id)
    return ids


def create_idea(db, user, row, body):
    money_access(user)
    search = owned(db, Search, row.search_id, user['tenant_id'])
    if search.brief.get('mode') != 'opportunities': raise HTTPException(422, 'Производителя передают в поставщики; для идеи выберите продуктовую возможность')
    linked = db.scalar(select(IdeaLink).where(IdeaLink.tenant_id == row.tenant_id, IdeaLink.candidate_id == row.id))
    if linked: return {'idea_id': linked.idea_id, 'unchanged': True}
    if row.status == 'rejected': raise HTTPException(409, 'Сначала верните кандидата в подборку')
    claim(db, row, body.version)
    record = owned(db, Assessment, body.assessment_id, user['tenant_id'])
    if record.candidate_id != row.id: raise HTTPException(422, 'Расчёт относится к другому кандидату')
    if latest_assessment(db, row.tenant_id, row.id).id != record.id: raise HTTPException(409, 'Выберите последнюю ревизию расчёта')
    if present(db, user, record)['has_new_data']: raise HTTPException(409, 'Есть новые данные; пересчитайте перед передачей в идеи')
    inputs = AssessmentInputs(**record.snapshot['inputs'])
    if any(getattr(inputs, key) is None for key in ('price', 'cost', 'fees_pct')):
        raise HTTPException(422, 'Для идеи укажите ожидаемую цену, себестоимость и комиссию; остальные неизвестные расходы сохранятся в расчёте')
    # Existing ideas use cents; reject invisible rounding rather than alter an authored estimate.
    if any(getattr(inputs, key) != getattr(inputs, key).quantize(Decimal('.01')) for key in ('price', 'cost', 'fees_pct')):
        raise HTTPException(422, 'Для передачи в идеи укажите цену, себестоимость и комиссию с точностью до двух знаков после запятой')
    idea = Idea(tenant_id=row.tenant_id, title=body.title, concept=body.concept, price=inputs.price, cost=inputs.cost,
                fees_pct=inputs.fees_pct, min_margin_pct=20, components={}, status='draft')
    db.add(idea); db.flush()
    from ..services.committee_admission import enroll_new
    enroll_new(db, user, idea)
    db.add(IdeaLink(tenant_id=row.tenant_id, candidate_id=row.id, idea_id=idea.id, assessment_id=record.id,
                   snapshot={'search_id': search.id, 'candidate': candidate_data(row), 'assessment': record.snapshot}))
    log(db, user, 'discovery.idea_created', {'candidate_id': row.id, 'idea_id': idea.id, 'assessment_id': record.id})
    return {'idea_id': idea.id, 'unchanged': False}


def summaries(db, user, rows):
    result = {}
    for row in rows:
        linked = db.scalar(select(IdeaLink).where(IdeaLink.tenant_id == row.tenant_id, IdeaLink.candidate_id == row.id))
        item = {'idea_id': linked.idea_id if linked else None}
        if permissions(user) & {'finance.read', 'suppliers.write'}:
            last = latest_assessment(db, row.tenant_id, row.id)
            try:
                item['assessment'] = present(db, user, last) if last else None
            except HTTPException as error:
                if error.status_code != 403: raise
                item.update(assessment=None, assessment_restricted=True)
        result[row.id] = item
    return result


def idea_sources(db, user):
    links = db.scalars(select(IdeaLink).where(IdeaLink.tenant_id == user['tenant_id']))
    def can_read(link):
        analog = link.snapshot['assessment']['sources'].get('analog') or {}
        perms = permissions(user)
        return (bool(perms & {'finance.read', 'suppliers.write'})
                and (not analog.get('financial') or 'finance.read' in perms)
                and (not analog.get('reviews_available') or 'reviews.read' in perms)
                and (not analog or 'catalog.read' in perms))
    return {link.idea_id: {'candidate_id': link.candidate_id, 'search_id': link.snapshot['search_id'],
            'source_url': link.snapshot['candidate']['source_url'], 'assessment_id': link.assessment_id,
            **({'assessment': link.snapshot['assessment']} if can_read(link) else {})} for link in links}


def brief_from_analogs(db, user, body):
    from . import money_v2, review_analysis
    from .marketplace_reports import today
    if 'catalog.read' not in permissions(user): raise HTTPException(403, 'Для выбора аналогов нужен доступ к каталогу')
    if body.until >= today(): raise HTTPException(422, 'Выберите завершённые дни до сегодняшнего дня')
    query = select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.category == body.category, SKU.status == 'active')
    if body.sku_ids: query = query.where(SKU.id.in_(body.sku_ids))
    products = list(db.scalars(query.order_by(SKU.code).limit(11)))
    if body.sku_ids and len(products) != len(body.sku_ids): raise HTTPException(422, 'Аналоги должны быть действующими товарами выбранной категории')
    if len(products) > 10: raise HTTPException(422, 'В категории больше 10 товаров: выберите до 10 аналогов')
    if not products: raise HTTPException(422, 'В категории нет выбранных действующих товаров')
    ids = {p.id for p in products}
    from ..marketplace_work_models import MarketplaceOffer, MarketplaceAccount, MarketplaceFact
    offers = list(db.execute(select(MarketplaceOffer, MarketplaceAccount).join(MarketplaceAccount,
        (MarketplaceAccount.id == MarketplaceOffer.account_id) & (MarketplaceAccount.tenant_id == MarketplaceOffer.tenant_id))
        .where(MarketplaceOffer.tenant_id == user['tenant_id'], MarketplaceOffer.sku_id.in_(ids))))
    actuals = []
    financial = 'finance.read' in permissions(user)
    finance = money_v2.finance(db, user, body.since, body.until, by_offer=True) if financial else None
    finance_items = {p['id']: p for p in finance['products']} if finance else {}
    for offer, account in offers:
        quantity = db.scalar(select(func.sum(MarketplaceFact.quantity)).where(MarketplaceFact.tenant_id == user['tenant_id'],
            MarketplaceFact.account_id == offer.account_id, MarketplaceFact.external_sku == offer.external_sku,
            MarketplaceFact.kind == 'sales', MarketplaceFact.category == 'sale', MarketplaceFact.day >= body.since, MarketplaceFact.day <= body.until))
        covered = money_v2.complete(db, user['tenant_id'], account.id, 'sales', body.since, body.until)
        item = {'sku_id': offer.sku_id, 'offer_id': offer.id, 'provider': account.provider, 'account': account.label,
                'article': offer.article or offer.external_sku,
                'units': str(quantity) if quantity is not None else '0' if covered else None,
                'unit_basis': 'Единица предложения площадки', 'unit_factor': offer.unit_factor if offer.confirmed_by and offer.unit_factor and offer.unit_factor > 0 else None,
                'complete': covered}
        if financial:
            f = finance_items.get(offer.id, {})
            item['finance'] = {key: f.get(key) for key in ('revenue', 'profit', 'fees', 'cogs')}
            item['finance']['complete'] = bool(finance['total']['complete'])
        actuals.append(item)
    reviews = []
    if 'reviews.read' in permissions(user):
        review_since = datetime.combine(body.since, time.min, tzinfo=ZoneInfo('Europe/Moscow')).astimezone(timezone.utc)
        review_until = datetime.combine(body.until + timedelta(days=1), time.min, tzinfo=ZoneInfo('Europe/Moscow')).astimezone(timezone.utc)
        reviews = list(db.scalars(select(Review).where(Review.tenant_id == user['tenant_id'], Review.sku_id.in_(ids),
            Review.created_at >= review_since, Review.created_at < review_until).order_by(Review.created_at.desc()).limit(501)))
    review_rows = [{'id': r.id, 'sku_id': r.sku_id, 'text': r.text, 'rating': r.rating, 'safety_flag': r.safety_flag, 'version': r.version} for r in reviews[:500]]
    topics = review_analysis.analyze({'reviews': review_rows, 'total_count': len(reviews), 'lexicon': {'topics': review_analysis.DEFAULT_TOPICS}})
    proposed = {'mode': 'opportunities', 'category': body.category, 'geography': 'Россия и ЕАЭС',
                'query': ('Найти близкие к нашему ассортименту продуктовые возможности в категории «' + body.category + '». Аналоги: ' + ', '.join(p.name for p in products))[:1000],
                'requirements': ['Указать проверяемые источники и неизвестные условия', 'Не выдавать продажи аналогов за прогноз спроса на новинку']}
    if topics['clusters']:
        proposed['query'] = (proposed['query'] + '. Проверить потребности по темам отзывов: ' + ', '.join(dict.fromkeys(c['name'] for c in topics['clusters'][:6])) + '. Темы выделены по словам и требуют проверки.')[:1000]
    snapshot = {'financial': financial, 'category': body.category, 'since': str(body.since), 'until': str(body.until),
                'products': [{'id': p.id, 'code': p.code, 'name': p.name, 'stock': p.stock, 'stock_basis': 'Остаток справочника; не остаток площадки'} for p in products],
                'sales': actuals, 'review_topics': topics, 'reviews_available': 'reviews.read' in permissions(user), 'proposed_brief': proposed}
    fingerprint = digest({'actor': user['id'], 'inputs': body.model_dump(mode='json')})
    previous = db.scalar(select(CalculationRecord).where(CalculationRecord.tenant_id == user['tenant_id'], CalculationRecord.request_key == body.request_key))
    if previous:
        if previous.kind != 'discovery_brief' or previous.request_hash != fingerprint: raise HTTPException(409, 'Ключ уже использован для другого брифа')
        return {'basis_id': previous.id, **previous.snapshot}
    record = CalculationRecord(tenant_id=user['tenant_id'], sku_id=None, kind='discovery_brief', request_key=body.request_key,
        request_hash=fingerprint, fingerprint=digest(snapshot), snapshot=snapshot, created_by=user['id'])
    db.add(record); db.flush()
    log(db, user, 'discovery.brief_prepared', {'id': record.id, 'sku_ids': sorted(ids)})
    return {'basis_id': record.id, **snapshot}
