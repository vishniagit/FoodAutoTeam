"""Sales deviations in one place: drops, growth, stock-outs, one-region stock."""
from .marketplace_reports import today as moscow_today
from decimal import Decimal
from sqlalchemy import select
from ..models import SKU, Task, now
from ..workspace_v2_models import WorkspaceSignalRule as Rule
from .workspace_signals import CATALOG, weekly_changes
from .money_v2 import catalog
from . import stock_v2
from .money_v2 import per_session
from ..security import permissions


# The same for every role; price causes come from prices_v2, which differs only by finance access.
@per_session(scope=lambda user: 'finance.read' in permissions(user))
def overview(db, user):
    tenant = user['tenant_id']
    skus = list(db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.status == 'active')))
    _, products, photos = catalog(db, tenant)
    rule = db.scalar(select(Rule).where(Rule.tenant_id == tenant, Rule.code == 'S3'))
    config = {**CATALOG['S3']['config'], **(rule.config if rule else {})}
    drop, minimum = config['drop_percent'], config['min_units']
    tasks = {(t.source, t.object_ref.split(':')[0]): t.id for t in db.scalars(select(Task).where(
        Task.tenant_id == tenant, Task.source.in_(('v2.s2', 'v2.s3')), Task.status.not_in(('done', 'cancelled'))))}
    head = lambda id: {'id': id, 'name': products[id].name, 'code': products[id].code, 'photo_url': photos.get(id)} if id in products else {'id': id, 'name': next((s.name for s in skus if s.id == id), ''), 'code': '', 'photo_url': None}
    drops, growth, period = [], [], None
    for sku_id, change in weekly_changes(db, tenant, skus, moscow_today()).items():
        before, after = change['before'], change['after']
        period = {'since': str(change['since']), 'until': str(change['until'])}
        if change['all_empty'] or before < minimum and after < minimum: continue
        percent = int((after-before)*100/before) if before else None
        item = {**head(sku_id), 'before': str(before.quantize(Decimal('.1'))), 'after': after, 'percent': percent,
                'channels': [{'provider': p, 'before': str(b.quantize(Decimal('.1'))), 'after': a} for p, b, a in change['channels']]}
        if before >= minimum and Decimal(after)*100 <= before*(100-drop):
            drops.append({**item, 'task_id': tasks.get(('v2.s3', sku_id))})
        elif after >= minimum and (percent is None or percent >= 50):
            growth.append(item)
    drops.sort(key=lambda i: Decimal(i['after'])-Decimal(i['before']))
    growth.sort(key=lambda i: Decimal(i['before'])-Decimal(i['after']))
    from .causes_v2 import drop_causes
    causes = drop_causes(db, user, drops)
    for d in drops: d['causes'] = causes.get(d['id'], [])
    stock = stock_v2.overview(db, user)
    pick = lambda status: [{**{k: p[k] for k in ('id', 'name', 'code', 'photo_url', 'provider', 'available', 'daily', 'top_region', 'top_share', 'deficit_regions', 'regions_with_stock')},
                            'task_id': tasks.get(('v2.s2', p['id'])) if status == 'out' else None} for p in stock['products'] if p['status'] == status]
    return {'period': period, 'config': {'drop_percent': drop, 'min_units': minimum},
            'drops': drops, 'growth': growth, 'stockouts': pick('out'), 'own_stock': pick('own'), 'one_region': pick('one_region'), 'missing_stock': stock['missing']}
