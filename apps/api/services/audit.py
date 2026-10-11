from ..models import Audit

def log(db, user, action, detail):
    db.add(Audit(tenant_id=user['tenant_id'],actor=user['id'],action=action,detail=detail))
