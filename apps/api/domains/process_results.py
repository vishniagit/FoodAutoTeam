"""Controlled manual results for steps of existing team process runs."""
from fastapi import APIRouter, Depends, Path
from ..security import db_session, require
from ..services.processes_v2 import ResultInput, record_result

router = APIRouter(prefix='/v2/team/process-runs', tags=['processes'])


@router.post('/{run_id}/steps/{step_key}/results')
def create_result(body: ResultInput, run_id: str = Path(min_length=1, max_length=100),
                  step_key: str = Path(pattern=r'^s[0-9]{1,3}$'),
                  user=Depends(require('tasks.write')), db=Depends(db_session)):
    result = record_result(db, user, run_id, step_key, body)
    db.commit()
    return result
