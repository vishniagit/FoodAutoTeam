"""Readiness, policies, decisions and the stop switch for the operating autopilot."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import select, func
from ..models import now
from ..security import require, db_session, permissions
from ..autopilot_models import AutopilotControl as Control, AutopilotPolicy as Policy, AutopilotAction as Action
from ..services import autopilot as service

router = APIRouter(prefix='/v2/autopilot', tags=['autopilot'])
READS = {'price': 'sales.read', 'ads': 'sales.read', 'reply': 'reviews.read', 'content': 'content.read',
         'purchase': 'procurement.read', 'shipment': 'procurement.read', 'development': 'development.read', 'finance': 'finance.read'}


def visible(user):
    return {kind for kind, right in READS.items() if right in permissions(user)}


@router.get('/status')
def status(response: Response, user=Depends(require('autopilot.read')), db=Depends(db_session)):
    response.headers['Cache-Control'] = 'no-store'
    kinds = visible(user)
    control = db.scalar(select(Control).where(Control.tenant_id == user['tenant_id']))
    policies = []
    for row in db.scalars(select(Policy).where(Policy.tenant_id == user['tenant_id'], Policy.kind.in_(kinds)).order_by(Policy.kind, Policy.provider)):
        data = service.policy_data(row)
        if 'finance.read' not in permissions(user):
            data['settings'] = {key: value for key, value in row.settings.items() if key not in ('daily_budget', 'finance_map')}
        policies.append(data)
    counts = dict(db.execute(select(Action.status, func.count()).where(Action.tenant_id == user['tenant_id'],
        Action.kind.in_(kinds)).group_by(Action.status)).all())
    from ..connectors.autopilot import enabled
    capabilities = [{'kind': k, 'label': service.KINDS[k], 'provider': p,
        'can_configure': 'automation.write' in permissions(user) and service.can_operate(user, k),
        'external': k in service.EXTERNAL, 'enabled': enabled(p, k, user['tenant_id']) if k in service.EXTERNAL else True}
        for k in sorted(kinds) for p in ('wb', 'ozon')]
    return {'control': {'paused': control.paused if control else False, 'version': control.version if control else 0,
        **({'daily_budget': str(control.daily_budget) if control else '0.00'} if 'finance.read' in permissions(user) else {})},
        'policies': policies, 'counts': counts, 'capabilities': capabilities,
        'can_configure': 'automation.write' in permissions(user), 'as_of': now(), 'shadow_days': 7}
