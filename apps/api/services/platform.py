"""Small screen projections over the existing platform core; no external I/O."""
from sqlalchemy import func, select
from ..ai_job_models import AIJob
from ..marketplace_work_models import MarketplaceAccount, MarketplaceStream
from ..models import now
from ..platform_models import PlatformUserPrefs
from ..security import DOMAIN_ROLES, ROLES, permissions, effective_roles
from ..workspace_models import Employee
from .audit import log

PLATFORM_ROLES = ('head', 'marketplace_manager', 'designer', 'admin', 'viewer')
SECTION_PERMISSIONS = {
    'home': 'tasks.read', 'tasks': 'tasks.read', 'products': 'catalog.read', 'sales': 'sales.read',
    'feedback': 'reviews.read',
    'supply': 'catalog.read', 'finance': 'finance.read', 'settings': 'integrations.read',
    'new-products': 'ideas.read', 'team': 'team.read', 'autopilot': 'autopilot.read',
}


def me(db, user):
    from ..domains.platform_v3.schemas import readable_prefs
    from . import display_settings
    from .mp_actions import live_writes_enabled
    from .calculation_center import has_whole_workspace
    grants = permissions(user)
    from .role_policies import stored
    role_rows = stored(db, user['tenant_id']) if not user.get('demo') else {}
    employee = db.scalar(select(Employee).where(Employee.tenant_id == user['tenant_id'], Employee.subject == user['id']))
    row = db.get(PlatformUserPrefs, (user['tenant_id'], user['id']))
    return {'id': user['id'], 'tenant_id': user['tenant_id'], 'name': employee.name if employee else None,
            'roles': user['roles'], 'effective_roles': sorted(effective_roles(user)), 'permissions': sorted(grants),
            'live_writes': live_writes_enabled(),
            'can_read_chats': bool(employee and employee.active and {'team.read', 'tasks.read'} <= grants
                                   and has_whole_workspace(user)),
            'sections': [section for section, permission in SECTION_PERMISSIONS.items()
                         if permission in grants or (section == 'sales' and 'marketing.read' in grants)
                         or (section == 'new-products' and ('committee.read' in grants or 'supplier_research.read' in grants))],
            'display_settings': {p['key']: p['value'] for p in display_settings.present(db, user)['parameters']},
            'domain_roles': {domain: sorted(roles | {'head', 'admin'}) for domain, roles in DOMAIN_ROLES.items()},
            'available_roles': {**{role: ROLES[role] for role in ROLES}, **{code: row['label'] for code, row in role_rows.items() if not row['archived']}}, 'prefs': readable_prefs(row.prefs) if row else {}}


def save_prefs(db, user, prefs):
    from .team_assignment import lock_team
    lock_team(db, user['tenant_id'])
    value = prefs.model_dump(mode='json')
    value.pop('display', None)
    row = db.get(PlatformUserPrefs, (user['tenant_id'], user['id']))
    if row is None:
        row = PlatformUserPrefs(tenant_id=user['tenant_id'], subject=user['id'])
        db.add(row)
    display = (row.prefs or {}).get('display')
    row.prefs = dict(value, display=display) if display else value
    row.updated_at = now()
    log(db, user, 'platform.prefs.updated', value)
    db.commit()
    return value


def health(db, user, version):
    from .attention_freshness import sources
    syncs = dict(db.execute(select(MarketplaceAccount.provider, func.max(MarketplaceStream.last_success_at))
        .join(MarketplaceStream, (MarketplaceStream.account_id == MarketplaceAccount.id) & (MarketplaceStream.tenant_id == MarketplaceAccount.tenant_id))
        .where(MarketplaceAccount.tenant_id == user['tenant_id']).group_by(MarketplaceAccount.provider)).all())
    # Job status is evidence of activity, not proof that a worker is currently alive.
    jobs = AIJob.tenant_id == user['tenant_id']
    if not effective_roles(user) & {'head', 'admin'}:
        jobs = jobs & (AIJob.requested_by == user['id'])
    counts = dict(db.execute(select(AIJob.status, func.count()).where(jobs).group_by(AIJob.status)).all())
    last = db.scalar(select(func.max(AIJob.updated_at)).where(jobs))
    expired = db.scalar(select(func.count()).select_from(AIJob).where(jobs, AIJob.status == 'running', AIJob.lease_until <= now()))
    queued, running = counts.get('queued', 0), counts.get('running', 0)
    state = 'lease_expired' if expired else 'running' if running else 'queued' if queued else 'idle' if last else 'no_data'
    reason = {'no_data': 'Нет данных о заданиях ИИ', 'queued': 'Есть очередь; доступность воркера не подтверждена',
              'idle': 'Нет активных заданий; доступность воркера не подтверждена',
              'lease_expired': 'Истёк срок аренды выполняемого задания'}.get(state)
    from .platform_jobs import SYNC_KINDS
    failing = {}
    for provider, kind in db.execute(select(MarketplaceAccount.provider, MarketplaceStream.kind)
            .join(MarketplaceStream, (MarketplaceStream.account_id == MarketplaceAccount.id) & (MarketplaceStream.tenant_id == MarketplaceAccount.tenant_id))
            .where(MarketplaceAccount.tenant_id == user['tenant_id'], MarketplaceStream.enabled.is_(True), MarketplaceStream.error.is_not(None))
            .order_by(MarketplaceStream.kind)):
        failing.setdefault(provider, []).append(SYNC_KINDS.get(kind, (kind,))[0])
    return {'status': 'ok', 'version': version,
            'stale_sources': sources(db, user),
            'marketplaces': [{'provider': provider, 'last_success_at': syncs.get(provider), 'failing': failing.get(provider, []),
                              'reason': None if syncs.get(provider) else 'Нет данных об успешной синхронизации'} for provider in ('wb', 'ozon', 'ym')],
            'ai': {'state': state, 'queued': queued, 'running': running, 'last_activity_at': last, 'reason': reason}}
