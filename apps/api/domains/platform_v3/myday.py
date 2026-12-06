from ...security import effective_roles
from ...services.platform_read_session import read_session
from typing import Literal
from fastapi import APIRouter, Depends, Response
from ...security import db_session, require
from ...services.platform_myday import myday as compose, live_state
from ...services import attention_rules, lost_revenue, platform_myday_inputs, platform_snapshots
from .core_schemas import MyDay, MyDayInputs
from ...services.committee_views import myday as committee_day
from ...services.committee_launch import myday as launch_day

router = APIRouter(tags=['platform-myday'])


@router.get('/myday', response_model=MyDay)
def myday(role: Literal['head', 'marketplace_manager', 'designer', 'admin'] | None = None,
          user=Depends(require('tasks.read')), db=Depends(read_session)):
    role = role or next((r for r in ('head', 'marketplace_manager', 'designer') if r in effective_roles(user)), sorted(effective_roles(user))[0])
    data = platform_snapshots.read(db, user, 'myday', {'role': role}, lambda: compose(db, user, role))
    # Task state is small and must not wait for the financial snapshot worker.
    data = {**data, 'sales': attention_rules.annotate_sales(db, user, data['sales'])}
    data['pnl'] = attention_rules.annotate_pnl(db, user, {'totals': [dict(row) for row in data['pnl']['totals']]}) | {k: v for k, v in data['pnl'].items() if k != 'totals'}
    return {**data, 'lost_revenue': lost_revenue.home(db, user), **live_state(db, user, role), 'committee': [*launch_day(db, user), *committee_day(db, user)]}


@router.get('/myday/inputs', response_model=MyDayInputs, response_model_exclude_none=True)
def inputs(response: Response, user=Depends(require('tasks.read')), db=Depends(read_session)):
    response.headers['Cache-Control'] = 'no-store'
    return platform_myday_inputs.read(db, user)
