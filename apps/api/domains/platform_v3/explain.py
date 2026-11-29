from fastapi import APIRouter, Depends

from ...security import actor, db_session, require
from ...services import attention_rules
from ...services.explain import explain
from ...services.explain.contracts import DrillExplainRequest, ExplainResponse
from ...services.platform_snapshots import PREPARING_RESPONSE
from .ops_common import private_response

router = APIRouter(tags=['platform-explain'], dependencies=[Depends(private_response)])


@router.post('/explain', response_model=ExplainResponse, responses=PREPARING_RESPONSE)
def explain_value(body: DrillExplainRequest, user=Depends(actor), db=Depends(db_session)):
    return explain(db, user, body)


@router.get('/settings/attention', response_model=attention_rules.ThresholdView)
def attention_settings(user=Depends(actor), db=Depends(db_session)):
    result = attention_rules.read(db, user)
    return attention_rules.ThresholdView(**result.model_dump(), can_write=attention_rules.can_write(user))


@router.put('/settings/attention', response_model=attention_rules.ThresholdView)
def save_attention_settings(body: attention_rules.Thresholds, user=Depends(require('attention.write')), db=Depends(db_session)):
    result = attention_rules.save(db, user, body)
    return attention_rules.ThresholdView(**result.model_dump(), can_write=True)
