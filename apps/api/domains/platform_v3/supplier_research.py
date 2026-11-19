"""Supplier research and the published shortlist reference for the committee."""

from fastapi import APIRouter, Depends

from ...security import actor, db_session, require
from ...services import supplier_research as service, supplier_research_contracts as s
from ...supplier_research_models import SupplierResearchBrief, SupplierResearchRun, SupplierResearchShortlist
from .ops_common import private_response, whole_assortment

router = APIRouter(tags=['platform-supplier-research'], dependencies=[Depends(private_response), Depends(whole_assortment)])


def reader(user=Depends(actor)):
    service.guard(user, 'read')
    return user


def editor(user=Depends(actor)):
    service.guard(user, 'write')
    return user


@router.get('/supplier-research/ideas', response_model=list[s.SupplierIdeaOption])
def eligible_ideas(user=Depends(reader), db=Depends(db_session)):
    return service.ideas(db, user)


@router.get('/new-products/ideas/{identity}/supplier-research/briefs', response_model=s.SupplierWorkspace)
def workspace(identity: str, user=Depends(reader), db=Depends(db_session)):
    return service.workspace(db, user, identity)


@router.post('/new-products/ideas/{identity}/supplier-research/briefs', response_model=s.SupplierBrief, status_code=201)
def save_brief(identity: str, body: s.SupplierBriefInput, user=Depends(editor), db=Depends(db_session)):
    result = service.present_brief(service.save_brief(db, user, identity, body), user)
    service.commit(db)
    return result


@router.post('/supplier-research/briefs/{identity}/confirm', response_model=s.SupplierBrief)
def confirm_brief(identity: str, body: s.SupplierConfirm, user=Depends(require('ideas.write')), db=Depends(db_session)):
    result = service.present_brief(service.confirm(db, user, identity, body), user)
    service.commit(db)
    return result


@router.post('/supplier-research/briefs/{identity}/runs', response_model=s.SupplierRun, status_code=202)
def start_run(identity: str, body: s.SupplierStart, user=Depends(editor), db=Depends(db_session)):
    result = service.present_run(*service.start(db, user, identity, body))
    service.commit(db)
    return result


@router.get('/supplier-research/runs/{identity}', response_model=s.SupplierRun)
def get_run(identity: str, user=Depends(reader), db=Depends(db_session)):
    tenant = user['tenant_id']
    run = service.row(db, SupplierResearchRun, tenant, identity)
    return service.present_run(run, service.row(db, SupplierResearchBrief, tenant, run.brief_id))


@router.post('/supplier-research/runs/{identity}/actions', response_model=s.SupplierRun, status_code=202)
def run_action(identity: str, body: s.SupplierRunAction, user=Depends(editor), db=Depends(db_session)):
    result = service.present_run(*service.action(db, user, identity, body))
    service.commit(db)
    return result


@router.get('/supplier-research/runs/{identity}/candidates', response_model=s.SupplierCandidates)
def get_candidates(identity: str, user=Depends(reader), db=Depends(db_session)):
    return service.candidates(db, user, service.row(db, SupplierResearchRun, user['tenant_id'], identity))


@router.patch('/supplier-research/candidates/{identity}', response_model=s.SupplierCandidate)
def review_candidate(identity: str, body: s.SupplierReview, user=Depends(require('procurement.write')), db=Depends(db_session)):
    result = service.review(db, user, identity, body)
    service.commit(db)
    return result


@router.post('/supplier-research/shortlists', response_model=s.SupplierShortlist, status_code=201)
def publish_shortlist(body: s.SupplierPublish, user=Depends(require('procurement.write')), db=Depends(db_session)):
    result = service.present_shortlist(service.publish(db, user, body))
    service.commit(db)
    return result


@router.get('/supplier-research/shortlists/{identity}', response_model=s.SupplierShortlist)
def get_shortlist(identity: str, user=Depends(reader), db=Depends(db_session)):
    return service.present_shortlist(service.row(db, SupplierResearchShortlist, user['tenant_id'], identity))
