"""Manual supplier RFQs, private quote revisions and comparison by idea brief."""

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from ...security import actor, db_session, require
from ...services import supplier_idea_offers as service, supplier_offer_ai as ai
from ...services import supplier_offer_comparison, supplier_offer_contracts as s
from ...services.supplier_research import commit
from ..attachments import Upload, download
from .ops_common import private_response, whole_assortment

router = APIRouter(prefix='/supplier-research', tags=['platform-supplier-offers'],
                   dependencies=[Depends(private_response), Depends(whole_assortment)])


def private(user=Depends(actor)):
    service.guard(user, 'private')
    return user


def manage(user=Depends(require(service.MANAGE))):
    service.guard(user, 'manage')
    return user


def finance(user=Depends(require(service.FINANCE)), _=Depends(require('finance.write'))):
    service.guard(user, 'finance')
    return user


@router.get('/idea-rfqs', response_model=s.SupplierRFQList)
def list_rfqs(brief_id: s.Identity = Query(), user=Depends(private), db=Depends(db_session)):
    brief, _ = service.brief_and_idea(db, user, brief_id)
    rfqs = service.present_rfqs(db, service.list_rfqs(db, brief))
    snapshot = service.shortlist(db, brief)
    return s.SupplierRFQList(items=rfqs, target=rfqs[0].target if rfqs else None, candidates=service.candidates(snapshot),
                     shortlist_id=snapshot.id if snapshot else None,
                     ai_draft=ai.enabled(db, user, ai.LETTER), ai_extract=ai.enabled(db, user, ai.QUOTE))


@router.post('/idea-rfqs', response_model=s.SupplierRFQView, status_code=201)
def create_rfq(body: s.SupplierRFQInput, user=Depends(manage), db=Depends(db_session)):
    rfq = service.create_rfq(db, user, body)
    result = service.present_rfqs(db, [rfq])[0]
    commit(db)
    return result


@router.get('/idea-rfqs/{identity}', response_model=s.SupplierRFQView)
def get_rfq(identity: s.Identity, user=Depends(private), db=Depends(db_session)):
    return service.present_rfqs(db, [service.get_rfq(db, user, identity)])[0]


@router.post('/idea-rfqs/{identity}/events', response_model=s.SupplierRFQView)
def record_event(identity: s.Identity, body: s.SupplierRFQEventInput, user=Depends(manage), db=Depends(db_session)):
    result = service.present_rfqs(db, [service.record_event(db, user, identity, body)])[0]
    commit(db)
    return result


@router.post('/idea-rfqs/{identity}/draft', response_model=s.SupplierOfferAIStart, status_code=202)
def draft_letter(identity: s.Identity, body: s.SupplierOfferAIInput, user=Depends(manage), db=Depends(db_session)):
    result = ai.start(db, user, ai.LETTER, identity, body)
    commit(db)
    return result


@router.get('/offers', response_model=list[s.SupplierOfferView])
def list_offers(idea_rfq_id: s.Identity = Query(), user=Depends(private), db=Depends(db_session)):
    rfq = service.get_rfq(db, user, idea_rfq_id)
    return [service.present_offer(offer, user) for offer in service.list_offers(db, rfq)]


@router.post('/offers', response_model=s.SupplierOfferView, status_code=201)
def create_offer(body: s.SupplierOfferInput, user=Depends(manage), db=Depends(db_session)):
    result = service.present_offer(service.create_offer(db, user, body), user)
    commit(db)
    return result


@router.get('/offers/{identity}', response_model=s.SupplierOfferView)
def get_offer(identity: s.Identity, user=Depends(private), db=Depends(db_session)):
    return service.present_offer(service.get_offer(db, user, identity), user)


@router.patch('/offers/{identity}', response_model=s.SupplierOfferView)
def edit_offer(identity: s.Identity, body: s.SupplierOfferEdit, user=Depends(manage), db=Depends(db_session)):
    result = service.present_offer(service.edit_offer(db, user, identity, body), user)
    commit(db)
    return result


@router.post('/offers/{identity}/attachments', response_model=s.SupplierOfferView, status_code=201)
def attach(identity: s.Identity, body: Upload, user=Depends(manage), db=Depends(db_session)):
    result = service.present_offer(service.attach(db, user, identity, body), user)
    commit(db)
    return result


@router.get('/offers/{identity}/attachments/download', response_class=Response,
            responses={200: {'content': {'application/pdf': {}, 'text/plain': {}}}})
def download_offer(identity: s.Identity, user=Depends(private), db=Depends(db_session)):
    offer = service.get_offer(db, user, identity)
    if not offer.attachment_id:
        raise HTTPException(404, 'Исходный файл КП не найден')
    return download(offer.attachment_id, inline=False, user=user, db=db)


@router.post('/offers/{identity}/extract', response_model=s.SupplierOfferAIStart, status_code=202)
def extract_quote(identity: s.Identity, body: s.SupplierOfferAIInput, user=Depends(manage), db=Depends(db_session)):
    result = ai.start(db, user, ai.QUOTE, identity, body)
    commit(db)
    return result


@router.post('/offers/{identity}/confirm', response_model=s.SupplierOfferView)
def confirm_offer(identity: s.Identity, body: s.SupplierOfferCommand, user=Depends(manage), db=Depends(db_session)):
    result = service.present_offer(service.confirm(db, user, identity, body), user)
    commit(db)
    return result


@router.post('/offers/{identity}/finance', response_model=s.SupplierOfferView)
def confirm_finance(identity: s.Identity, body: s.FinanceConfirm, user=Depends(finance), db=Depends(db_session)):
    result = service.present_offer(service.confirm_finance(db, user, identity, body), user)
    commit(db)
    return result


@router.get('/offer-ai-jobs/{identity}', response_model=s.SupplierOfferAIResult)
def read_job(identity: s.Identity, user=Depends(manage), db=Depends(db_session)):
    from ...services.ai_jobs import visible
    job = visible(db, user, identity)
    if job.task_code not in ai.TASKS:
        raise HTTPException(404, 'Задача по КП не найдена')
    return s.SupplierOfferAIResult(status=job.status, letter=job.result if job.task_code == ai.LETTER else None,
                      quote=job.result if job.task_code == ai.QUOTE else None, error=job.error if job.status == 'failed' else None)


@router.get('/comparisons/{brief_id}', response_model=s.SupplierQuoteComparison)
def comparison(brief_id: s.Identity, user=Depends(actor), db=Depends(db_session)):
    from ...services.explain.new_products import comparison_attention
    return comparison_attention(db, user, supplier_offer_comparison.comparison(db, user, brief_id))
