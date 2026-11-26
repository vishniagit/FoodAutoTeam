"""Knowledge base on one screen: documents with their current text, who sees
them, when to review and the version history. Writes go through the
/knowledge endpoints."""
from sqlalchemy import select
from . import calc_settings
from ..knowledge_models import KnowledgeDocument, KnowledgeVersion
from ..models import now
from ..security import ROLES, permissions
from .knowledge import can_read, flags



def listing(db, user):
    review_soon = calc_settings.get(db, user['tenant_id'], 'documents.knowledge_soon')
    tenant = user['tenant_id']
    write = 'team.write' in permissions(user)
    documents = list(db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.tenant_id == tenant)))
    versions = {}
    for v in db.scalars(select(KnowledgeVersion).where(KnowledgeVersion.tenant_id == tenant).order_by(KnowledgeVersion.revision)):
        versions.setdefault(v.document_id, []).append(v)
    today = now().date()
    items = []
    for d in documents:
        rows = versions.get(d.id, [])
        head = next((v for v in rows if v.id == d.current_version_id), None)
        # Writers manage every document; others see what their roles allow.
        if not head or not (write or (can_read(user, d.access_roles) and can_read(user, head.access_roles))): continue
        state = flags(d, head)
        days = (head.review_on-today).days
        items.append({'id': d.id, 'code': d.code, 'version': d.version, 'revision': head.revision, 'version_id': head.id,
            'title': head.title, 'owner': head.owner, 'source_ref': head.source_ref,
            'effective_from': head.effective_from.isoformat(), 'review_on': head.review_on.isoformat(),
            'review': 'stale' if state['stale'] else 'soon' if days <= review_soon else 'ok',
            'archived': d.archived, 'upcoming': state['upcoming'], 'access_roles': head.access_roles,
            'readable': can_read(user, d.access_roles) and can_read(user, head.access_roles),
            'sections': head.sections, 'updated_at': head.created_at.isoformat(),
            'history': [{'id': v.id, 'revision': v.revision, 'title': v.title, 'created_at': v.created_at.isoformat(), 'current': v.id == d.current_version_id}
                        for v in reversed(rows) if write or can_read(user, v.access_roles)]})
    # Documents to review first, then alphabetical; archived last.
    items.sort(key=lambda i: (i['archived'], {'stale': 0, 'soon': 1, 'ok': 2}[i['review']], i['title'].casefold()))
    return {'items': items, 'roles': ROLES, 'today': today.isoformat(), 'can': {'write': write}}
