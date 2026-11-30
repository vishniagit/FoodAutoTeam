"""A small team setup wizard, backed by the existing employee and task records."""
from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from ..local_account_models import LocalAccount
from ..models import Task
from ..workspace_models import Employee
from ..security import ROLES, db_session, require
from ..services import team_setup as service
from ..services.team_assignment import eligible

router = APIRouter(prefix='/v2/team/setup', tags=['team-setup'])


@router.get('')
def status(user=Depends(require('team.write')), db=Depends(db_session)):
    people = list(db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id']).order_by(Employee.name)))
    accounts = {'local:' + a.id: a for a in db.scalars(select(LocalAccount).where(LocalAccount.tenant_id == user['tenant_id']))}
    ready = {p.id for p in eligible(db, user['tenant_id'])}
    counts = dict(db.execute(select(Task.role, func.count()).where(Task.tenant_id == user['tenant_id'],
        Task.assignee_id.is_(None), Task.status.not_in(('done', 'cancelled'))).group_by(Task.role)).all())
    owner = service.personal_admin(user)
    return {'can_invite': owner, 'has_profile': any(p.subject == user['id'] for p in people),
        'eligible_people': len(ready), 'unassigned': sum(counts.values()),
        'queues': [{'role': r, 'name': ROLES.get(r, r), 'count': n,
                    'owners': sum(r in p.roles and p.id in ready for p in people)} for r, n in sorted(counts.items())],
        'roles': [{'key': r, 'name': name} for r, name in ROLES.items() if r != 'viewer'],
        'items': [{'id': p.id, 'version': p.version, 'name': p.name, 'roles': p.roles, 'active': p.active,
            'eligible': p.id in ready, 'personal': p.subject in accounts,
            **({'login': accounts[p.subject].login, 'account_version': accounts[p.subject].version,
                'pending': not bool(accounts[p.subject].password_hash)} if owner and p.subject in accounts else {})} for p in people]}
