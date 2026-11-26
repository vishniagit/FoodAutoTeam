from ..models import Audit

def log(db, user, action, detail):
    from .platform_watermarks import advance
    advance(db, user['tenant_id'], action)
    row = Audit(tenant_id=user['tenant_id'], actor=user['id'], action=action, detail=detail)
    db.add(row)
    return row
