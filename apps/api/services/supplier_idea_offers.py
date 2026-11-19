"""Manual correspondence, versioned supplier offers and their access boundary."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select

from ..attachment_models import Attachment
from ..committee_models import CommitteeCase, CommitteeItem, CommitteeMember, CommitteeSnapshot
from ..models import now
from ..security import permissions
from ..supplier_offer_models import SupplierIdeaRFQ, SupplierIdeaRFQEvent, SupplierOfferVersion
from ..supplier_research_models import SupplierResearchBrief, SupplierResearchShortlist
from ..workspace_models import Idea
from . import supplier_offer_contracts as s, supplier_research as pp1
from .ai_gateway import digest
from .attachments import decode_file
from .audit import log
from .calculation_center import whole_workspace
from .discovery import utc
from .operations import claim, owned
from .supplier_quote_document import extract

MANAGE = 'supplier_research.manage'
FINANCE = 'supplier_research.finance'
ATTACHMENT_KIND = 'supplier_idea_offer'
ACTIVE = ('draft', 'sent', 'answered')
MOSCOW = ZoneInfo('Europe/Moscow')


def today():
    return now().astimezone(MOSCOW).date()


def guard(user, scope):
    whole_workspace(user)
    allowed = permissions(user)
    access = {
        'manage': MANAGE in allowed,
        'finance': {FINANCE, 'finance.write', 'finance.read'} <= allowed,
        'private': MANAGE in allowed or {FINANCE, 'finance.read'} <= allowed,
    }
    if not access[scope]:
        raise HTTPException(403, 'Недостаточно прав для работы с запросами и КП')


def finance_visible(user):
    return {FINANCE, 'finance.read'} <= permissions(user)


def rows(model, tenant):
    return select(model).where(model.tenant_id == tenant)


def brief_and_idea(db, user, brief_id, *, comparison=False):
    tenant = user['tenant_id']
    brief = pp1.row(db, SupplierResearchBrief, tenant, brief_id)
    idea = pp1.row(db, Idea, tenant, brief.idea_id)
    if 'ideas.read' not in permissions(user) and idea.status not in pp1.ELIGIBLE:
        raise HTTPException(404, 'Идея не допущена к работе с поставщиками')
    if comparison and not (pp1.can_read(user) or {MANAGE, FINANCE} & permissions(user)):
        if 'committee.read' not in permissions(user) or committee_shortlist(db, user, brief) is None:
            raise HTTPException(403, 'Нет доступа к сравнению по этой идее')
    return brief, idea


def committee_shortlist(db, user, brief):
    """Appointment on this agenda gives access to its published shortlist only."""
    tenant = user['tenant_id']
    return db.scalar(select(CommitteeSnapshot.shortlist_ref).select_from(CommitteeItem)
        .join(CommitteeCase, CommitteeCase.id == CommitteeItem.case_id)
        .join(CommitteeSnapshot, CommitteeSnapshot.id == CommitteeItem.snapshot_id)
        .join(CommitteeMember, CommitteeMember.meeting_id == CommitteeItem.meeting_id)
        .where(CommitteeItem.tenant_id == tenant, CommitteeCase.tenant_id == tenant,
               CommitteeSnapshot.tenant_id == tenant, CommitteeMember.tenant_id == tenant,
               CommitteeCase.idea_id == brief.idea_id, CommitteeSnapshot.idea_version == brief.idea_version,
               CommitteeMember.subject == user['id'], CommitteeItem.state.in_(('scheduled', 'open', 'closed', 'decided')),
               CommitteeSnapshot.shortlist_ref.in_(select(SupplierResearchShortlist.id).where(
                   SupplierResearchShortlist.tenant_id == tenant, SupplierResearchShortlist.brief_id == brief.id)))
        .order_by(CommitteeItem.created_at.desc()).limit(1))


def shortlist(db, brief):
    return db.scalar(rows(SupplierResearchShortlist, brief.tenant_id)
                     .where(SupplierResearchShortlist.brief_id == brief.id)
                     .order_by(SupplierResearchShortlist.revision.desc()).limit(1))


def candidates(snapshot):
    return [s.SupplierRFQCandidate(id=e['candidate_id'], name=e['name']) for e in snapshot.entries] if snapshot else []


def list_rfqs(db, brief):
    return list(db.scalars(rows(SupplierIdeaRFQ, brief.tenant_id).where(SupplierIdeaRFQ.brief_id == brief.id)
                          .order_by(SupplierIdeaRFQ.created_at.desc(), SupplierIdeaRFQ.id)))


def get_rfq(db, user, identity, *, write=False):
    rfq = owned(db, SupplierIdeaRFQ, identity, user['tenant_id']) if write else pp1.row(
        db, SupplierIdeaRFQ, user['tenant_id'], identity)
    brief_and_idea(db, user, rfq.brief_id)
    return rfq


def present_rfqs(db, rfqs):
    if not rfqs:
        return []
    events = {rfq.id: [] for rfq in rfqs}
    for event in db.scalars(rows(SupplierIdeaRFQEvent, rfqs[0].tenant_id)
            .where(SupplierIdeaRFQEvent.rfq_id.in_(events))
            .order_by(SupplierIdeaRFQEvent.occurred_at, SupplierIdeaRFQEvent.created_at, SupplierIdeaRFQEvent.id)):
        events[event.rfq_id].append(s.SupplierRFQEventView.model_validate(event, from_attributes=True).model_copy(
            update={'occurred_at': utc(event.occurred_at)}))
    return [s.SupplierRFQView.model_validate({**{key: getattr(rfq, key) for key in s.SupplierRFQView.model_fields if key != 'events'},
                                  'events': events[rfq.id]}) for rfq in rfqs]


def letter(brief, body):
    public, private = brief.public_search_brief, brief.internal_rfq_brief
    unknown = 'просим указать возможные условия'
    lines = [
        'Здравствуйте!', f'Просим подготовить коммерческое предложение на {public["product"]}.',
        f'Объём образца: {str(body.sample_units) + " шт." if body.sample_units else unknown}.',
        f'Серийная партия: {body.target.units} шт.',
        f'Фасовка: {body.target.packing}.',
        f'Обязательные документы: {private.get("documents") or unknown}.',
        f'Просим ответить до {body.deadline:%d.%m.%Y}.',
        f'Место поставки: {body.target.delivery_point}.',
    ]
    for key, label in (('format', 'Формат по ТЗ'), ('composition', 'Состав'), ('volume', 'Объём по ТЗ'),
                       ('requirements', 'Требования'), ('shelf_life', 'Срок годности'), ('storage', 'Хранение')):
        if value := public.get(key):
            lines.append(f'{label}: {value}.')
    lines.append('В КП укажите диапазоны партий, минимальный заказ и кратность, цену и валюту, '
                 'единицу цены и количество штук в упаковке, НДС, стоимость и условия доставки, '
                 'срок производства, условия оплаты, доступную мощность и срок действия предложения.')
    return f'Запрос коммерческого предложения — {public["product"]}', '\n'.join(lines)


def create_rfq(db, user, body):
    tenant = user['tenant_id']
    pp1.lock_tenant(db, tenant)
    brief, idea = brief_and_idea(db, user, body.brief_id)
    fingerprint = digest(body.model_dump(mode='json'))
    if old := pp1.find_request(db, SupplierIdeaRFQ, tenant, body.request_key, fingerprint):
        return old
    rfqs = list_rfqs(db, brief)
    existing = next((x for x in rfqs if x.candidate_id == body.candidate_id and x.status in ACTIVE), None)
    if existing:
        return existing
    snapshot = shortlist(db, brief)
    if (brief.status != 'confirmed' or body.expected_revision != brief.revision or
            brief.idea_version != idea.version or not snapshot or snapshot.id != body.shortlist_id):
        raise HTTPException(409, 'ТЗ или опубликованный короткий список изменились. Обновите страницу')
    candidate = next((item for item in candidates(snapshot) if item.id == body.candidate_id), None)
    if candidate is None:
        raise HTTPException(422, 'Выберите кандидата из опубликованного короткого списка')
    if body.deadline < today():
        raise HTTPException(422, 'Срок ответа уже прошёл')
    target = body.target.model_dump()
    if rfqs and rfqs[0].target != target:
        raise HTTPException(422, 'Для сравнения используйте общие условия первого запроса по этому ТЗ')
    subject, message = letter(brief, body)
    rfq = SupplierIdeaRFQ(tenant_id=tenant, brief_id=brief.id, shortlist_id=snapshot.id,
        candidate_id=candidate.id, candidate_name=candidate.name, deadline=body.deadline,
        sample_units=body.sample_units, target=target, subject=subject, letter=message,
        letter_hash=digest([subject, message]), actor=user['id'], request_key=body.request_key, request_hash=fingerprint)
    db.add(rfq)
    db.flush()
    log(db, user, 'supplier_rfq.created', {'id': rfq.id, 'brief_id': brief.id, 'candidate_id': candidate.id,
                                          'letter_hash': rfq.letter_hash})
    return rfq


def record_event(db, user, identity, body):
    pp1.lock_tenant(db, user['tenant_id'])
    rfq = get_rfq(db, user, identity, write=True)
    fingerprint = digest([identity, body.model_dump(mode='json')])
    if pp1.find_request(db, SupplierIdeaRFQEvent, rfq.tenant_id, body.request_key, fingerprint):
        return rfq
    if rfq.status not in ACTIVE:
        raise HTTPException(422, 'Запрос закрыт. Для новой переписки создайте запрос')
    if body.occurred_at > now() + timedelta(minutes=5):
        raise HTTPException(422, 'Фактическое событие не может быть в будущем')
    if body.kind == 'incoming' and rfq.status == 'draft':
        raise HTTPException(422, 'Сначала отметьте отправку письма')
    last = db.scalar(select(func.max(SupplierIdeaRFQEvent.occurred_at)).where(
        SupplierIdeaRFQEvent.tenant_id == rfq.tenant_id, SupplierIdeaRFQEvent.rfq_id == rfq.id))
    if last and body.occurred_at < utc(last):
        raise HTTPException(422, 'Событие не может предшествовать последней записи переписки')
    if body.offer_id:
        offer = get_offer(db, user, body.offer_id, check_parent=False)
        if offer.idea_rfq_id != rfq.id:
            raise HTTPException(422, 'КП относится к другому запросу')
    letter_hash = None
    if body.kind == 'outgoing':
        letter_hash = rfq.letter_hash
        if body.draft_job_id:
            from .supplier_offer_ai import outgoing_hash
            letter_hash = outgoing_hash(db, user, rfq, body.draft_job_id)
        if body.letter_hash and body.letter_hash != letter_hash:
            raise HTTPException(409, 'Версия письма изменилась')
    claim(db, rfq, body.expected_version)
    new_status = {'outgoing': 'sent', 'incoming': 'answered', 'close': 'closed', 'cancel': 'cancelled'}
    rfq.status = new_status[body.kind]
    event = SupplierIdeaRFQEvent(tenant_id=rfq.tenant_id, rfq_id=rfq.id, kind=body.kind,
        occurred_at=body.occurred_at, party=body.party, channel=body.channel, actor=user['id'], note=body.note,
        offer_id=body.offer_id, letter_hash=letter_hash, request_key=body.request_key, request_hash=fingerprint)
    db.add(event)
    db.flush()
    log(db, user, f'supplier_rfq.{body.kind}', {'id': rfq.id, 'event_id': event.id, 'offer_id': body.offer_id,
                                               'letter_hash': letter_hash, 'event_hash': fingerprint})
    return rfq


def get_offer(db, user, identity, *, write=False, check_parent=True):
    tenant = user['tenant_id']
    offer = owned(db, SupplierOfferVersion, identity, tenant) if write else pp1.row(db, SupplierOfferVersion, tenant, identity)
    if not offer.idea_rfq_id:
        raise HTTPException(404, 'КП по идее не найдено')
    if check_parent:
        get_rfq(db, user, offer.idea_rfq_id)
    return offer


def list_offers(db, rfq):
    return list(db.scalars(rows(SupplierOfferVersion, rfq.tenant_id)
                          .where(SupplierOfferVersion.idea_rfq_id == rfq.id).order_by(SupplierOfferVersion.revision.desc())))


def present_offer(offer, user):
    data = {key: getattr(offer, key) for key in s.SupplierOfferView.model_fields}
    if not finance_visible(user):
        data.update(finance=None, finance_by=None, finance_at=None)
    for field in ('finance_at', 'confirmed_at'):
        if data[field] is not None:
            data[field] = utc(data[field])
    return s.SupplierOfferView.model_validate(data)


def create_offer(db, user, body):
    tenant = user['tenant_id']
    pp1.lock_tenant(db, tenant)
    rfq = get_rfq(db, user, body.idea_rfq_id, write=True)
    fingerprint = digest(body.model_dump(mode='json'))
    if old := pp1.find_request(db, SupplierOfferVersion, tenant, body.request_key, fingerprint):
        return old
    if rfq.status == 'cancelled':
        raise HTTPException(422, 'Запрос отменён')
    history = list_offers(db, rfq)
    replaced = history[0] if history and history[0].status == 'draft' else None
    if replaced:
        replaced.status = 'superseded'
        replaced.version += 1
        db.flush()
    offer = SupplierOfferVersion(tenant_id=tenant, idea_rfq_id=rfq.id, candidate_id=rfq.candidate_id,
        revision=history[0].revision + 1 if history else 1, source=body.source,
        created_by=user['id'], request_key=body.request_key, request_hash=fingerprint)
    db.add(offer)
    db.flush()
    log(db, user, 'supplier_offer.created', {'id': offer.id, 'rfq_id': rfq.id, 'revision': offer.revision,
                                           'superseded_draft': replaced.id if replaced else None})
    return offer


def draft(offer):
    if offer.status != 'draft':
        raise HTTPException(422, 'Подтверждённое КП меняется новой редакцией')


def fragment_map(document):
    return {(line['page'], line['line']): line['text'] for line in (document or {}).get('lines', [])}


def validate_fragments(terms, document):
    fragments = fragment_map(document)
    for ref in terms.basis.values():
        if ref.kind == 'fragment' and (ref.page, ref.line) not in fragments:
            raise HTTPException(422, 'Указанный фрагмент не найден в приложенном КП')


def editable(db, user, identity):
    offer = get_offer(db, user, identity, check_parent=False)
    # Lock RFQ before the quote so a cancellation cannot race an edit or attachment.
    rfq = get_rfq(db, user, offer.idea_rfq_id, write=True)
    if rfq.status == 'cancelled':
        raise HTTPException(422, 'Запрос отменён')
    return get_offer(db, user, identity, write=True, check_parent=False)


def edit_offer(db, user, identity, body):
    offer = editable(db, user, identity)
    draft(offer)
    validate_fragments(body.terms, offer.document)
    claim(db, offer, body.expected_version)
    offer.terms, offer.source = body.terms.model_dump(mode='json'), body.source
    log(db, user, 'supplier_offer.edited', {'id': offer.id, 'version': offer.version, 'terms_hash': digest(offer.terms)})
    return offer


def attach(db, user, identity, body):
    if body.mime_type not in ('application/pdf', 'text/plain'):
        raise HTTPException(422, 'Для КП можно использовать PDF или TXT')
    offer = editable(db, user, identity)
    data, sha256 = decode_file(body.file_name, body.mime_type, body.content_base64)
    if offer.document and offer.document['sha256'] == sha256:
        return offer
    draft(offer)
    if offer.attachment_id:
        raise HTTPException(422, 'Для другого файла создайте новую редакцию КП')
    claim(db, offer, body.object_version)
    attachment = Attachment(tenant_id=offer.tenant_id, object_type=ATTACHMENT_KIND, object_id=offer.id,
        object_version=offer.version, file_name=body.file_name, mime_type=body.mime_type, note=body.note.strip(),
        data=data, size=len(data), sha256=sha256, creator=user['id'])
    db.add(attachment)
    db.flush()
    offer.attachment_id = attachment.id
    offer.document = extract(attachment).model_dump(mode='json')
    log(db, user, 'attachment.created', {'id': attachment.id, 'object_id': offer.id, 'object_type': ATTACHMENT_KIND,
                                        'object_version': offer.version, 'size': attachment.size, 'sha256': sha256})
    return offer


def confirm(db, user, identity, body):
    pp1.lock_tenant(db, user['tenant_id'])
    offer = get_offer(db, user, identity, write=True)
    draft(offer)
    if get_rfq(db, user, offer.idea_rfq_id).status == 'cancelled':
        raise HTTPException(422, 'Запрос отменён')
    terms = s.QuoteTerms.model_validate(offer.terms)
    if not terms.values():
        raise HTTPException(422, 'Заполните хотя бы одно поле КП')
    validate_fragments(terms, offer.document)
    claim(db, offer, body.expected_version)
    prior = db.scalar(rows(SupplierOfferVersion, offer.tenant_id)
        .where(SupplierOfferVersion.idea_rfq_id == offer.idea_rfq_id, SupplierOfferVersion.status == 'confirmed'))
    if prior:
        prior.status = 'superseded'
        prior.version += 1
        db.flush()
    offer.status, offer.confirmed_by, offer.confirmed_at = 'confirmed', user['id'], now()
    log(db, user, 'supplier_offer.confirmed', {'id': offer.id, 'revision': offer.revision,
                                             'supersedes': prior.id if prior else None})
    return offer


def confirm_finance(db, user, identity, body):
    offer = get_offer(db, user, identity, write=True)
    if offer.status != 'confirmed':
        raise HTTPException(422, 'Сначала закупщик должен подтвердить текущую редакцию КП')
    if get_rfq(db, user, offer.idea_rfq_id).status == 'cancelled':
        raise HTTPException(422, 'Запрос отменён')
    if offer.finance is not None:
        raise HTTPException(422, 'Расчёт уже подтверждён. Для изменения создайте новую редакцию КП')
    if body.inputs.rate_on > today():
        raise HTTPException(422, 'Дата ручного курса не может быть в будущем')
    terms = s.QuoteTerms.model_validate(offer.terms)
    if body.inputs.currency not in {tier.currency for tier in terms.tiers}:
        raise HTTPException(422, 'Валюта не совпадает с валютой тарифов КП')
    claim(db, offer, body.expected_version)
    offer.finance = body.inputs.model_dump(mode='json')
    offer.finance_by, offer.finance_at = user['id'], now()
    log(db, user, 'supplier_offer.finance_confirmed', {'id': offer.id, 'version': offer.version,
        'inputs_hash': digest(offer.finance), 'rate_on': body.inputs.rate_on.isoformat()})
    return offer
