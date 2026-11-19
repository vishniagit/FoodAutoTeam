"""Synthetic supplier offers and an optional approved AK3 launch."""
from datetime import timedelta
from uuid import uuid4

from apps.api.committee_models import CommitteeCase, CommitteeDecision, CommitteeItem, CommitteeMeeting, CommitteeSnapshot
from apps.api.models import now
from apps.api.services import committee_launch as launch, supplier_idea_offers as offers, supplier_offer_contracts as s
from apps.api.supplier_research_models import SupplierCandidateEvidence
from apps.api.workspace_models import Idea

from supplier_offers_fixture import DELIVERY, PACKING, seed


def quote(db, actor, idea_id, index=1, *, validity=30, price='12.00'):
    prefix = idea_id.removesuffix('-idea')
    until = offers.today() + timedelta(days=30)
    header = offers.create_rfq(db, actor, s.SupplierRFQInput(
        brief_id=prefix + '-brief', shortlist_id=prefix + '-shortlist', candidate_id=f'{prefix}-candidate-{index}',
        request_key=str(uuid4()), expected_revision=1, sample_units=10, deadline=until,
        target=s.SupplierQuoteTarget(units=120, packing=PACKING, delivery_point=DELIVERY, vat='net')))
    row = offers.create_offer(db, actor, s.SupplierOfferInput(idea_rfq_id=header.id, request_key=str(uuid4())))
    fields = {'price_unit': 'piece', 'packing': PACKING, 'delivery_point': DELIVERY, 'lead_days': 8,
              'valid_until': offers.today() + timedelta(days=validity), 'payment_terms': 'Оплата по счёту'}
    tier = {'quantity': 60, 'moq': 60, 'multiple': 6, 'open_ended': True, 'unit_price': price, 'currency': 'RUB'}
    basis = {key: s.SupplierQuoteManual(kind='manual') for key in fields}
    basis.update({f'tiers.0.{key}': s.SupplierQuoteManual(kind='manual') for key in tier})
    offers.edit_offer(db, actor, row.id, s.SupplierOfferEdit(expected_version=row.version,
        terms=s.QuoteTerms(**fields, tiers=[tier], basis=basis), source='Локальная тестовая фикстура'))
    offers.confirm(db, actor, row.id, s.SupplierOfferCommand(expected_version=row.version))
    costs = {key: {'treatment': 'not_applicable', 'basis': 'Включено в цену'} for key in s.SupplierQuoteCosts.model_fields}
    offers.confirm_finance(db, actor, row.id, s.FinanceConfirm(expected_version=row.version,
        inputs=s.FinanceInputs(currency='RUB', rate='1', rate_on=offers.today(), rate_source='КП в рублях',
        price_includes_vat=False, vat_pct='0', tax_basis='НДС не применяется', tax_version='Условия КП', costs=costs)))
    db.add_all([SupplierCandidateEvidence(tenant_id=actor['tenant_id'], candidate_id=header.candidate_id, field=key,
        value=value, confidence='high', status='verified', excerpt='Тестовые данные', what_to_check='Сверено с тестовыми данными') for key, value in
        (('country', 'Россия'), ('legal_id', f'770000000{index}'))])
    db.flush()
    return row


def seed_selection(db, actor, prefix):
    seed(db, actor['tenant_id'], prefix)
    idea = db.get(Idea, prefix + '-idea')
    return idea, [quote(db, actor, idea.id, index, price=price) for index, price in [(1, '12.00'), (2, '14.00')]]


def managed_plan(db, actor, idea, secretary, *, limits=None):
    tenant = actor['tenant_id']
    prefix = idea.id.removesuffix('-idea')
    idea.committee_managed, idea.status, idea.version = True, 'approved', 2
    case = CommitteeCase(tenant_id=tenant, idea_id=idea.id, idea_version=2, state='approved', owner_id=secretary)
    meeting = CommitteeMeeting(tenant_id=tenant, starts_at=now() - timedelta(hours=2), ends_at=now(),
        timezone='Europe/Moscow', extraordinary=True, state='closed', chair_subject=actor['id'], secretary_subject=secretary)
    db.add_all([case, meeting])
    db.flush()
    snap = CommitteeSnapshot(tenant_id=tenant, case_id=case.id, idea_version=1, research_ref=prefix + '-ir23',
        shortlist_ref=prefix + '-shortlist', content_hash='a' * 64, content={})
    db.add(snap)
    db.flush()
    item = CommitteeItem(tenant_id=tenant, meeting_id=meeting.id, case_id=case.id,
        snapshot_id=snap.id, position=1, round_no=1, state='decided')
    db.add(item)
    db.flush()
    decision = CommitteeDecision(tenant_id=tenant, item_id=item.id, case_id=case.id, snapshot_id=snap.id,
        idea_version_before=1, idea_version_after=2, outcome='introduce', reason='Локальная фикстура',
        author=actor['id'], result={})
    db.add(decision)
    db.flush()
    plan = launch.create_plan(db, actor, idea, decision, meeting, snap)
    if limits:
        plan.estimate = {'limits': {key: limits.get(key, '20000') for key in launch.ARTICLES}, 'basis': 'Локальная смета'}
        plan.estimate_version, plan.confirmed_by, plan.confirmed_at = 1, actor['id'], now()
    db.flush()
    return plan
