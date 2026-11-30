from fastapi import APIRouter, Depends
from sqlalchemy import select
from ..workspace_models import IntegrationAccount
from ..security import db_session, permissions, require

router = APIRouter(tags=['platform'])
SYSTEMS = ('wb', 'ozon', 'ozon_perf', 'onec', 'bitrix24', 'max', 'telegram', 'email', 'chz', 'edo', 'bank', 'market_analytics')


def accounts(user=Depends(require('integrations.read')), db=Depends(db_session)):
    manage = 'integrations.write' in permissions(user)
    result = []
    for row in db.scalars(select(IntegrationAccount).where(IntegrationAccount.tenant_id == user['tenant_id'])):
        item = {k: getattr(row, k) for k in ('id', 'system', 'name', 'status', 'expires_at', 'updated_at')}
        if manage: item.update(secret_ref=row.secret_ref, scopes=row.scopes)
        result.append(item)
    return result
