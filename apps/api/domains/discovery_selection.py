"""Selection and explicit assumptions for research candidates."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from ..security import db_session, require
from ..models import SKU
from ..services.discovery import discovery_candidate
from ..discovery_models import DiscoveryCandidate, DiscoveryAssessment, DiscoverySearch
from ..discovery_selection_schemas import AssessmentPreview, AssessmentSave, CandidateIdea, BriefFromAnalogs
from ..services import discovery_selection as service
from ..services.operations import owned
from .discovery import commit

router = APIRouter(prefix='/v2/discovery', tags=['discovery'])


@router.get('/analog-options')
def analog_options(category: str = Query('', max_length=100), user=Depends(require('catalog.read')), db=Depends(db_session)):
    query = select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.status == 'active')
    categories = list(db.scalars(select(SKU.category).where(SKU.tenant_id == user['tenant_id'], SKU.status == 'active').distinct().order_by(SKU.category)))
    rows = list(db.scalars(query.where(SKU.category == category).order_by(SKU.code).limit(101))) if category else []
    return {'categories': categories, 'products': [{'id': p.id, 'code': p.code, 'name': p.name} for p in rows[:100]], 'has_more': len(rows) > 100}


@router.get('/manufacturer-options')
def manufacturer_options(q: str = Query('', max_length=120), user=Depends(require('ideas.read')), db=Depends(db_session)):
    rows = db.execute(select(DiscoveryCandidate, DiscoverySearch).join(DiscoverySearch,
        (DiscoverySearch.id == DiscoveryCandidate.search_id) & (DiscoverySearch.tenant_id == DiscoveryCandidate.tenant_id))
        .where(DiscoveryCandidate.tenant_id == user['tenant_id'], DiscoveryCandidate.status != 'rejected',
               func.coalesce(DiscoverySearch.brief['mode'].as_string(), 'manufacturers') == 'manufacturers',
               DiscoveryCandidate.name.ilike('%' + q.replace('%', '\\%').replace('_', '\\_') + '%', escape='\\'))
        .order_by(DiscoveryCandidate.created_at.desc()).limit(26))
    items = [{'id': c.id, 'name': c.name, 'source_url': c.source_url} for c, s in rows if s.brief.get('mode', 'manufacturers') == 'manufacturers']
    return {'items': items[:25], 'has_more': len(items) > 25}


@router.post('/briefs')
def prepare_brief(body: BriefFromAnalogs, user=Depends(require('ideas.write')), db=Depends(db_session)):
    result = service.brief_from_analogs(db, user, body); commit(db)
    return result


@router.get('/briefs/{identity}')
def brief(identity: str, user=Depends(require('ideas.read')), db=Depends(db_session)):
    return {'basis_id': identity, **service.basis(db, user, identity).snapshot}


@router.post('/candidates/{identity}/assessment-preview')
def preview(identity: str, body: AssessmentPreview, user=Depends(require('ideas.read')), db=Depends(db_session)):
    row = discovery_candidate(db, identity, user['tenant_id'])
    return service.preview(db, user, row, body.inputs)


@router.post('/candidates/{identity}/assessments')
def save(identity: str, body: AssessmentSave, user=Depends(require('ideas.write')), db=Depends(db_session)):
    row = discovery_candidate(db, identity, user['tenant_id'])
    result = service.save(db, user, row, body); commit(db)
    return result


@router.get('/candidates/{identity}/assessments')
def history(identity: str, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000), user=Depends(require('ideas.read')), db=Depends(db_session)):
    service.money_access(user)
    row = discovery_candidate(db, identity, user['tenant_id'])
    records = list(db.scalars(select(DiscoveryAssessment).where(DiscoveryAssessment.tenant_id == user['tenant_id'],
        DiscoveryAssessment.candidate_id == identity).order_by(DiscoveryAssessment.revision.desc()).offset(offset).limit(limit + 1)))
    return {'version': row.version, 'items': [service.present(db, user, r) for r in records[:limit]], 'has_more': len(records) > limit}


@router.post('/candidates/{identity}/idea')
def idea(identity: str, body: CandidateIdea, user=Depends(require('ideas.write')), db=Depends(db_session)):
    row = discovery_candidate(db, identity, user['tenant_id'])
    result = service.create_idea(db, user, row, body); commit(db)
    return result
