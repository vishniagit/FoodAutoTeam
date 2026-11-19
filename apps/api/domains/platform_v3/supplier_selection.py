"""Supplier selection and idea samples in the existing supplier research workspace."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_
from sqlalchemy.exc import IntegrityError, OperationalError

from ...sample_models import SupplierSample
from ...security import actor, db_session, require
from ...services import supplier_idea_offers as offers, supplier_research as research
from ...services import supplier_research_samples as samples, supplier_selection as service, supplier_selection_contracts as s
from ...supplier_selection_models import SupplierSampleSourcing, SupplierSelectionDecision
from .ops_common import private_response, whole_assortment

router = APIRouter(tags=['platform-supplier-selection'], dependencies=[Depends(private_response), Depends(whole_assortment)])


def buyer(user=Depends(require('supplier_research.manage'))):
    if not samples.is_manager(user):
        raise HTTPException(403, 'Поставщика выбирает закупщик')
    return user


def preview_reader(user=Depends(actor)):
    offers.guard(user, 'private')
    return user


@router.post('/supplier-research/selections/preview', response_model=s.SelectionPreview)
def selection_preview(body: s.SelectionInput, user=Depends(preview_reader), db=Depends(db_session)):
    return service.preview(db, user, body)[0]


@router.post('/supplier-research/selections', response_model=s.SelectionSummary, status_code=201)
def select_supplier(body: s.SelectionCommit, user=Depends(buyer), db=Depends(db_session)):
    try:
        try:
            result = service.apply(db, user, body)
        except service.CommitteeSelectionRejected:
            research.commit(db)
            raise
        research.commit(db)
        return result
    except (IntegrityError, OperationalError) as error:
        db.rollback()
        if isinstance(error, OperationalError) and not (
                (getattr(error.orig, 'sqlstate', None) or getattr(error.orig, 'pgcode', None)) in {'40001', '40P01', '55P03'} or 'locked' in str(error.orig).lower()):
            raise
        raise HTTPException(409, 'Данные изменились одновременно. Обновите предпросмотр') from None


@router.get('/supplier-research/selections/{identity}/order-preview', response_model=s.SelectionPreview)
def order_preview(identity: str, user=Depends(preview_reader), db=Depends(db_session)):
    row = research.row(db, SupplierSelectionDecision, user['tenant_id'], identity)
    if not row.is_current:
        raise HTTPException(409, 'Выбор поставщика изменился')
    return service.preview(db, user, s.SelectionInput(idea_id=row.idea_id, offer_id=row.offer_id,
        expected_version=row.idea_version, assignment=row.assignment, action='order', supplier_id=row.supplier_id,
        sample_id=row.sample_id))[0]


@router.get('/supplier-research/samples', response_model=list[s.SampleView])
def list_samples(offer_id: str | None = Query(default=None, min_length=1, max_length=64),
                 user=Depends(preview_reader), db=Depends(db_session)):
    tenant = user['tenant_id']
    if offer_id:
        data = service.source(db, user, offer_id)
        return [samples.view(db, user, sample, link, data) for sample, link in service.sample_rows(db, data)]
    query = offers.rows(SupplierSample, tenant).add_columns(SupplierSampleSourcing).join(
        SupplierSampleSourcing, and_(SupplierSampleSourcing.sample_id == SupplierSample.id,
                                     SupplierSampleSourcing.tenant_id == tenant))
    return [samples.view(db, user, sample, link) for sample, link in db.execute(
        query.order_by(SupplierSample.created_at.desc(), SupplierSample.id).limit(50))]


@router.get('/supplier-research/samples/{identity}', response_model=s.SampleView)
def get_sample(identity: str, user=Depends(actor), db=Depends(db_session)):
    sample = research.row(db, SupplierSample, user['tenant_id'], identity)
    link = samples.link_for(db, user['tenant_id'], sample.id)
    if not link:
        raise HTTPException(404, 'Образец по идее не найден')
    samples.access(db, user, link)
    return samples.view(db, user, sample, link)


@router.post('/supplier-research/samples', response_model=s.SampleView, status_code=201)
def create_sample(body: s.SampleRequest, user=Depends(buyer), db=Depends(db_session)):
    result = samples.create(db, user, body)
    research.commit(db)
    return result


@router.post('/supplier-research/samples/{identity}/commands', response_model=s.SampleView)
def sample_command(identity: str, body: s.SampleCommand, user=Depends(actor), db=Depends(db_session)):
    result = samples.command(db, user, identity, body)
    research.commit(db)
    return result
