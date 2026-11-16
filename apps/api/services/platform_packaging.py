"""Read-only packaging gallery metadata from existing assets and revision evidence."""
from sqlalchemy import select, func
from ..workspace_models import DesignAsset, DesignProject, Employee
from ..design_revision_models import DesignProjectRevision


def enrich(db, tenant, items):
    ids = [r['id'] for r in items]
    projects = {r.id: r for r in db.scalars(select(DesignProject).where(
        DesignProject.tenant_id == tenant, DesignProject.id.in_(ids)))}
    creators = dict(db.execute(select(DesignAsset.id, DesignAsset.creator).where(
        DesignAsset.tenant_id == tenant, DesignAsset.id.in_([r.result_asset_id for r in projects.values()]))).all())
    names = {}
    for person in db.scalars(select(Employee).where(Employee.tenant_id == tenant)):
        names[person.id] = person.name
        if person.subject: names[person.subject] = person.name
    events = {}
    ranked = select(DesignProjectRevision.id, func.row_number().over(partition_by=DesignProjectRevision.project_id,
        order_by=DesignProjectRevision.project_version.desc()).label('rank')).where(
            DesignProjectRevision.tenant_id == tenant, DesignProjectRevision.project_id.in_(ids)).subquery()
    for r in db.scalars(select(DesignProjectRevision).join(ranked, ranked.c.id == DesignProjectRevision.id).where(
            ranked.c.rank <= 30).order_by(DesignProjectRevision.project_version.desc())):
        history = events.setdefault(r.project_id, [])
        if len(history) < 30:
            history.append({'version': r.project_version, 'action': r.action,
                'actor': names.get(r.actor, r.actor), 'at': r.event_at,
                'comment': r.snapshot.get('transition', {}).get('comment', '')})
    return [{**item, 'creator': names.get(creators.get(projects[item['id']].result_asset_id),
        creators.get(projects[item['id']].result_asset_id)), 'created_at': projects[item['id']].created_at,
        'history': events.get(item['id'], [])} for item in items]
