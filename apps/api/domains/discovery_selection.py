"""Selection and explicit assumptions for research candidates."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from ..security import db_session, require
from ..services.discovery import discovery_candidate
from ..discovery_models import DiscoveryAssessment
from ..discovery_selection_schemas import AssessmentPreview, AssessmentSave, CandidateIdea
from ..services import discovery_selection as service
from .discovery import commit

router = APIRouter(prefix='/v2/discovery', tags=['discovery'])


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
